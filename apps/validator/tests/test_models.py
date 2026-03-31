import io
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

import pytest
import requests_mock
from django.core.files.base import ContentFile
from django.core.files.uploadhandler import MemoryFileUploadHandler
from django.http.request import MultiPartParser
from rest_framework.exceptions import ValidationError
from sushi.fake_data import FetchAttemptFactory

from validator.fake_data import ValidatorAPIKeyFactory


def parse_multipart_request(data: bytes) -> dict:
    """
    Parse a multipart/form-data request body and return a flat dict.

    Text fields map to ``str``. File fields map to ``bytes`` (full content).
    """
    if not data.startswith(b"--"):
        raise ValueError("Body does not start with a multipart boundary")
    first_line_end = data.find(b"\r\n")
    if first_line_end == -1:
        raise ValueError("Malformed multipart body (no first line terminator)")
    boundary = data[:first_line_end][2:]
    boundary_str = boundary.decode("ascii")
    meta = {
        "CONTENT_TYPE": f"multipart/form-data; boundary={boundary_str}",
        "CONTENT_LENGTH": str(len(data)),
    }
    parser = MultiPartParser(meta, io.BytesIO(data), [MemoryFileUploadHandler()])
    post, files = parser.parse()
    result = {}
    for key in post:
        values = post.getlist(key)
        result[key] = values[0] if len(values) == 1 else values
    for key in files:
        f = files[key]
        result[key] = f.read()
    return result


@pytest.mark.django_db
class TestValidatorAPIKey:
    def test_make_request(self, settings):
        settings.COUNTER_VALIDATOR_URL = "https://validator.celus.net"
        key = ValidatorAPIKeyFactory()
        with requests_mock.Mocker() as m:
            m.post("https://validator.celus.net/foo/bar/", json={"id": "123"})
            resp = key.make_request("/foo/bar/", {"user_note": "Uploaded from CELUS"})
            assert resp == {"id": "123"}
            assert m.last_request.headers["Authorization"] == f"Api-Key {key.api_key}"
            # ``make_request`` without ``files`` sends application/x-www-form-urlencoded
            assert {
                k: v[0] for k, v in parse_qs(m.last_request.text, keep_blank_values=True).items()
            } == {"user_note": "Uploaded from CELUS"}

    def test_upload_file_to_validator(self, settings):
        settings.COUNTER_VALIDATOR_URL = "https://validator.celus.net"
        key = ValidatorAPIKeyFactory()
        test_file = (
            Path(__file__).parent.parent.parent.parent / "test-data/counter51/DR_sample_r51.json"
        )
        with requests_mock.Mocker() as m:
            # mock the file upload
            m.post(
                "https://validator.celus.net/api/v1/validations/validation/file/",
                json={"id": "123"},
            )
            resp = key.upload_file_to_validator(
                open(test_file, "rb"), user_note="Uploaded from CELUS"
            )
            assert resp == "123"
            assert m.last_request.headers["Authorization"] == f"Api-Key {key.api_key}"
            parsed = parse_multipart_request(m.last_request.body)
            assert parsed["user_note"] == "Uploaded from CELUS"
            assert parsed["file"] == test_file.read_bytes()

    def test_upload_sushi_fetchattempt(self):
        key = ValidatorAPIKeyFactory()
        with (
            Path(__file__).parent.parent.parent.parent / "test-data/counter51/DR_sample_r51.json"
        ).open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"
        fa = FetchAttemptFactory(data_file=data_file)
        with patch(
            "validator.models.ValidatorAPIKey.upload_file_to_validator"
        ) as upload_file_to_validator_mock:
            upload_file_to_validator_mock.return_value = "123"

            resp = key.upload_attempt_to_validator(fa)
            assert resp == "123"
            assert upload_file_to_validator_mock.called
            assert upload_file_to_validator_mock.call_args[0][0] == fa.data_file
            user_note = upload_file_to_validator_mock.call_args[1]["user_note"]
            # check the name of the platform, organization and month are present in the user note
            assert fa.credentials.platform.name in user_note
            assert fa.credentials.organization.name in user_note
            assert fa.start_date.strftime("%Y-%m") in user_note

    def test_upload_attempt_bad_api_key(self, settings):
        """
        Test that when the validator returns a 403 Forbidden error, we will handle it gracefully and
        return a ValidationError.
        """
        settings.COUNTER_VALIDATOR_URL = "https://validator.celus.net"
        key = ValidatorAPIKeyFactory()
        fa = FetchAttemptFactory()
        with requests_mock.Mocker() as m:
            m.post(
                "https://validator.celus.net/api/v1/validations/validation/file/", status_code=403
            )
            with pytest.raises(ValidationError):
                key.upload_attempt_to_validator(fa)
