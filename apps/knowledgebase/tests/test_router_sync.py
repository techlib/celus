import json
import re
from unittest.mock import patch

import pytest
import requests
import requests_mock
from api.fake_data import OrganizationAPIKeyFactory
from api.models import OrganizationAPIKey
from core.fake_data import DataSourceFactory
from core.models import DataSource
from django.db.models.signals import post_delete, post_save
from organizations.fake_data import OrganizationFactory

from knowledgebase.logic import router_sync


@pytest.fixture
def knowledgebase_source():
    return DataSourceFactory(
        short_name="test-brain",
        type=DataSource.TYPE_KNOWLEDGEBASE,
        url="https://test-brain.celus.net",
        token="test-token-12345",
    )


@pytest.fixture
def site(settings):
    settings.ALLOWED_HOSTS = ["test.celus.net"]


@pytest.fixture
def api_keys():
    # Disconnect signals to avoid triggering sync_key_prefixes during test
    from knowledgebase.signals import (
        sync_new_prefix_with_knowledgebase,
        sync_prefixes_with_knowledgebase_after_key_removal,
    )

    post_save.disconnect(sync_new_prefix_with_knowledgebase, sender=OrganizationAPIKey)
    post_delete.disconnect(
        sync_prefixes_with_knowledgebase_after_key_removal, sender=OrganizationAPIKey
    )

    try:
        org = OrganizationFactory()
        key1 = OrganizationAPIKeyFactory(prefix="prefix1", organization=org)
        key2 = OrganizationAPIKeyFactory(prefix="prefix2", organization=org)
        yield [key1, key2]
    finally:
        post_save.connect(sync_new_prefix_with_knowledgebase, sender=OrganizationAPIKey)
        post_delete.connect(
            sync_prefixes_with_knowledgebase_after_key_removal, sender=OrganizationAPIKey
        )


@pytest.mark.django_db
class TestRequestHeaders:
    def test_request_headers_with_token(self, knowledgebase_source):
        headers = router_sync.request_headers(knowledgebase_source)
        assert headers["Authorization"] == "Token test-token-12345"
        assert headers["Content-Type"] == "application/json"

    def test_request_headers_with_dollar_token(self, knowledgebase_source, settings):
        settings.KNOWLEDGEBASE_TOKEN = "settings-token"
        knowledgebase_source.token = "$"
        headers = router_sync.request_headers(knowledgebase_source)
        assert headers["Authorization"] == "Token settings-token"

    def test_request_headers_extra(self, knowledgebase_source):
        extra = {"X-Custom-Header": "custom-value", "Celus-Server-Domain": "test.celus.net"}
        headers = router_sync.request_headers(knowledgebase_source, extra)
        assert headers["X-Custom-Header"] == "custom-value"
        assert headers["Authorization"] == "Token test-token-12345"
        assert headers["Celus-Server-Domain"] == "test.celus.net"


@pytest.mark.django_db
class TestSyncKeyPrefix:
    def test_sync_key_prefix_success(self, knowledgebase_source, api_keys, site):
        response_data = {"created": ["prefix1"], "skipped": [], "deleted": ["prefix2"]}

        with requests_mock.Mocker() as m:
            m.post(
                re.compile(f"^{knowledgebase_source.url}/router/api-key-prefix/sync/"),
                text=json.dumps(response_data),
            )

            result = router_sync.sync_key_prefix(knowledgebase_source)

            assert result is not None
            assert result["created"] == ["prefix1"]
            assert result["skipped"] == []
            assert result["deleted"] == ["prefix2"]

            request_json = m.last_request.json()
            assert len(request_json) == 2
            assert {"prefix": "prefix1"} in request_json
            assert {"prefix": "prefix2"} in request_json
            assert m.last_request.headers["Celus-Server-Domain"] == "test.celus.net"

    def test_sync_key_prefix_api_error(self, knowledgebase_source, api_keys, site):
        invalid_response = {"invalid": "format"}

        with requests_mock.Mocker() as m:
            m.post(
                re.compile(f"^{knowledgebase_source.url}/router/api-key-prefix/sync/"),
                text=json.dumps(invalid_response),
            )

            with patch("knowledgebase.logic.router_sync.async_mail_admins") as mail_mock:
                result = router_sync.sync_key_prefix(knowledgebase_source)

                assert result is None
                assert mail_mock.delay.called

                assert m.last_request.headers["Celus-Server-Domain"] == "test.celus.net"

    def test_sync_key_prefix_http_error(self, knowledgebase_source, api_keys, site):
        with requests_mock.Mocker() as m:
            m.post(
                re.compile(f"^{knowledgebase_source.url}/router/api-key-prefix/sync/"),
                status_code=500,
            )

            result = router_sync.sync_key_prefix(knowledgebase_source)
            assert result is None
            assert m.last_request.headers["Celus-Server-Domain"] == "test.celus.net"

    def test_sync_key_prefix_connection_error(self, knowledgebase_source, api_keys, site):
        with requests_mock.Mocker() as m:
            m.post(
                re.compile(f"^{knowledgebase_source.url}/router/api-key-prefix/sync/"),
                exc=requests.exceptions.ConnectionError("Connection failed"),
            )

            result = router_sync.sync_key_prefix(knowledgebase_source)
            assert result is None
            assert m.last_request.headers["Celus-Server-Domain"] == "test.celus.net"

    def test_sync_key_prefix_no_api_keys(self, knowledgebase_source, site):
        response_data = {"created": [], "skipped": [], "deleted": []}

        with requests_mock.Mocker() as m:
            m.post(
                re.compile(f"^{knowledgebase_source.url}/router/api-key-prefix/sync/"),
                text=json.dumps(response_data),
            )

            result = router_sync.sync_key_prefix(knowledgebase_source)

            assert result is not None
            assert result["created"] == []
            assert m.last_request.json() == []
            assert m.last_request.headers["Celus-Server-Domain"] == "test.celus.net"
