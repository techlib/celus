from celus_nigiri.utils import parse_date_fuzzy
from core.logic.type_conversion import to_bool
from django.db.models import Max, Q
from rest_framework import filters

from sushi.models import SushiFetchAttempt


class ReportFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        report = request.query_params.get("report", "")
        if report:
            queryset = queryset.filter(counter_report_id=report)
        return queryset


class MonthFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        month = parse_date_fuzzy(request.query_params.get("month", ""))
        if month:
            queryset = queryset.filter(start_date__lte=month, end_date__gte=month)
        return queryset


class CounterVersionFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        counter_version = request.query_params.get("counter_version", "")
        if counter_version:
            queryset = queryset.filter(credentials__counter_version=counter_version)
        return queryset


class IntentionFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        try:
            intention = request.query_params.get("intention", "")
            queryset = queryset.filter(fetchintention=intention)
        except ValueError:
            pass

        return queryset


class OrderingFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        order_by = request.query_params.get("order_by", "")
        desc = request.query_params.get("desc", "false")
        if order_by:
            prefix = "-" if desc == "true" else ""
            queryset = queryset.order_by(prefix + order_by, prefix + "pk")
        return queryset


class CredentialsFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        credentials = request.query_params.get("credentials", "")
        if credentials:
            queryset = queryset.filter(credentials_id=credentials)
        return queryset


class LatestFilter(filters.BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        if to_bool(request.query_params.get("latest", "false")):
            # evaluate query to get pks of the latests
            # to do it we need to get original query without aggreagations
            # we pass credential filter for optimization
            latest_qs = CredentialsFilter().filter_queryset(
                request, SushiFetchAttempt.objects, view
            )
            latest_qs = (
                latest_qs.filter(credentials__isnull=False)
                .values("credentials_id", "counter_report_id", "start_date")
                .annotate(
                    max_with_pk=Max("pk", filter=Q(import_batch__isnull=False)), max_pk=Max("pk")
                )
                .values_list(
                    "credentials_id", "start_date", "counter_report_id", "max_with_pk", "max_pk"
                )
            )
            ids = {(e[3] or e[4]) for e in latest_qs}

            return queryset.filter(pk__in=ids)

        return queryset
