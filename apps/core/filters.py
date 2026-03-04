from django.db.models import BooleanField, ExpressionWrapper, Q
from django.db.models.expressions import RawSQL
from rest_framework import filters


class PkMultiValueFilterBackend(filters.BaseFilterBackend):
    """
    Filter that allows selection by a list of primary keys
    """

    filter_field = "pk"
    query_param = "pks"

    def filter_queryset(self, request, queryset, view):
        pks = request.query_params.get(self.query_param)
        if pks:
            keys = pks.split(",")
            queryset = queryset.filter(**{f"{self.filter_field}__in": keys})
        return queryset


class FlexibleReportVisibilityFilterBackend(filters.BaseFilterBackend):
    """Hides consortium-level reports whose config filters by organization
    from non-consortium users who didn't create them."""

    def filter_queryset(self, request, queryset, view):
        if request.user.is_consortium_staff:
            return queryset

        jsonpath = (
            '$.filters[*] ? (@.dimension == "organization" && '
            "(exists(@.values[*]) || exists(@.tag_ids[*])))"
        )
        has_org_filter = ExpressionWrapper(
            RawSQL(
                "jsonb_path_exists(COALESCE(report_config, '{}'::jsonb), %s::jsonpath)", (jsonpath,)
            ),
            output_field=BooleanField(),
        )
        return (
            queryset.annotate(_has_org_filter=has_org_filter)
            .exclude(
                Q(owner__isnull=True, owner_organization__isnull=True)
                & Q(_has_org_filter=True)
                & ~Q(created_by_id=request.user.pk)
            )
            .distinct()
        )
