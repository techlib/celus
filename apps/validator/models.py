import logging
from typing import IO, TYPE_CHECKING, AnyStr, Optional
from urllib.parse import urljoin

from core.models import User
from django.conf import settings
from django.db import models
from rest_framework.exceptions import ValidationError

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from logs.models import ManualDataUpload
    from sushi.models import SushiFetchAttempt


class ValidatorAPIKey(models.Model):
    FILE_UPLOAD_PATH = "/api/v1/validations/validation/file/"
    VALIDATOR_RESPONSE_TIMEOUT = 10

    api_key = models.TextField()
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)
    last_modified = models.DateTimeField(auto_now=True)

    def validation_id_to_url(self, validation_id: str) -> str:
        """
        At present this could be a classmethod, but if we start using multiple validator instances,
        it would become an instance method, so we have it as an instance method from the start
        to promote its usage as an instance method.
        """
        return urljoin(settings.COUNTER_VALIDATOR_URL, f"validation/{validation_id}/")

    def make_request(self, path: str, data: dict, files: dict = None) -> dict:
        import requests

        headers = {"Authorization": f"Api-Key {self.api_key}"}
        attrs = {"data": data}
        if files:
            attrs["files"] = files
        response = requests.post(
            urljoin(settings.COUNTER_VALIDATOR_URL, path),
            headers=headers,
            timeout=self.VALIDATOR_RESPONSE_TIMEOUT,
            **attrs,
        )
        response.raise_for_status()
        return response.json()

    def upload_file_to_validator(self, fileobj: IO[AnyStr], user_note: Optional[str] = None) -> str:
        import requests

        data = {"user_note": user_note or ""}
        try:
            result = self.make_request(self.FILE_UPLOAD_PATH, data, files={"file": fileobj})
            if not (validation_id := result.get("id")):
                logger.error("No validation id. Response was: %s", result)
                raise ValueError("No validation id returned by the validator")
            return validation_id
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 403:
                raise ValidationError(
                    "The API key is not authorized to upload to the validator.",
                    code="invalid_api_key",
                ) from e
            raise

    def upload_attempt_to_validator(self, attempt: "SushiFetchAttempt") -> str:
        user_note = (
            f"Uploaded from CELUS (SUSHI data): Platform: {attempt.credentials.platform.name}, "
            f"Organization: {attempt.credentials.organization.name}, "
            f"Report: {attempt.counter_report.code}, "
            f"Month: {attempt.start_date.strftime('%Y-%m')}"
        )
        return self.upload_file_to_validator(attempt.data_file, user_note=user_note)

    def upload_mdu_to_validator(self, mdu: "ManualDataUpload") -> str:
        user_note = (
            f"Uploaded from CELUS (manual upload): Platform: {mdu.platform.name}, "
            f"Organization: {mdu.organization.name}, Report: {mdu.report_type.short_name}"
        )
        return self.upload_file_to_validator(mdu.data_file, user_note=user_note)
