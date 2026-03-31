from pathlib import Path

import pytest
from core.fake_data import UserFactory
from django.core.files.base import ContentFile
from django.urls import reverse
from logs.fake_data import ManualDataUploadFactory
from sushi.fake_data import FetchAttemptFactory

from test_scenarios.basic import (  # noqa - fixtures
    basic1,
    clients,
    counter_report_types,
    credentials,
    data_sources,
    identities,
    organizations,
    otp_devices,
    platforms,
    report_types,
    users,
)
from validator.fake_data import ValidatorAPIKeyFactory
from validator.models import ValidatorAPIKey


@pytest.mark.django_db
class TestValidatorAPIKeyAPI:
    def test_api_key_visibility(self, client):
        key = ValidatorAPIKeyFactory()
        client.force_login(key.user)
        resp = client.get(reverse("validator-api-key"))
        assert resp.status_code == 200
        # test other user
        other_user = UserFactory()
        client.force_login(other_user)
        resp = client.get(reverse("validator-api-key"))
        assert resp.status_code == 404

    def test_api_key_creation(self, client):
        user = UserFactory()
        client.force_login(user)
        resp = client.post(reverse("validator-api-key"), {"api_key": "test"})
        assert resp.status_code == 201
        key = ValidatorAPIKey.objects.filter(user=user).get()
        assert key.api_key == "test"
        assert key.user == user
        # test that posting another key fails
        resp = client.post(reverse("validator-api-key"), {"api_key": "test2"})
        assert resp.status_code == 400
        assert resp.json()["error"] == "API key already exists"

    def test_api_key_update(self, client):
        key = ValidatorAPIKeyFactory(api_key="old_key")
        client.force_login(key.user)
        resp = client.patch(
            reverse("validator-api-key"), {"api_key": "new_key"}, content_type="application/json"
        )
        assert resp.status_code == 200
        key.refresh_from_db()
        assert key.api_key == "new_key"

    def test_api_key_update_no_key(self, client):
        user = UserFactory()
        client.force_login(user)
        resp = client.patch(
            reverse("validator-api-key"), {"api_key": "new_key"}, content_type="application/json"
        )
        assert resp.status_code == 404
        assert resp.json()["error"] == "API key not found"


@pytest.fixture()
def mock_validator_url(settings, requests_mock):
    """
    Changes the validator URL to the test validator URL and mocks the file upload.
    """
    settings.COUNTER_VALIDATOR_URL = "https://validator.celus.net"
    requests_mock.post(
        "https://validator.celus.net/api/v1/validations/validation/file/", json={"id": "123"}
    )


@pytest.mark.django_db
class TestValidatorUploadSushiFetchAttemptAPI:
    @pytest.mark.parametrize("user_type", ["admin2", "master_admin", "su"])
    def test_upload_sushi_fetchattempt(
        self, clients, credentials, users, basic1, mock_validator_url, user_type
    ):
        """
        Test that when the user has access to the attempt, the attempt is uploaded to the validator
        and a 200 status code is returned with the validation URL.
        We check with all possible users which have access to the attempt
        (they are admins of the organization).
        """
        cr = credentials["standalone_tr"]
        with (
            Path(__file__).parent.parent.parent.parent / "test-data/counter51/DR_sample_r51.json"
        ).open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"
        fa = FetchAttemptFactory(
            data_file=data_file, credentials=cr, start_date="2022-01-01", end_date="2022-01-31"
        )
        ValidatorAPIKeyFactory(user=users[user_type])
        resp = clients[user_type].post(reverse("validator-upload-sushi-fetchattempt", args=[fa.pk]))
        assert resp.status_code == 200
        assert resp.json()["validation_url"] == "https://validator.celus.net/validation/123/"

    def test_upload_sushi_fetchattempt_bad_api_key(
        self, clients, credentials, users, basic1, requests_mock, settings
    ):
        """
        Test that when the validator returns a 403 Forbidden error, we will handle it gracefully and
        return a BadRequest error with the correct error message.
        """
        settings.COUNTER_VALIDATOR_URL = "https://validator.celus.net"
        cr = credentials["standalone_tr"]
        with (
            Path(__file__).parent.parent.parent.parent / "test-data/counter51/DR_sample_r51.json"
        ).open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"
        fa = FetchAttemptFactory(data_file=data_file, credentials=cr)
        ValidatorAPIKeyFactory(user=users["admin2"])
        requests_mock.post(
            "https://validator.celus.net/api/v1/validations/validation/file/", status_code=403
        )
        resp = clients["admin2"].post(reverse("validator-upload-sushi-fetchattempt", args=[fa.pk]))
        assert resp.status_code == 400
        assert resp.json()[0] == "The API key is not authorized to upload to the validator."

    def test_upload_sushi_fetchattempt_no_api_key(
        self, clients, credentials, users, basic1, mock_validator_url
    ):
        """
        Test that when the user does not have a ValidatorAPIKey, an HTTP 400 error is returned.
        """
        cr = credentials["standalone_tr"]
        fa = FetchAttemptFactory(credentials=cr)
        resp = clients["admin2"].post(reverse("validator-upload-sushi-fetchattempt", args=[fa.pk]))
        assert resp.status_code == 400
        assert resp.json()[0] == "No API key registered for this user"

    @pytest.mark.parametrize("user_type", ["user1", "user2", "admin1", "master_user"])
    def test_upload_sushi_fetchattempt_no_access_to_attempt(
        self, clients, credentials, users, user_type, mock_validator_url
    ):
        """
        Test that when the user does not have access to the attempt (he is not admin of the
        organization), an HTTP 404 error is returned.
        """
        cr = credentials["standalone_tr"]
        fa = FetchAttemptFactory(credentials=cr)
        ValidatorAPIKeyFactory(user=users[user_type])
        resp = clients[user_type].post(reverse("validator-upload-sushi-fetchattempt", args=[fa.pk]))
        assert resp.status_code == 404


@pytest.mark.django_db
class TestValidatorUploadManualDataUploadAPI:
    @pytest.mark.parametrize("user_type", ["admin2", "master_admin", "su"])
    def test_upload_mdu_fetchattempt(
        self,
        clients,
        users,
        basic1,
        organizations,
        platforms,
        report_types,
        mock_validator_url,
        user_type,
    ):
        """
        Test that upload of ManualDataUpload is working. The test is similar to the
        test_upload_sushi_fetchattempt, but we use a ManualDataUpload instead of a
        SushiFetchAttempt. We also check with all possible users which have access to the MDU.
        (Those that are admins of the `standalone` organization.)
        """
        mdu = ManualDataUploadFactory(organization=organizations["standalone"])
        ValidatorAPIKeyFactory(user=users[user_type])
        resp = clients[user_type].post(reverse("validator-upload-mdu", args=[mdu.pk]))
        assert resp.status_code == 200
        assert resp.json()["validation_url"] == "https://validator.celus.net/validation/123/"

    @pytest.mark.parametrize("user_type", ["user1", "user2", "admin1", "master_user"])
    def test_upload_mdu_no_access_to_mdu(self, clients, users, user_type, mock_validator_url):
        """
        Test that when the user does not have access to the MDU (he is not admin of the
        organization), an HTTP 404 error is returned.
        """
        mdu = ManualDataUploadFactory()
        ValidatorAPIKeyFactory(user=users[user_type])
        resp = clients[user_type].post(reverse("validator-upload-mdu", args=[mdu.pk]))
        assert resp.status_code == 404

    def test_upload_mdu_no_api_key(self, clients, users, basic1, mock_validator_url):
        """
        Test that when the user does not have a ValidatorAPIKey, an HTTP 400 error is returned.
        """
        mdu = ManualDataUploadFactory()
        resp = clients["admin2"].post(reverse("validator-upload-mdu", args=[mdu.pk]))
        assert resp.status_code == 400
        assert resp.json()[0] == "No API key registered for this user"
