import logging
import traceback
from urllib.parse import urljoin

import requests
from api.models import OrganizationAPIKey
from core.logic.util import this_celus_domain
from core.models import DataSource
from core.tasks import async_mail_admins
from django.conf import settings
from rest_framework.exceptions import ValidationError

from knowledgebase.serializers import SyncRouteOutputSerializer

logger = logging.getLogger(__name__)


def request_headers(source, request_headers_extra=None) -> dict:
    token = source.token if source.token != "$" else settings.KNOWLEDGEBASE_TOKEN
    res = {"Authorization": f"Token {token}", "Content-Type": "application/json"}
    if request_headers_extra:
        res.update(request_headers_extra)
    return res


def sync_key_prefix(source: DataSource) -> dict | None:
    url = urljoin(source.url, "/router/api-key-prefix/sync/")
    prefixes = OrganizationAPIKey.objects.values_list("prefix", flat=True)
    data = [{"prefix": e} for e in prefixes]

    try:
        resp = requests.post(
            url,
            json=data,
            headers=request_headers(source, {"Celus-Server-Domain": this_celus_domain()}),
        )
        resp.raise_for_status()
        serializer = SyncRouteOutputSerializer(data=resp.json())
        serializer.is_valid(raise_exception=True)
    except ValidationError as e:
        logger.warning("Failed to sync routes due to API error!")
        async_mail_admins.delay("Failed to sync router prefixes due to API Error", str(e))
        return None
    except Exception as e:
        logger.info("Failed to sync routes - %s", e)
        async_mail_admins.delay("Failed to sync routes - %s", f"{e}\n\n{traceback.format_exc()}")
        return None

    return serializer.validated_data
