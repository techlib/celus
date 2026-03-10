import re
from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Type, Union

from core.logic.dates import format_month, month_end, parse_month
from core.logic.type_conversion import to_list
from django.conf import settings
from django.db import models
from django.db.models import QuerySet
from django.utils.dateparse import parse_date
from organizations.models import Organization
from publications.models import Platform, Title
from tags.models import Tag, TagClass

from logs.models import AccessLog, DimensionText

# 10 chars per id should be OK
CLICKHOUSE_ID_COUNT_LIMIT = settings.CLICKHOUSE_QUERY_SIZE_LIMIT // 10


class ClickhouseIncompatibleFilter(ValueError):
    """
    Raised when a filter cannot return query params compatible with Clickhouse.
    """


class DimensionFilter(ABC):
    def __init__(self, dimension: str):
        self.dimension: str = dimension

    def __str__(self):
        return f"{self.dimension}: {self.value_str}"

    @property
    def value_str(self) -> str:
        return ""

    @abstractmethod
    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        """
        When `primary_filter` is False, the filter params should be returned for the AccessLog model
        if `primary_filter` is True, it should be for the dimension model itself.

        `clickhouse_compatible` should be set to True if the resulting params should be converted
        for use in ClickHouse queries. Not all filters will need this distinction, but some will.

        The returned dict will be passed as individual kwargs to the `.filter` method of a QuerySet
        """

    @abstractmethod
    def config(self) -> dict:
        """
        Returns a dict describing the filter and suitable for storage.
        """


class DateDimensionFilter(DimensionFilter):
    month_format_matcher = re.compile(r"^\d{4}-\d{2}$")

    def __init__(self, dimension: str, start, end):
        super().__init__(dimension)
        self.start: date = self.parse_date(start)
        self.end: date = self.parse_date(end, end_of_month=True)

    @classmethod
    def parse_date(cls, value: Union[str, date], end_of_month=False) -> date:
        """
        If `end_of_month` is True, the date will be parsed as the last day of the month for input
        values lacking a day component.
        """
        if isinstance(value, str):
            if cls.month_format_matcher.match(value):
                out = parse_month(value)
                return month_end(out) if end_of_month else out
            else:
                return parse_date(value)
        return value

    @property
    def value_str(self) -> str:
        return f"{self.start} - {self.end}"

    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        ret = {}
        if self.start:
            ret[f"{self.dimension}__gte"] = self.start
        if self.end:
            ret[f"{self.dimension}__lte"] = self.end
        return ret

    def config(self):
        return {
            "dimension": self.dimension,
            "start": self.serialize_date(self.start),
            "end": self.serialize_date(self.end),
        }

    def smart_str(self) -> str:
        """
        Smart formats the date range for display.
        """
        # check for full years span
        if (self.start.month, self.start.day) == (1, 1) and (self.end.month, self.end.day) == (
            12,
            31,
        ):
            if self.start.year == self.end.year:
                # this is one full year
                return str(self.start.year)
            # this is a range of years
            return f"{self.start.year} - {self.end.year}"
        # if start is the same as end, just return the start
        start_month = format_month(self.start)
        end_month = format_month(self.end)
        if start_month == end_month:
            return start_month
        # return the whole range
        return f"{start_month} - {end_month}"

    @classmethod
    def serialize_date(cls, value):
        if isinstance(value, datetime):
            return value.date().isoformat()
        elif isinstance(value, date):
            return value.isoformat()
        return value


class ForeignKeyDimensionFilter(DimensionFilter):
    def __init__(self, dimension, values):
        super().__init__(dimension)
        values = to_list(values)
        # convert model instances to their primary keys
        values = [val.pk if isinstance(val, models.Model) else val for val in values]
        self.values = values

    @property
    def value_str(self) -> str:
        field, _modifier = AccessLog.get_dimension_field(self.dimension)
        objs = field.related_model.objects.filter(pk__in=self.values)
        values = [obj.name or obj.short_name for obj in objs]
        return "; ".join(str(val) for val in values)

    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        if primary_filter:
            return {"pk__in": self.values}
        return {f"{self.dimension}_id__in": self.values}

    def config(self):
        return {"dimension": self.dimension, "values": self.values}


class ExplicitDimensionFilter(DimensionFilter):
    def __init__(self, dimension, values):
        super().__init__(dimension)
        self.values = to_list(values)

    @property
    def value_str(self):
        return "; ".join(val.text for val in DimensionText.objects.filter(pk__in=self.values))

    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        return {f"{self.dimension}__in": self.values}

    def config(self):
        return {"dimension": self.dimension, "values": self.values}


class TagDimensionFilter(DimensionFilter):
    def __init__(self, dimension, tag_ids):
        super().__init__(dimension)
        if dimension not in ["target", "platform", "organization"]:
            raise ValueError(f"Unsupported dimension for tagging: {dimension}")
        self.tag_ids = [tag.pk if isinstance(tag, Tag) else tag for tag in to_list(tag_ids)]

    @property
    def value_str(self):
        return "; ".join(val.name for val in Tag.objects.filter(pk__in=self.tag_ids))

    @property
    def related_model(self) -> Union[Type[Title], Type[Platform], Type[Organization]]:
        field, _modifier = AccessLog.get_dimension_field(self.dimension)
        return field.remote_field.model

    def get_tagged_obj_pks_qs(self) -> QuerySet:
        """
        Returns a queryset for getting all the tagged objects' PKs.
        """
        return (
            self.related_model.objects.filter(tags__in=self.tag_ids)
            .values_list("pk", flat=True)
            .distinct()
        )

    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        if primary_filter:
            return {"tags__in": self.tag_ids}
        # here we translate the tag ids to related object ids and use it for query,
        # querying tags directly in the query (like `platform__tags__in`) hits a nesting limit
        # inside Django
        obj_ids_qs = self.get_tagged_obj_pks_qs()
        # We always convert the queryset to a list of ids.
        #
        # This is necessary when using clickhouse because too many ids will hit the query string
        # length limit. In Postgres, it is necessary when tag roll-up is used, because Django
        # does not support QuerySets in FilteredRelation. But we use it even when tag roll-up is
        # not used, because it speeds up the query for smaller number of titles and makes the
        # code simpler.
        # I tested the performance with more than 400k tagged titles and it was only about 1.5x
        # slower than the query without the conversion, so it does not seem to be a big performance
        # bottleneck.

        if clickhouse_compatible:
            if obj_ids_qs.count() > CLICKHOUSE_ID_COUNT_LIMIT:
                # when clickhouse compatibility is requested, we have to raise an error
                raise ClickhouseIncompatibleFilter("Too many ids to use in query")
        return {f"{self.dimension}_id__in": list(obj_ids_qs)}

    def config(self):
        return {"dimension": self.dimension, "tag_ids": self.tag_ids}


class TagClassDimensionFilter(DimensionFilter):
    def __init__(self, dimension, tag_class_ids):
        if dimension not in ["target", "platform", "organization"]:
            raise ValueError(f"Unsupported dimension for tagging: {dimension}")
        super().__init__(dimension)
        self.tc_ids = [tc.pk if isinstance(tc, TagClass) else tc for tc in to_list(tag_class_ids)]

    @property
    def value_str(self):
        return "; ".join(val.name for val in TagClass.objects.filter(pk__in=self.tc_ids))

    @property
    def related_model(self) -> Union[Type[Title], Type[Platform], Type[Organization]]:
        field, _modifier = AccessLog.get_dimension_field(self.dimension)
        return field.remote_field.model

    def get_tagged_obj_pks_qs(self) -> QuerySet:
        """
        Returns a queryset for getting all the tagged objects' PKs.
        """
        return (
            self.related_model.objects.filter(tags__tag_class__in=self.tc_ids)
            .values_list("pk", flat=True)
            .distinct()
        )

    def query_params(self, primary_filter=False, clickhouse_compatible=False) -> dict:
        if primary_filter:
            return {"tags__tag_class__in": self.tc_ids}
        # here we translate the tag class ids to related object ids and use it for query,
        # querying tags directly in the query (like `platform__tags__tag_class__in`) hits a
        # nesting limit inside Django
        obj_ids_qs = self.get_tagged_obj_pks_qs()
        # see the discussion in TagDimensionFilter.query_params for more details
        size_limit = CLICKHOUSE_ID_COUNT_LIMIT if clickhouse_compatible else 20_000
        if obj_ids_qs.count() > size_limit:
            if clickhouse_compatible:
                # when clickhouse compatibility is requested, we have to raise an error
                raise ClickhouseIncompatibleFilter("Too many ids to use in query")
            # otherwise we just use the queryset
            obj_ids = obj_ids_qs
        else:
            obj_ids = list(obj_ids_qs)
        return {f"{self.dimension}_id__in": obj_ids}

    def config(self):
        return {"dimension": self.dimension, "tag_class_ids": self.tc_ids}
