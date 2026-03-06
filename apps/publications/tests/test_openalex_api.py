"""
Tests for the OpenAlexDOIView endpoint (/api/openalex/doi/).

Mock data is based on a real OpenAlex API response for DOI 10.1135/cccc20020645
(fetched 2026-03-06):
  https://api.openalex.org/works/https://doi.org/10.1135/cccc20020645
"""

from unittest.mock import MagicMock, patch

import pytest
import requests as real_requests
from core.logic.util import text_hash
from core.tests.conftest import (  # noqa - fixtures
    authenticated_client,
    invalid_identity,
    unauthenticated_client,
    valid_identity,
)
from django.core.cache import cache

# ---------------------------------------------------------------------------
# Real-life fixture data — DOI 10.1135/cccc20020645
# ---------------------------------------------------------------------------
OPENALEX_SAMPLE_DOI = "10.1135/cccc20020645"

OPENALEX_SAMPLE_RESPONSE = {
    "id": "https://openalex.org/W2953180711",
    "doi": "https://doi.org/10.1135/cccc20020645",
    "title": "Reactivity of [1]Benzothieno[3,2-b][1]benzothiophene - Electrophilic and Metallation "
    "Reactions",
    "display_name": "Reactivity of [1]Benzothieno[3,2-b][1]benzothiophene - Electrophilic and "
    "Metallation Reactions",
    "publication_year": 2002,
    "publication_date": "2002-01-01",
    "ids": {
        "openalex": "https://openalex.org/W2953180711",
        "doi": "https://doi.org/10.1135/cccc20020645",
        "mag": "2953180711",
    },
    "language": "en",
    "primary_location": {
        "id": "doi:10.1135/cccc20020645",
        "is_oa": False,
        "landing_page_url": "https://doi.org/10.1135/cccc20020645",
        "pdf_url": None,
        "source": {
            "id": "https://openalex.org/S162571691",
            "display_name": "Collection of Czechoslovak Chemical Communications",
            "issn_l": "0010-0765",
            "issn": ["0010-0765", "1212-6950"],
            "is_oa": False,
            "is_in_doaj": False,
            "is_core": True,
            "host_organization": "https://openalex.org/P4310320253",
            "host_organization_name": "Wiley-VCH",
            "type": "journal",
        },
        "license": None,
        "version": "publishedVersion",
        "is_accepted": True,
        "is_published": True,
    },
    "type": "article",
    "indexed_in": ["crossref"],
    "open_access": {
        "is_oa": False,
        "oa_status": "closed",
        "oa_url": None,
        "any_repository_has_fulltext": False,
    },
    "authorships": [
        {
            "author_position": "first",
            "author": {
                "id": "https://openalex.org/A5041670100",
                "display_name": "Bed\u0159ich Ko\u0161ata",
                "orcid": None,
            },
            "institutions": [
                {
                    "id": "https://openalex.org/I9073902",
                    "display_name": "University of Chemistry and Technology, Prague",
                    "ror": "https://ror.org/05ggn0a85",
                    "country_code": "CZ",
                    "type": "education",
                }
            ],
            "countries": ["CZ"],
            "is_corresponding": True,
        },
        {
            "author_position": "middle",
            "author": {
                "id": "https://openalex.org/A5071157985",
                "display_name": "V\u00e1clav Kozm\u00edk",
                "orcid": None,
            },
            "institutions": [
                {
                    "id": "https://openalex.org/I9073902",
                    "display_name": "University of Chemistry and Technology, Prague",
                    "ror": "https://ror.org/05ggn0a85",
                    "country_code": "CZ",
                    "type": "education",
                }
            ],
            "countries": ["CZ"],
            "is_corresponding": False,
        },
        {
            "author_position": "last",
            "author": {
                "id": "https://openalex.org/A5101756006",
                "display_name": "Ji\u0159\u00ed Svoboda",
                "orcid": "https://orcid.org/0000-0003-2433-7743",
            },
            "institutions": [
                {
                    "id": "https://openalex.org/I9073902",
                    "display_name": "University of Chemistry and Technology, Prague",
                    "ror": "https://ror.org/05ggn0a85",
                    "country_code": "CZ",
                    "type": "education",
                }
            ],
            "countries": ["CZ"],
            "is_corresponding": False,
        },
    ],
    "cited_by_count": 44,
    "fwci": 0.7469,
    "biblio": {"volume": "67", "issue": "5", "first_page": "645", "last_page": "664"},
    "is_retracted": False,
    "primary_topic": {
        "id": "https://openalex.org/T12893",
        "display_name": "Organic Chemistry Cycloaddition Reactions",
        "score": 0.9998000264167786,
        "subfield": {
            "id": "https://openalex.org/subfields/1605",
            "display_name": "Organic Chemistry",
        },
        "field": {"id": "https://openalex.org/fields/16", "display_name": "Chemistry"},
        "domain": {"id": "https://openalex.org/domains/3", "display_name": "Physical Sciences"},
    },
    "topics": [
        {
            "id": "https://openalex.org/T12893",
            "display_name": "Organic Chemistry Cycloaddition Reactions",
            "score": 0.9998000264167786,
            "subfield": {
                "id": "https://openalex.org/subfields/1605",
                "display_name": "Organic Chemistry",
            },
            "field": {"id": "https://openalex.org/fields/16", "display_name": "Chemistry"},
            "domain": {"id": "https://openalex.org/domains/3", "display_name": "Physical Sciences"},
        },
        {
            "id": "https://openalex.org/T12191",
            "display_name": "Chemical Reaction Mechanisms",
            "score": 0.9993000030517578,
            "subfield": {
                "id": "https://openalex.org/subfields/1605",
                "display_name": "Organic Chemistry",
            },
            "field": {"id": "https://openalex.org/fields/16", "display_name": "Chemistry"},
            "domain": {"id": "https://openalex.org/domains/3", "display_name": "Physical Sciences"},
        },
    ],
    "concepts": [
        {
            "id": "https://openalex.org/C185592680",
            "wikidata": "https://www.wikidata.org/wiki/Q2329",
            "display_name": "Chemistry",
            "level": 0,
            "score": 0.8979059457778931,
        },
        {
            "id": "https://openalex.org/C59759590",
            "wikidata": "https://www.wikidata.org/wiki/Q2275927",
            "display_name": "Regioselectivity",
            "level": 3,
            "score": 0.8940051794052124,
        },
    ],
    "abstract_inverted_index": {
        "Electrophilic": [0],
        "nitration,": [1],
        "formylation": [2],
        "and": [3, 18, 35],
        "acetylation": [4],
        "of": [5, 33, 39, 43, 55, 62],
        "the": [6, 27, 40, 47],
        "title": [7],
        "heterocycle": [8],
        "1": [9, 44, 63],
        "were": [10],
        "studied.": [11],
    },
    "updated_date": "2025-11-06T03:46:38.306776",
    "created_date": "2025-10-10T00:00:00",
}

OPENALEX_ENDPOINT = "/api/openalex/doi/"


def _make_mock_response(status_code=200, json_data=None):
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.ok = status_code < 400
    mock_resp.json.return_value = json_data if json_data is not None else OPENALEX_SAMPLE_RESPONSE
    return mock_resp


@pytest.fixture(autouse=True)
def clear_openalex_cache():
    """Ensure no leftover cached data bleeds between tests."""
    cache_key = f"openalex_doi_{text_hash(OPENALEX_SAMPLE_DOI)}"
    cache.delete(cache_key)
    yield
    cache.delete(cache_key)


@pytest.mark.django_db
class TestOpenAlexDOIViewAuthentication:
    def test_unauthenticated_request_is_rejected(self, unauthenticated_client):
        resp = unauthenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})
        assert resp.status_code == 401


@pytest.mark.django_db
class TestOpenAlexDOIViewSuccess:
    """Happy-path tests."""

    @patch("requests.get")
    def test_returns_openalex_data_for_bare_doi(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response()

        resp = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert resp.status_code == 200
        data = resp.json()
        assert data["doi"] == "https://doi.org/10.1135/cccc20020645"
        assert data["publication_year"] == 2002
        assert data["cited_by_count"] == 44
        assert data["type"] == "article"
        assert data["open_access"]["oa_status"] == "closed"
        assert len(data["topics"]) == 2
        assert data["topics"][0]["display_name"] == "Organic Chemistry Cycloaddition Reactions"
        assert data["authorships"][2]["author"]["display_name"] == "Jiří Svoboda"

    @pytest.mark.parametrize(
        "doi_input",
        [
            OPENALEX_SAMPLE_DOI,
            f"https://doi.org/{OPENALEX_SAMPLE_DOI}",
            f"http://doi.org/{OPENALEX_SAMPLE_DOI}",
            f"doi.org/{OPENALEX_SAMPLE_DOI}",
            f"doi:{OPENALEX_SAMPLE_DOI}",
        ],
    )
    @patch("requests.get")
    def test_doi_prefix_normalisation(self, mock_get, doi_input, authenticated_client):
        """All common DOI prefix forms are normalised to the bare DOI before calling OpenAlex."""
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": doi_input})

        called_url = mock_get.call_args[0][0]
        assert called_url == (f"https://api.openalex.org/works/doi:{OPENALEX_SAMPLE_DOI}"), (
            f"Unexpected URL for input '{doi_input}': {called_url}"
        )

    @patch("requests.get")
    def test_upstream_url_is_correct(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        called_url = mock_get.call_args[0][0]
        assert called_url == (f"https://api.openalex.org/works/doi:{OPENALEX_SAMPLE_DOI}")


@pytest.mark.django_db
class TestOpenAlexDOIViewCaching:
    @patch("requests.get")
    def test_second_request_is_served_from_cache(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})
        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert mock_get.call_count == 1, "OpenAlex should be called only once; then from cache"

    @patch("requests.get")
    def test_cached_response_content_matches_original(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response()

        resp1 = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})
        resp2 = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert resp1.json() == resp2.json()

    @patch("requests.get")
    def test_cache_key_uses_normalised_doi(self, mock_get, authenticated_client):
        """Requesting via prefix form should populate the same cache entry as bare DOI."""
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(
            OPENALEX_ENDPOINT, {"doi": f"https://doi.org/{OPENALEX_SAMPLE_DOI}"}
        )
        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert mock_get.call_count == 1


@pytest.mark.django_db
class TestOpenAlexDOIViewApiKey:
    @patch("requests.get")
    def test_api_key_passed_when_configured(self, mock_get, authenticated_client, settings):
        settings.OPENALEX_API_KEY = "test-secret-key"
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        _, call_kwargs = mock_get.call_args
        assert call_kwargs.get("params", {}).get("api_key") == "test-secret-key"

    @patch("requests.get")
    def test_no_api_key_param_when_not_configured(self, mock_get, authenticated_client, settings):
        settings.OPENALEX_API_KEY = ""
        mock_get.return_value = _make_mock_response()

        authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        _, call_kwargs = mock_get.call_args
        assert "api_key" not in call_kwargs.get("params", {})


@pytest.mark.django_db
class TestOpenAlexDOIViewErrors:
    def test_missing_doi_param_returns_400(self, authenticated_client):
        resp = authenticated_client.get(OPENALEX_ENDPOINT)
        assert resp.status_code == 400

    def test_blank_doi_param_returns_400(self, authenticated_client):
        resp = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": "   "})
        assert resp.status_code == 400

    @patch("requests.get")
    def test_openalex_404_proxied_as_404(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response(
            status_code=404, json_data={"error": "not found"}
        )

        resp = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": "10.9999/nonexistent"})

        assert resp.status_code == 404

    @patch("requests.get")
    def test_openalex_server_error_returns_502(self, mock_get, authenticated_client):
        mock_get.return_value = _make_mock_response(status_code=500, json_data={})

        resp = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert resp.status_code == 502

    @patch("requests.get")
    def test_network_error_returns_502(self, mock_get, authenticated_client):
        mock_get.side_effect = real_requests.RequestException("connection refused")

        resp = authenticated_client.get(OPENALEX_ENDPOINT, {"doi": OPENALEX_SAMPLE_DOI})

        assert resp.status_code == 502
