from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

app_name = "api-public"

router = SimpleRouter()
for prefix, viewset, basename in [
    (r"reporting-export", views.FlexibleDataAPIExportViewSet, "flexible-export-api"),
    (r"data_hub-credentials", views.DataHubCredentialsViewSet, "data_hub-credentials-api"),
]:
    router.register(prefix, viewset, basename=basename)


urlpatterns = router.urls + [
    path(
        f"platform/<{id_type}:platform_id>/report/<str:report_type>",
        views.PlatformReportView.as_view(),
        name="api_platform_report_data",
    )
    for id_type in ["uuid", "int"]
]
