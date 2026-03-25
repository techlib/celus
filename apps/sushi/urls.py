from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register(r"sushi-credentials", views.SushiCredentialsViewSet, basename="sushi-credentials")
router.register(
    r"counter-report-type", views.CounterReportTypeViewSet, basename="counter-report-type"
)
router.register(
    r"sushi-credentials-import-file",
    views.SushiCredentialsImportFileViewSet,
    basename="sushi-credentials-import-file",
)
router.register(r"attempts", views.SushiFetchAttemptViewSet, basename="sushi-attempts")

urlpatterns = router.urls
