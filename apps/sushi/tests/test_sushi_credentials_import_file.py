import io

import pytest
from django.core.files.base import ContentFile
from django.test.testcases import mock
from django.urls import reverse
from openpyxl import Workbook, load_workbook
from organizations.fake_data import OrganizationFactory
from publications.fake_data import PlatformFactory

from sushi.fake_data import CounterReportTypeFactory
from sushi.models import (
    CREDENTIAL_SHEET_NAMES_TO_VERSION,
    DeleteCredentials,
    NoCredentialSheetFoundError,
    SushiCredentials,
    SushiCredentialsImportFile,
    SushiCredentialsImportFileState,
    SushiCredentialsToImportFile,
)
from sushi.models import BrokenCredentialsMixin as BS
from sushi.tasks import (
    sushi_credentials_import_file_import_task,
    sushi_credentials_import_file_preflight_task,
)
from test_scenarios.basic import (  # noqa - fixtures
    basic1,
    clients,
    counter_report_types,
    data_sources,
    identities,
    organizations,
    platforms,
    report_types,
    users,
)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

KNOWLEDGEBASE_C5 = {
    "providers": [
        {
            "counter_version": 5,
            "provider": {"url": "https://sushi.example.com/r5/"},
            "assigned_report_types": [
                {"not_valid_after": None, "not_valid_before": None, "report_type": "TR"}
            ],
        }
    ]
}


def build_xlsx_bytes(rows: list[dict], sheet_name: str = "Credentials-COUNTER5") -> bytes:
    """Create a minimal SUSHI credentials xlsx in memory and return raw bytes."""
    wb = Workbook()
    # The function expects the credentials sheet to be the second sheet (index 1)
    ws1 = wb.active
    ws1.title = "Info"
    ws2 = wb.create_sheet(sheet_name)
    if not rows:
        return b""
    headers = list(rows[0].keys())
    ws2.append(headers)
    for row in rows:
        ws2.append([row[h] for h in headers])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_xlsx_bytes_no_credential_sheet() -> bytes:
    """Create an xlsx with no sheet in CREDENTIAL_SHEET_NAMES_TO_VERSION (e.g. only Info sheet)."""
    wb = Workbook()
    wb.active.title = "Info"
    wb.active.append(["Some", "headers"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def create_import_file(xlsx_bytes: bytes, **kwargs) -> SushiCredentialsImportFile:
    """Create and save a SushiCredentialsImportFile from raw xlsx bytes."""
    checksum, file_size = SushiCredentialsImportFile.checksum_fileobj(io.BytesIO(xlsx_bytes))
    import_file = SushiCredentialsImportFile(checksum=checksum, file_size=file_size, **kwargs)
    import_file.save()
    import_file.data_file.save("test_import.xlsx", ContentFile(xlsx_bytes), save=True)
    return import_file


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def org():
    return OrganizationFactory(name_en="TestOrg", internal_id="testorg")


@pytest.fixture
def platform():
    return PlatformFactory(name_en="TestPlatform", knowledgebase=KNOWLEDGEBASE_C5)


@pytest.fixture
def tr_crt():
    return CounterReportTypeFactory(code="TR", counter_version=5)


@pytest.fixture
def new_import_file(inmemory_media, org, platform, tr_crt):
    """
    Returns a new import file with one row.
    """
    rows = [
        {
            "organization": org.name_en,
            "publisher/vendor/platform": platform.name_en,
            "customer id": "CUST001",
            "requestor id": "",
            "api key": "",
            "platform filter": "",
            "title": "",
        }
    ]
    xlsx = build_xlsx_bytes(rows)
    return create_import_file(xlsx)


@pytest.fixture
def preflighted_file(new_import_file):
    """
    Returns a preflighted import file with one row.
    """
    new_import_file.run_preflight()
    return new_import_file


@pytest.fixture
def imported_file(preflighted_file):
    """
    Returns an imported import file from a preflighted import file.
    """
    preflighted_file.run_import()
    return preflighted_file


@pytest.mark.django_db
class TestRunPreflight:
    """Tests for SushiCredentialsImportFile.run_preflight()."""

    def generate_rows(self, org, platform):
        data = [
            {
                "publisher/vendor/platform": platform.name_en,
                "customer id": "CUST001",
                "requestor id": "REQ001",
                "api key": "",
                "platform filter": "",
                "title": "",
            }
        ]
        if org:
            data[0]["organization"] = org.name_en
        return data

    @pytest.mark.parametrize("one_org_mode", [True, False])
    def test_preflight(self, inmemory_media, org, platform, tr_crt, one_org_mode):
        """
        In one-org mode, all rows are imported for the same organization which is given to the
        importer as argument - it is not present in the rows.
        """
        before_credentials_count = SushiCredentials.objects.count()

        data = self.generate_rows(org if not one_org_mode else None, platform)
        xlsx = build_xlsx_bytes(data)
        import_file = create_import_file(xlsx, organization=org if one_org_mode else None)

        import_file.run_preflight()

        # check per-row results
        assert import_file.preflight_data, "preflight_data should not be empty"
        rows = import_file.preflight_data.get("rows", [])
        assert len(rows) == 1
        row = rows[0]
        assert "tab" in row
        assert "row" in row
        assert "status" in row

        # check stats
        stats = import_file.preflight_stats
        assert "would_create" in stats or "added" in stats, (
            f"Expected 'would_create' or 'added' in stats, got: {stats}"
        )

        # check state
        assert import_file.state == SushiCredentialsImportFileState.PREFLIGHT

        # check no sushi credentials were created
        assert SushiCredentials.objects.count() == before_credentials_count, (
            "Preflight must not create any credentials in the database"
        )

        # check annotated file was created
        assert import_file.annotated_file_preflight, (
            "annotated_file_preflight should be set after preflight"
        )

    def test_handles_unknown_platform_gracefully(self, inmemory_media, org, platform, tr_crt):
        rows = [
            {
                "organization": org.name_en,
                "publisher/vendor/platform": "UnknownPlatformXXX",
                "customer id": "CUST001",
                "requestor id": "",
                "api key": "",
                "platform filter": "",
                "title": "",
            }
        ]
        xlsx = build_xlsx_bytes(rows)
        import_file = create_import_file(xlsx)

        import_file.run_preflight()

        # State should be PREFLIGHT (not PREFLIGHT_FAILED) - errors are per-row
        assert import_file.state == SushiCredentialsImportFileState.PREFLIGHT
        rows_data = import_file.preflight_data.get("rows", [])
        assert any(r["status"] == "error" for r in rows_data), (
            "Unknown platform row should have error status"
        )

    def test_can_rerun_preflight(self, inmemory_media, org, platform, tr_crt):
        """Running preflight on the same import file multiple times should be allowed."""
        data = self.generate_rows(org, platform)
        xlsx = build_xlsx_bytes(data)
        import_file = create_import_file(xlsx)

        import_file.run_preflight()
        first_stats = import_file.preflight_stats

        import_file.run_preflight()
        assert import_file.state == SushiCredentialsImportFileState.PREFLIGHT
        assert import_file.preflight_stats == first_stats

    def test_preflight_raises_when_no_credential_sheet(self, inmemory_media):
        """run_preflight raises NoCredentialSheetFoundError when file has no credential sheet."""
        xlsx = build_xlsx_bytes_no_credential_sheet()
        import_file = create_import_file(xlsx)
        with pytest.raises(NoCredentialSheetFoundError) as exc_info:
            import_file.run_preflight()
        assert "Expected one of" in str(exc_info.value)
        for name in CREDENTIAL_SHEET_NAMES_TO_VERSION:
            assert name in str(exc_info.value)


@pytest.mark.django_db
class TestRunImport:
    """Tests for SushiCredentialsImportFile.run_import()."""

    @pytest.fixture
    def rows(self, org, platform):
        return [
            {
                "organization": org.name_en,
                "publisher/vendor/platform": platform.name_en,
                "customer id": "CUST001",
                "requestor id": "REQ001",
                "api key": "",
                "platform filter": "",
                "title": "",
            },
            {
                "organization": org.name_en,
                "publisher/vendor/platform": "UnknownPlatformXXX",
                "customer id": "CUST002",
                "requestor id": "",
                "api key": "",
                "platform filter": "",
                "title": "",
            },
        ]

    @pytest.fixture
    def preflighted_import_file(self, inmemory_media, org, platform, tr_crt, rows):
        xlsx = build_xlsx_bytes(rows)
        import_file = create_import_file(xlsx)
        import_file.run_preflight()
        import_file.refresh_from_db()
        return import_file

    def test_import(self, inmemory_media, org, preflighted_import_file):
        assert SushiCredentials.objects.count() == 0, "No credentials should exist before import"
        preflighted_import_file.run_import()

        # test import file state
        assert preflighted_import_file.state == SushiCredentialsImportFileState.IMPORTED

        # One valid row should create one credential
        assert SushiCredentials.objects.count() == 1

        # test sushi links were created
        links = SushiCredentialsToImportFile.objects.filter(import_file=preflighted_import_file)
        assert links.count() == 2, "Should create 2 links - one with credentials and one without"
        assert len([link for link in links if link.sushi_credentials]) == 1, (
            "Should create one link with credentials"
        )
        assert len([link for link in links if not link.sushi_credentials]) == 1, (
            "Should create one link without credentials"
        )
        assert all(link.was_created for link in links if link.sushi_credentials), (
            "All links with credentials should be marked as created"
        )

        # test import data and stats
        assert preflighted_import_file.import_data, "import_data should be populated"
        assert preflighted_import_file.import_stats, "import_stats should be populated"
        assert preflighted_import_file.import_data.get("rows"), "import_data should have rows"
        assert preflighted_import_file.import_stats["added"] == 1, "Should create one credential"
        assert preflighted_import_file.import_stats["error"] == 1, "Should have one error"

        # test annotated file was created
        assert preflighted_import_file.annotated_file_import, (
            "annotated_file_import should be set after import"
        )

    def test_was_created_false_for_existing_credentials(
        self, inmemory_media, org, platform, tr_crt, preflighted_import_file
    ):
        # Pre-create the credential
        SushiCredentials.objects.create(
            organization=org,
            platform=platform,
            counter_version=5,
            customer_id="CUST001",
            url="https://sushi.example.com/r5/",
        )
        preflighted_import_file.run_import()

        not_created_links = SushiCredentialsToImportFile.objects.filter(
            import_file=preflighted_import_file, sushi_credentials__isnull=False
        )
        assert len(not_created_links) == 1, "Should create one link for the pre-existing credential"
        assert not_created_links[0].was_created is False

    def test_requires_preflight_state(self, inmemory_media, org, platform, tr_crt):
        xlsx = build_xlsx_bytes(
            [
                {
                    "organization": org.name_en,
                    "publisher/vendor/platform": platform.name_en,
                    "customer id": "CUST001",
                    "requestor id": "",
                    "api key": "",
                    "platform filter": "",
                    "title": "",
                }
            ]
        )
        import_file = create_import_file(xlsx)
        # State is NEW - import should be refused

        with pytest.raises(ValueError):
            import_file.run_import()

    def test_duplicate_records_do_not_create_duplicate_links(self, inmemory_media, org, platform):
        """
        Duplicate records should not create duplicate links, but they should be annotated as
        duplicates of the first record.
        """
        row = {
            "organization": org.name_en,
            "publisher/vendor/platform": platform.name_en,
            "customer id": "CUST001",
            "requestor id": "",
            "api key": "",
            "platform filter": "",
            "title": "",
        }
        xlsx = build_xlsx_bytes([row, row, row])
        import_file = create_import_file(xlsx)
        import_file.run_preflight()
        # there should be 1 added credential, 2 duplicated credentials
        assert import_file.preflight_stats["added"] == 1
        assert import_file.preflight_stats["duplicates_skipped"] == 2
        import_file.run_import()
        # there should be 1 added credential, 2 duplicated credentials
        assert import_file.import_stats["added"] == 1
        assert import_file.import_stats["duplicates_skipped"] == 2
        # check the links
        links = SushiCredentialsToImportFile.objects.filter(import_file=import_file).order_by("row")
        assert links.count() == 3
        assert links[0].was_created is True
        assert links[1].was_created is False
        assert links[2].was_created is False
        assert links[1].sushi_credentials is None
        assert links[2].sushi_credentials is None


@pytest.mark.django_db
class TestGenerateAnnotatedFile:
    """Tests for SushiCredentialsImportFile.generate_annotated_file()."""

    def test_returned_workbook_after_import(self, inmemory_media, imported_file):
        result = imported_file.generate_annotated_file()
        assert result is not None

        assert imported_file.annotated_file_import, "annotated_file_import should be set"

        # Open the generated xlsx and check it has a status column
        buf = io.BytesIO(imported_file.annotated_file_import.read())
        wb = load_workbook(buf)
        ws = wb.worksheets[-1]
        headers = [cell.value for cell in ws[1]]
        status_like = [h for h in headers if h and "status" in str(h).lower()]
        assert status_like, f"Expected a status column, found headers: {headers}"

    def test_annotated_file_reflects_current_credential_state(self, inmemory_media, imported_file):
        """After breaking a credential, regenerating the annotated file should show it."""
        # Break the linked credential
        cred = imported_file.sushi_credentials.first()
        SushiCredentials.objects.filter(pk=cred.pk).update(broken=BS.BROKEN_SUSHI)

        imported_file.generate_annotated_file()

        buf = io.BytesIO(imported_file.annotated_file_import.read())
        wb = load_workbook(buf)
        ws = wb.worksheets[-1]
        headers = [cell.value for cell in ws[1] if cell.value]
        # There should be a 'broken' or 'health' column
        health_cols = [
            h
            for h in headers
            if h and any(w in str(h).lower() for w in ("broken", "health", "status", "verified"))
        ]
        assert health_cols, f"Expected health-related column, found: {headers}"


@pytest.mark.django_db
class TestSushiCredentialsImportFileViewSetAccess:
    """Access control: only master_admin and su can use these endpoints."""

    @pytest.mark.parametrize(
        "user_type,expected_status",
        [
            ("master_admin", 200),
            ("su", 200),
            ("master_user", 403),
            ("admin1", 403),
            ("admin2", 403),
            ("user1", 403),
            ("user2", 403),
            ("unauthenticated", 401),
        ],
    )
    def test_list_access(self, basic1, clients, user_type, expected_status):
        url = reverse("sushi-credentials-import-file-list")
        resp = clients[user_type].get(url)
        assert resp.status_code == expected_status

    @pytest.mark.parametrize(
        "user_type,expected_status",
        [
            ("master_admin", 201),
            ("su", 201),
            ("master_user", 403),
            ("admin1", 403),
            ("admin2", 403),
            ("user1", 403),
            ("user2", 403),
            ("unauthenticated", 401),
        ],
    )
    def test_create_access(self, basic1, clients, inmemory_media, user_type, expected_status):
        url = reverse("sushi-credentials-import-file-list")
        rows = [{"publisher/vendor/platform": "p", "customer id": "c"}]
        xlsx_bytes = build_xlsx_bytes(rows)
        resp = clients[user_type].post(
            url, {"data_file": io.BytesIO(xlsx_bytes)}, format="multipart"
        )
        assert resp.status_code == expected_status


@pytest.mark.django_db
class TestSushiCredentialsImportFileUpload:
    """POST / — file upload creates record in NEW state."""

    def test_upload_creates_record(self, basic1, clients, inmemory_media):
        url = reverse("sushi-credentials-import-file-list")
        rows = [{"publisher/vendor/platform": "p", "customer id": "c"}]
        xlsx_bytes = build_xlsx_bytes(rows)
        resp = clients["master_admin"].post(
            url, {"data_file": io.BytesIO(xlsx_bytes)}, format="multipart"
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["state"] == SushiCredentialsImportFileState.NEW
        assert data.get("data_file"), "data_file field should be present in response"

    def test_upload_with_optional_organization(
        self, basic1, clients, inmemory_media, organizations
    ):
        url = reverse("sushi-credentials-import-file-list")
        rows = [{"publisher/vendor/platform": "p", "customer id": "c"}]
        xlsx_bytes = build_xlsx_bytes(rows)
        resp = clients["master_admin"].post(
            url,
            {"data_file": io.BytesIO(xlsx_bytes), "organization": organizations["standalone"].pk},
            format="multipart",
        )
        assert resp.status_code == 201
        assert resp.json()["organization"] == organizations["standalone"].pk

    def test_upload_rejects_file_without_credential_sheet(self, basic1, clients, inmemory_media):
        """Upload with an xlsx that has no credential sheet returns 400 with expected names."""
        url = reverse("sushi-credentials-import-file-list")
        xlsx_bytes = build_xlsx_bytes_no_credential_sheet()
        resp = clients["master_admin"].post(
            url, {"data_file": io.BytesIO(xlsx_bytes)}, format="multipart"
        )
        assert resp.status_code == 400
        data = resp.json()
        assert "data_file" in data
        msg = data["data_file"]
        assert "Expected one of" in msg
        for name in CREDENTIAL_SHEET_NAMES_TO_VERSION:
            assert name in msg


@pytest.mark.django_db
class TestSushiCredentialsImportFilePreflightAction:
    """POST /{pk}/preflight/ — triggers async preflight task."""

    @pytest.fixture
    def import_file_obj(self, inmemory_media):
        rows = [{"publisher/vendor/platform": "p", "customer id": "c"}]
        xlsx_bytes = build_xlsx_bytes(rows)
        return create_import_file(xlsx_bytes)

    def test_preflight_transitions_state_to_preprocessing(
        self, basic1, clients, import_file_obj, settings
    ):
        url = reverse("sushi-credentials-import-file-preflight", args=[import_file_obj.pk])
        with mock.patch(
            "sushi.tasks.sushi_credentials_import_file_preflight_task.delay"
        ) as mock_task:
            resp = clients["master_admin"].post(url)
            assert resp.status_code == 200
            mock_task.assert_called_once_with(import_file_obj.pk)
        # run the task manually to check that it works
        sushi_credentials_import_file_preflight_task(import_file_obj.pk)
        import_file_obj.refresh_from_db()
        assert import_file_obj.state == SushiCredentialsImportFileState.PREFLIGHT

    def test_preflight_forbidden_for_regular_user(self, basic1, clients, import_file_obj):
        url = reverse("sushi-credentials-import-file-preflight", args=[import_file_obj.pk])
        resp = clients["user1"].post(url)
        assert resp.status_code == 403


@pytest.mark.django_db
class TestSushiCredentialsImportFileImportAction:
    """POST /{pk}/import/ — triggers async import task."""

    def test_import_transitions_to_imported(self, basic1, clients, preflighted_file, settings):
        url = reverse("sushi-credentials-import-file-import", args=[preflighted_file.pk])
        with mock.patch("sushi.tasks.sushi_credentials_import_file_import_task.delay") as mock_task:
            resp = clients["master_admin"].post(url)
            assert resp.status_code == 200
            mock_task.assert_called_once_with(preflighted_file.pk)
        # run the task manually to check that it works
        sushi_credentials_import_file_import_task(preflighted_file.pk)
        preflighted_file.refresh_from_db()
        assert preflighted_file.state == SushiCredentialsImportFileState.IMPORTED

    def test_import_from_new_state_returns_409(self, basic1, clients, inmemory_media):
        rows = [{"publisher/vendor/platform": "p", "customer id": "c"}]
        xlsx_bytes = build_xlsx_bytes(rows)
        f = create_import_file(xlsx_bytes)
        url = reverse("sushi-credentials-import-file-import", args=[f.pk])
        resp = clients["master_admin"].post(url)
        assert resp.status_code == 409

    def test_import_forbidden_for_regular_user(self, basic1, clients, preflighted_file):
        url = reverse("sushi-credentials-import-file-import", args=[preflighted_file.pk])
        resp = clients["user1"].post(url)
        assert resp.status_code == 403


@pytest.mark.django_db
class TestAnnotatedFileDownload:
    """GET /{pk}/annotated-file-preflight/ and GET /{pk}/annotated-file-import/."""

    def test_get_annotated_file_before_preflight_returns_404(
        self, basic1, clients, new_import_file
    ):
        url = reverse(
            "sushi-credentials-import-file-annotated-file-preflight", args=[new_import_file.pk]
        )
        resp = clients["master_admin"].get(url)
        assert resp.status_code == 404

    def test_get_annotated_file_preflight_returns_file(self, basic1, clients, preflighted_file):
        url = reverse(
            "sushi-credentials-import-file-annotated-file-preflight", args=[preflighted_file.pk]
        )
        resp = clients["master_admin"].get(url)
        assert resp.status_code == 200
        assert (
            resp["Content-Type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    def test_annotated_file_import_returns_file(self, basic1, clients, imported_file):
        url = reverse(
            "sushi-credentials-import-file-annotated-file-import", args=[imported_file.pk]
        )
        resp = clients["master_admin"].get(url)
        assert resp.status_code == 200
        assert (
            resp["Content-Type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )


@pytest.mark.django_db(transaction=True)
class TestSushiCredentialsImportFileDeletion:
    """DELETE /{pk}/ with delete_credentials query param."""

    @pytest.mark.parametrize("explicit_param", [True, False])
    def test_delete_none_keeps_credentials(self, basic1, clients, imported_file, explicit_param):
        """
        Test that deleting an import file with delete_credentials=none keeps the credentials.
        Also, the 'none' value is the default, so it should work without the explicit parameter.
        """
        cred_count_before = SushiCredentials.objects.count()
        assert cred_count_before > 0
        url = reverse("sushi-credentials-import-file-detail", args=[imported_file.pk])
        with mock.patch("sushi.views.plan_to_delete_credentials_task") as mock_task:
            resp = clients["master_admin"].delete(
                url + ("?delete_credentials=none" if explicit_param else "")
            )
            mock_task.delay.assert_not_called()
        assert resp.status_code == 204
        assert not SushiCredentialsImportFile.objects.filter(pk=imported_file.pk).exists()
        assert SushiCredentials.objects.count() == cred_count_before

    def test_delete_created_marks_only_created_for_deletion(self, basic1, clients, imported_file):
        url = reverse("sushi-credentials-import-file-detail", args=[imported_file.pk])
        created_cred_ids = set(
            SushiCredentialsToImportFile.objects.filter(
                import_file=imported_file, was_created=True
            ).values_list("sushi_credentials_id", flat=True)
        )
        with mock.patch("sushi.views.plan_to_delete_credentials_task") as mock_task:
            resp = clients["master_admin"].delete(url + "?delete_credentials=created")
            mock_task.delay.assert_called_once()
        assert resp.status_code == 204
        marked = SushiCredentials.objects.filter(pk__in=created_cred_ids).exclude(
            to_delete=DeleteCredentials.NO
        )
        assert marked.count() == len(created_cred_ids), (
            "All 'was_created=True' credentials should be marked for deletion"
        )

    def test_delete_all_marks_all_linked_for_deletion(self, basic1, clients, imported_file):
        url = reverse("sushi-credentials-import-file-detail", args=[imported_file.pk])
        linked_cred_ids = set(imported_file.sushi_credentials.values_list("pk", flat=True))
        with mock.patch("sushi.views.plan_to_delete_credentials_task") as mock_task:
            resp = clients["master_admin"].delete(url + "?delete_credentials=all")
            mock_task.delay.assert_called_once()
        assert resp.status_code == 204
        marked = SushiCredentials.objects.filter(pk__in=linked_cred_ids).exclude(
            to_delete=DeleteCredentials.NO
        )
        assert marked.count() == len(linked_cred_ids)

    def test_delete_forbidden_for_regular_user(self, basic1, clients, imported_file):
        url = reverse("sushi-credentials-import-file-detail", args=[imported_file.pk])
        resp = clients["user1"].delete(url)
        assert resp.status_code == 403


@pytest.mark.django_db
class TestSushiCredentialsImportFileFiltering:
    """GET /api/sushi-credentials/?import_file=<pk>[&import_file_origin=…]"""

    @pytest.fixture
    def import_with_mixed_credentials(self, inmemory_media, org, platform, tr_crt):
        """Import file linked to one *created* and one *pre-existing* credential.

        The import logic only allows one credential per (org, platform, version), so two
        different platforms are used: `platform` for the pre-existing credential and a
        fresh platform for the newly-created one.
        """
        knowledgebase2 = {
            "providers": [
                {
                    "counter_version": 5,
                    "provider": {"url": "https://sushi2.example.com/r5/"},
                    "assigned_report_types": [
                        {"not_valid_after": None, "not_valid_before": None, "report_type": "TR"}
                    ],
                }
            ]
        }
        platform2 = PlatformFactory(name_en="Platform2", knowledgebase=knowledgebase2)

        # Pre-create a credential for platform (will be matched, not created, on import).
        existing = SushiCredentials.objects.create(
            organization=org,
            platform=platform,
            counter_version=5,
            customer_id="CUST001",
            url="https://sushi.example.com/r5/",
        )
        rows = [
            # Row 1 — will be linked to the pre-existing credential above
            {
                "organization": org.name_en,
                "publisher/vendor/platform": platform.name_en,
                "customer id": "CUST001",
                "requestor id": "",
                "api key": "",
                "platform filter": "",
                "title": "",
            },
            # Row 2 — new platform → brand-new credential will be created
            {
                "organization": org.name_en,
                "publisher/vendor/platform": platform2.name_en,
                "customer id": "CUST002",
                "requestor id": "",
                "api key": "",
                "platform filter": "",
                "title": "",
            },
        ]
        xlsx = build_xlsx_bytes(rows)
        f = create_import_file(xlsx)
        f.run_preflight()
        f.run_import()
        return f, existing

    def test_filter_by_import_file_returns_only_linked_credentials(
        self, basic1, clients, inmemory_media, org, platform, tr_crt, imported_file
    ):
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(url, {"import_file": imported_file.pk})
        assert resp.status_code == 200
        data = resp.json()["results"]
        result_ids = {r["pk"] for r in data}
        linked_ids = set(imported_file.sushi_credentials.values_list("pk", flat=True))
        assert result_ids == linked_ids, (
            "Filtering by import_file should return only the linked credentials"
        )

    def test_filter_by_nonexistent_import_file_returns_empty(self, basic1, clients):
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(url, {"import_file": 99999})
        assert resp.status_code == 200
        data = resp.json()
        results = data["results"]
        assert len(results) == 0

    def test_import_file_origin_created_ids_match(
        self, basic1, clients, import_with_mixed_credentials
    ):
        f, existing = import_with_mixed_credentials
        created_ids = set(
            SushiCredentialsToImportFile.objects.filter(
                import_file=f, was_created=True
            ).values_list("sushi_credentials_id", flat=True)
        )
        assert created_ids
        assert existing.pk not in created_ids
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(
            url, {"import_file": f.pk, "import_file_origin": "created"}
        )
        result_ids = {r["pk"] for r in resp.json()["results"]}
        assert result_ids == created_ids

    def test_import_file_origin_existing_ids_match(
        self, basic1, clients, import_with_mixed_credentials
    ):
        f, existing = import_with_mixed_credentials
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(
            url, {"import_file": f.pk, "import_file_origin": "existing"}
        )
        result_ids = {r["pk"] for r in resp.json()["results"]}
        assert result_ids == {existing.pk}

    @pytest.mark.parametrize("include_filter", [True, False])
    def test_import_file_origin_all_ids_match(
        self, basic1, clients, import_with_mixed_credentials, include_filter
    ):
        """
        Test that the either import_file_origin=all or default filter includes all credentials.
        """
        f, existing = import_with_mixed_credentials
        params = {"import_file": f.pk}
        if include_filter:
            params["import_file_origin"] = "all"
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(url, params)
        result_ids = {r["pk"] for r in resp.json()["results"]}
        assert result_ids == {cred.pk for cred in f.sushi_credentials.all()}

    def test_import_file_origin_ignored_without_import_file(
        self, basic1, clients, inmemory_media, org, platform, tr_crt
    ):
        """import_file_origin without import_file should have no effect."""
        # Create one unlinked credential
        SushiCredentials.objects.create(
            organization=org,
            platform=platform,
            counter_version=5,
            customer_id="STANDALONE",
            url="https://sushi.example.com/r5/",
        )
        url = reverse("sushi-credentials-list")
        resp_all = clients["master_admin"].get(url)
        resp_filtered = clients["master_admin"].get(url, {"import_file_origin": "created"})
        assert resp_all.json()["results"] == resp_filtered.json()["results"], (
            "import_file_origin without import_file should not change results"
        )

    def test_import_file_origin_with_two_import_files(
        self, basic1, clients, inmemory_media, org, platform, tr_crt
    ):
        """
        Test that when the credentials are created in one import file and pre-existing in another,
        that the filtering by import_file_origin works as expected.
        It should only consider the status in the import file that is being filtered by.
        """
        data = [
            {
                "organization": org.name_en,
                "publisher/vendor/platform": platform.name_en,
                "customer id": "CUST001",
                "requestor id": "",
                "api key": "",
                "platform filter": "",
                "title": "",
            }
        ]
        f1 = create_import_file(build_xlsx_bytes(data))
        f1.run_preflight()
        f1.run_import()
        f1.refresh_from_db()
        assert f1.sushi_credentials.count() == 1
        creds = f1.sushi_credentials.first()
        link1 = SushiCredentialsToImportFile.objects.get(import_file=f1, sushi_credentials=creds)
        assert link1.was_created is True
        # do second import
        f2 = create_import_file(build_xlsx_bytes(data))
        f2.run_preflight()
        f2.run_import()
        f2.refresh_from_db()
        assert f2.sushi_credentials.count() == 1
        link2 = SushiCredentialsToImportFile.objects.get(import_file=f2, sushi_credentials=creds)
        assert link2.was_created is False

        # query the api with import_file_origin=created and the first import file
        url = reverse("sushi-credentials-list")
        resp = clients["master_admin"].get(
            url, {"import_file": f1.pk, "import_file_origin": "created"}
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) == 1
        assert results[0]["pk"] == creds.pk, "The created credential should be returned"

        # query the api with import_file_origin=existing and the first import file
        resp = clients["master_admin"].get(
            url, {"import_file": f1.pk, "import_file_origin": "existing"}
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) == 0, "No pre-existing credentials should be returned"

        # query the api with import_file_origin=created and the second import file
        resp = clients["master_admin"].get(
            url, {"import_file": f2.pk, "import_file_origin": "created"}
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) == 0, "No created credentials should be returned"

        # query the api with import_file_origin=existing and the second import file
        resp = clients["master_admin"].get(
            url, {"import_file": f2.pk, "import_file_origin": "existing"}
        )
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) == 1, "The pre-existing credential should be returned"
        assert results[0]["pk"] == creds.pk, "The pre-existing credential should be returned"
