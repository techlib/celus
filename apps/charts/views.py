from abc import ABCMeta

from core.logic.type_conversion import to_bool
from core.permissions import SuperuserOrAdminPermission
from core.renderers import PandasCSVRenderer, PandasExcelRenderer
from logs.logic.queries import BadRequestError, StatsComputer, TooMuchDataError
from logs.models import DimensionText, Metric, ReportType
from logs.serializers import DimensionSerializer, MetricSerializer
from rest_framework import serializers, status
from rest_framework.generics import get_object_or_404
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from charts.logic.reporting_url import make_url_params
from charts.models import ChartDefinition, ReportDataView, ReportViewToChartType
from charts.serializers import (
    ChartDefinitionSerializer,
    ReportDataViewFullSerializer,
    ReportDataViewSerializer,
    ReportingUrlSerializer,
    ReportViewToChartTypeSerializer,
)


class ChartDefinitionViewSet(ReadOnlyModelViewSet):
    queryset = ChartDefinition.objects.all()
    serializer_class = ChartDefinitionSerializer


class ReportTypeToReportDataViewView(APIView):
    def get_serializer_class(self):
        if to_bool(self.request.query_params.get("full", False)):
            return ReportDataViewFullSerializer
        return ReportDataViewSerializer

    def get(self, request, report_type_pk):
        rdvs = ReportDataView.objects.filter(base_report_type_id=report_type_pk).order_by(
            "position"
        )
        if full := to_bool(request.query_params.get("full", False)):
            rdvs = rdvs.prefetch_related("dimension_filters__dimension")

        serializer_class = self.get_serializer_class()
        if rdvs.exists():
            if full:
                metric_name_to_id = dict(Metric.objects.all().values_list("short_name", "pk"))
                # we want to resolve "allowed_values" for metrics and dimensions
                # the current method is not optimal for dimension filters, as it make too many
                # queries, but some of them repeat, so cachalot should help a bit
                # also, the number of views is usually small (less than 10)
                for rdv in rdvs:
                    rdv.metric_allowed_value_ids = {
                        metric_id
                        for name in rdv.metric_allowed_values
                        if (metric_id := metric_name_to_id.get(name)) is not None
                    }
                    for dim_filter in rdv.dimension_filters.all():
                        dim_filter.allowed_value_ids = set(
                            DimensionText.objects.filter(
                                dimension=dim_filter.dimension_id,
                                text__in=dim_filter.allowed_values,
                            ).values_list("pk", flat=True)
                        )

            return Response(serializer_class(rdvs, many=True).data)
        else:
            # if no data view is defined for the current report type, return a proxy based
            # on the report_type itself
            proxy_data_view = ReportType.objects.get(pk=report_type_pk)
            data = serializer_class(proxy_data_view).data
            data["position"] = 1
            data["is_proxy"] = True
            data["is_standard_view"] = False
            return Response([data])


class ReportDataViewChartDefinitions(APIView):
    def get_serializer_class(self):
        return ChartDefinitionSerializer

    def get(self, request, view_pk):
        if int(view_pk) == -1:
            chd = ChartDefinition.objects.filter(is_generic=True)
        else:
            chd = ChartDefinition.objects.filter(
                reportviewtocharttype__report_data_view_id=view_pk
            ).order_by("reportviewtocharttype__position")
        return Response(self.get_serializer_class()(chd, many=True).data)


class BaseReportingUrlView(APIView, metaclass=ABCMeta):
    MODEL = None

    def get(self, request, pk):
        params = ReportingUrlSerializer(data=request.query_params)

        if not params.is_valid():
            return Response({"errors": params.errors}, status=status.HTTP_400_BAD_REQUEST)

        obj = get_object_or_404(self.MODEL, pk=pk)

        if url_params := make_url_params(obj, params.data):
            return Response({"params": url_params})

        return Response({"error": "unsupported"}, status=status.HTTP_400_BAD_REQUEST)


class ReportDataViewReportingUrlView(BaseReportingUrlView):
    MODEL = ReportDataView


class ReportTypeReportingUrlView(BaseReportingUrlView):
    MODEL = ReportType


class ChartDataView(APIView):
    renderer_classes = [JSONRenderer, PandasCSVRenderer, PandasExcelRenderer]

    def get(self, request, report_view_id):
        report_view = get_object_or_404(ReportDataView, pk=report_view_id)
        # special attribute signaling that this view is used on dashboard and thus we
        # want to cache the data for extra speed using recache
        dashboard_view = "dashboard" in request.GET
        try:
            computer = StatsComputer(report_view, request.GET)
            data = computer.get_data(request.user, recache=dashboard_view)
        except TooMuchDataError:
            return Response({"too_much_data": True})
        except BadRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        data_format = request.GET.get("format")
        if data_format in ("csv", "xlsx"):
            from pandas import DataFrame  # noqa - slow import

            # for the bare result, we do not add any extra information, just output the list
            data = DataFrame(data)
            new_keys = [computer.io_prim_dim_name]
            if computer.io_sec_dim_name:
                new_keys.append(computer.io_sec_dim_name)
            # we set the queried dimensions as index so that the default integer index is not
            # added to the result
            data.set_index(new_keys, drop=True, inplace=True)
            return Response(
                data,
                headers={"Content-Disposition": f'attachment; filename="export.{data_format}"'},
            )
        # prepare the data to return
        reply = {"data": data}
        if computer.prim_dim_obj:
            reply[computer.prim_dim_name] = DimensionSerializer(computer.prim_dim_obj).data
        if computer.sec_dim_obj:
            reply[computer.sec_dim_name] = DimensionSerializer(computer.sec_dim_obj).data
        reply["reported_metrics"] = MetricSerializer(
            computer.reported_metrics.values(), many=True
        ).data
        return Response(reply)


class ChartDataAvailableMetricsView(APIView):
    class Serializer(MetricSerializer):
        is_interest_metric = serializers.BooleanField()

        class Meta(MetricSerializer.Meta):
            fields = MetricSerializer.Meta.fields + ("is_interest_metric",)

    def get(self, request, report_view_id):
        report_view = get_object_or_404(ReportDataView, pk=report_view_id)
        try:
            computer = StatsComputer(report_view, request.GET)
            data = computer.get_available_metrics()
        except BadRequestError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(self.Serializer(data, many=True).data)


class ReportViewToChartTypeViewSet(ModelViewSet):
    """
    Simple ViewSet for mapping of `ReportDataView`s to `ChartDefinition` - `ReportViewToChartType`.
    It is only accessible to superusers because it is only used to view and change how charts
    are assigned to report views - normal users get this data using other views in this module.
    """

    permission_classes = [SuperuserOrAdminPermission]
    queryset = ReportViewToChartType.objects.all()
    serializer_class = ReportViewToChartTypeSerializer


class ReportDataViewViewSet(ReadOnlyModelViewSet):
    """
    ViewSet with `ReportDataView`s. It is read-only as we do not want to support editing using
    the API at this stage.
    """

    queryset = ReportDataView.objects.all().order_by("position")
    serializer_class = ReportDataViewSerializer
