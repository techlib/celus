import re
from time import monotonic
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional

from django.conf import settings
from django.utils.text import slugify
from hcube.api.models.aggregation import Count
from hcube.api.models.transforms import StoredMap
from organizations.models import Organization
from publications.models import Platform

from logs.cubes import AccessLogCube, ch_backend
from logs.models import AccessLog, DimensionText, ReportType


class Noop:
    def __getattr__(self, _):
        return self

    def __call__(self, arg, *args, **kwargs):
        return arg

    def isatty(self):
        return False


# Create a singleton instance
Noop = Noop()


def yop_to_number(yop_str: Optional[str]) -> int:
    """Extract a numeric year from YOP string, or return 0 if invalid."""
    if not yop_str:
        return 0

    stripped = yop_str.strip()
    if not stripped:
        return 0

    if stripped.isdigit() and len(stripped) <= 4:
        return int(stripped)

    # Try to find exactly 4 consecutive digits
    # See test_extract_yop_number for details
    if match := re.search(r"(?<!\d)\d{4}(?!\d)", stripped):
        return int(match.group())

    return 0


class AnalyticalExportBackend:
    NAME = "dummy"

    # These are the columns to be exported from AccessLogs, order-sensitive.
    # Dimension columns are included and named automatically through report_type.
    # key -> attribute on AccessLog, value -> column name in the export

    # Basic columns always present
    BASIC_COLS = {
        "metric_id": "metric_id",
        "metric__short_name": "metric__short_name",
        "organization_id": "organization_id",
        "organization__name": "organization__name",
        "platform_id": "platform_id",
        "platform__name": "platform__name",
        "platform__counter_registry_id": "platform__counter_registry_id",
    }

    TITLE_COLS = {
        "target_id": "title_id",
        "target__name": "title__name",
        "target__pub_type": "title__pub_type",
        "target__isbn": "title__isbn",
        "target__issn": "title__issn",
        "target__eissn": "title__eissn",
        "target__issn_l": "title__issn_l",
        "target__doi": "title__doi",
        "target__proprietary_ids": "title__proprietary_ids",
    }

    # Item columns (included when report_type.uses_items is True)
    ITEM_COLS = {
        "item_id": "item_id",
        "item__name": "item__name",
        "item__publication_date": "item__publication_date",
        "item__doi": "item__doi",
        "item__isbn": "item__isbn",
        "item__issn": "item__issn",
        "item__eissn": "item__eissn",
        "item__proprietary_ids": "item__proprietary_ids",
    }

    # Columns to append after dimensions
    APPEND_COLS = {"value": "value", "date": "date", "import_batch_id": "import_batch_id"}

    # computed columns
    COMPUTED_COLS = {"yop__number": {"derive_from": "yop", "fn": yop_to_number, "default": 0}}
    _col_to_derived = {rec["derive_from"]: key for key, rec in COMPUTED_COLS.items()}

    # These columns will be taken out and placed after dimension columns
    DIM_BEFORE = ("value", "date", "import_batch_id")

    def __init__(
        self,
        report_type: ReportType,
        organization: Optional[Organization] = None,
        platform: Optional[Platform] = None,
        force: bool = False,
        output=None,
        **kwargs,
    ):
        self.rt = report_type
        self.organization = organization
        self.platform = platform
        self.force = force
        self.output = output
        self.stderr = kwargs.get("stderr", Noop)
        self.style = kwargs.get("style", Noop)
        self._tag_cols = []

        self.cols: Dict[str, str] = {}
        self.cols.update(self.BASIC_COLS)

        if self.rt.uses_titles:
            self.cols.update(self.TITLE_COLS)

        if self.rt.uses_items:
            self.cols.update(self.ITEM_COLS)

        for n, dim in enumerate(self.rt.dimensions_sorted):
            dim_name = dim.short_name
            if dim_name.lower() == "platform":
                # we want to prevent "platform" from being used as a dimension
                # because there already is an implicit "platform" dimension
                # also we want to be sure that platform.name actually contains something reasonable
                if dim.name and dim.name.lower() != "platform":
                    # use the long dimension name instead and try to avoid some nasty characters
                    # because the name is going to be used as table attribute in clickhouse
                    dim_name = slugify(dim.name).replace("-", "_")
                else:
                    dim_name = "platform_in_counter_data"
            self.cols[f"dim{n + 1}"] = dim_name.lower()
            # append computed columns that are derived from the dimension
            if derived_col := self._col_to_derived.get(dim_name.lower()):
                self.cols[derived_col] = derived_col

        # Add append columns at the end
        self.cols.update(self.APPEND_COLS)
        self._cols_reverse = {v: k for k, v in self.cols.items()}

    def _pre_export(self, cols: Iterable[str]):
        pass

    def _export_row(self, row: Dict[str, Any]):
        pass

    def get_dim_texts(self) -> Dict[str, Dict[int, str]]:
        dim_text_maps = {}
        for i, dim in enumerate(self.rt.dimensions_sorted):
            d = {}
            for id, text in (
                DimensionText.objects.filter(dimension=dim).values_list("id", "text").iterator()
            ):
                d[id] = text
            dim_text_maps[f"dim{i + 1}"] = d
        return dim_text_maps

    def from_list(self, lst: Optional[List]):
        return [] if lst is None else lst

    def _export(self, progress_monitor: Optional[Callable[[int, int], None]] = None) -> int:
        self.stderr.write("Waiting for DB...")
        timed = monotonic()

        self._pre_export(self.cols.values())

        dim_text_maps = self.get_dim_texts()
        total_count = self.count()

        self.stderr.write(f"Loaded in {monotonic() - timed:.3f}s... Starting")

        timed = monotonic()
        for progress, row in enumerate(self.rows()):
            progress += 1
            row_dict = {}
            for k, target_k in self.cols.items():
                if k in self._tag_cols:
                    # tags will be dealt with separately later in the loop
                    continue
                if computed_def := self.COMPUTED_COLS.get(k):
                    # the computed column is always present after the ``derived_from`` column
                    # so we can use the value from `row_dict` to get the `derive_from` value.
                    # then we apply the `fn` function to it
                    row_dict[target_k] = computed_def["fn"](row_dict[computed_def["derive_from"]])
                else:
                    row_dict[target_k] = getattr(row, k)
                if (dim_text_map := dim_text_maps.get(k)) and (val := row_dict[target_k]):
                    row_dict[target_k] = dim_text_map[val]

            self._export_row(row_dict)  # order

            if progress % 100000 == 1 or progress == total_count:
                if progress_monitor:
                    progress_monitor(progress, total_count)
                else:
                    avg = progress / (monotonic() - timed)
                    remaining = (total_count - progress) / avg
                    mins, secs = divmod(remaining, 60)
                    self.stderr.write(
                        ("\r\033[0K" if self.stderr.isatty() else "")
                        + r"/-\|"[progress // 10000 % 4]
                        + f" {progress / total_count * 100: >6,.2f}%  ({progress} / {total_count})"
                        f"   avg. {avg:,.0f} rows/s"
                        f"   ETA: {mins:.0f}m {secs:.0f}s",
                        ending="" if self.stderr.isatty() else "\n",
                    )
        if progress_monitor:
            progress_monitor(total_count, total_count)
        self.stderr.write("\n\nDone.")
        return total_count

    def rows(self):
        cols = [
            k for k in self.cols.keys() if not k.endswith("tags") and k not in self.COMPUTED_COLS
        ]
        return (
            self._rows_clickhouse() if settings.CLICKHOUSE_QUERY_ACTIVE else self._rows_django(cols)
        )

    def count(self):
        return (
            ch_backend.get_one_record(self._query_clickhouse().aggregate(count=Count())).count
            if settings.CLICKHOUSE_QUERY_ACTIVE
            else self._query_django().count()
        )

    def _query_django(self):
        return self._query_filter(AccessLog.objects.all())

    def _query_clickhouse(self):
        return self._query_filter(AccessLogCube.query())

    def _query_filter(self, query):
        query = query.filter(report_type_id=self.rt.id)
        if self.organization:
            query = query.filter(organization_id=self.organization.id)
        if self.platform:
            query = query.filter(platform_id=self.platform.id)
        return query

    def _rows_django(self, cols: List[str]) -> Iterable[NamedTuple]:
        return self._query_django().values_list(*cols, named=True).iterator(chunk_size=1000)

    def _rows_clickhouse(self) -> Iterable[NamedTuple]:
        query = self._query_clickhouse().transform(
            target__name=StoredMap("target_id", "title", "name"),
            target__issn=StoredMap("target_id", "title", "issn"),
            target__eissn=StoredMap("target_id", "title", "eissn"),
            target__isbn=StoredMap("target_id", "title", "isbn"),
            target__issn_l=StoredMap("target_id", "title", "issn_l"),
            target__doi=StoredMap("target_id", "title", "doi"),
            target__pub_type=StoredMap("target_id", "title", "pub_type"),
            target__proprietary_ids=StoredMap("target_id", "title", "proprietary_ids"),
            item__name=StoredMap("item_id", "item", "name"),
            item__issn=StoredMap("item_id", "item", "issn"),
            item__eissn=StoredMap("item_id", "item", "eissn"),
            item__isbn=StoredMap("item_id", "item", "isbn"),
            item__doi=StoredMap("item_id", "item", "doi"),
            item__publication_date=StoredMap("item_id", "item", "publication_date"),
            item__proprietary_ids=StoredMap("item_id", "item", "proprietary_ids"),
            platform__name=StoredMap("platform_id", "platform", "name"),
            platform__counter_registry_id=StoredMap(
                "platform_id", "platform", "counter_registry_id"
            ),
            organization__name=StoredMap("organization_id", "organization", "name"),
            metric__short_name=StoredMap("metric_id", "metric", "short_name"),
        )
        return ch_backend.get_records(query, streaming=True)

    def export(self) -> int:
        raise NotImplementedError

    def show_import_instructions(self, dbs, **kwargs):
        for db in dbs:
            self.stderr.style_func = None
            self.stderr.write("\n---")
            self.stderr.write(self.style.WARNING(f"Import to: {db.NAME}"))
            self.stderr.write("")
            db = db(
                self.cols,
                report_type=self.rt,
                organization=self.organization,
                platform=self.platform,
            )
            tb_name = "report_" + self.rt.short_name
            self.stderr.write(db.generate_table(tb_name))
            self.stderr.write("")
            self.stderr.write(db.generate_import(tb_name, self.NAME, **kwargs))
