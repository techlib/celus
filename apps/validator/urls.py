from django.urls import path

from . import views

urlpatterns = [
    path("api-key/", views.ValidatorAPIKeyView.as_view(), name="validator-api-key"),
    path(
        "upload-sushi-fetchattempt/<int:attempt_id>/",
        views.ValidatorUploadSushiFetchAttemptView.as_view(),
        name="validator-upload-sushi-fetchattempt",
    ),
    path(
        "upload-mdu/<int:mdu_id>/",
        views.ValidatorUploadManualDataUploadView.as_view(),
        name="validator-upload-mdu",
    ),
]
