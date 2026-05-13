import copy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from core.logic.dates import month_end, parse_date
from core.models import UL_ORG_ADMIN
from django.core.files.base import ContentFile
from django.db.models import Sum
from sushi.fake_data import FetchAttemptFactory
from sushi.models import AttemptStatus, SushiCredentials, SushiFetchAttempt
from sushi.tests.conftest import counter_report_type, counter_report_type_named  # noqa

from logs.fake_data import ImportBatchFactory
from test_scenarios.basic import (  # noqa - fixtures
    counter_report_types,
    credentials,
    data_sources,
    organizations,
    platforms,
    report_types,
)

from ..exceptions import DataAlreadyPresent, UnknownMetric
from ..logic.attempt_import import import_one_sushi_attempt
from ..models import ImportBatch, Metric
from ..tasks import import_one_sushi_attempt_task


@pytest.fixture(scope="module")
def tr_with_warning_json_template():
    """TR with sample data + header warning; used to build JSON with a chosen Exception Code."""
    path = Path(__file__).parent / "data/counter5/5_TR_with_warning.json"
    with path.open() as f:
        return json.load(f)


@pytest.mark.django_db
class TestAttemptImport:
    """
    Test functionality for import attempts
    """

    @pytest.mark.parametrize(["hash_matches"], [(True,), (False,)])
    def test_counter4_br2_import(
        self, organizations, counter_report_type_named, platforms, hash_matches
    ):
        cr_type = counter_report_type_named("BR2", version=4)

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=4,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )
        correct_checkum = "c6135b6b06065a572e18c3cf8a8b4ab643d906385c8cc10fcdd120a4e798d4d8"
        with (Path(__file__).parent / "data/counter4/counter4_br2_one_month.tsv").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.tsv"

        fetch_attempt = SushiFetchAttempt.objects.create(
            credentials=creds,
            counter_report=cr_type,
            start_date="2018-02-01",
            end_date="2018-02-28",
            data_file=data_file,
            file_size=1285,
            checksum=correct_checkum if hash_matches else "foobarbaz",
            credentials_version_hash=creds.compute_version_hash(),
            status=AttemptStatus.IMPORTING,
        )

        with patch("core.models.SourceFileMixin._send_error_mail") as mail_mock:
            import_one_sushi_attempt(fetch_attempt)

        if hash_matches:
            assert fetch_attempt.status == AttemptStatus.SUCCESS
            assert fetch_attempt.import_batch.accesslog_set.count() == 3
            assert not mail_mock.called, "email to admin was not sent"
        else:
            assert fetch_attempt.status == AttemptStatus.IMPORT_FAILED
            assert fetch_attempt.import_batch is None
            assert mail_mock.called, "email to admin was sent"

    def test_counter4_jr2_import(self, organizations, counter_report_types, platforms):
        cr_type = counter_report_types["jr2"]

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=4,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        with (Path(__file__).parent / "data/counter4/4_JR2_denials.tsv").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.tsv"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=creds,
            counter_report=cr_type,
            start_date="2018-01-01",
            end_date="2018-12-31",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt(fetch_attempt)

        assert fetch_attempt.status == AttemptStatus.SUCCESS
        assert fetch_attempt.import_batch.accesslog_set.count() == 2
        assert fetch_attempt.import_batch.accesslog_set.aggregate(total=Sum("value"))["total"] == 5

    def test_counter4_jr1_empty_import(self, organizations, counter_report_type_named, platforms):
        cr_type = counter_report_type_named("JR1", version=4)

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=4,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        with (Path(__file__).parent / "data/counter4/counter4_jr1_empty.tsv").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.tsv"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=creds,
            counter_report=cr_type,
            start_date="2020-01-01",
            end_date="2020-01-31",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt(fetch_attempt)

        assert fetch_attempt.status == AttemptStatus.NO_DATA

    @pytest.mark.parametrize(
        "status, passed",
        (
            (AttemptStatus.INITIAL, False),
            (AttemptStatus.DOWNLOADING, False),
            (AttemptStatus.IMPORTING, True),
            (AttemptStatus.SUCCESS, False),
            (AttemptStatus.NO_DATA, False),
            (AttemptStatus.IMPORT_FAILED, False),
            (AttemptStatus.PARSING_FAILED, False),
            (AttemptStatus.DOWNLOAD_FAILED, False),
            (AttemptStatus.NOT_USED, False),
        ),
    )
    def test_import_precondition_error(
        self, status, passed, counter_report_type, organizations, platforms
    ):
        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=5,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        fetch_attempt = SushiFetchAttempt.objects.create(
            credentials=creds,
            counter_report=counter_report_type,
            start_date="2018-01-01",
            end_date="2018-12-31",
            data_file=ContentFile("{}", name="something.tsv"),
            file_size=2,
            checksum="235f39119e6330a32dca23b58e651fcc477c1918f75a100093eee91cf3e9f345",
            credentials_version_hash=creds.compute_version_hash(),
            status=status,
        )

        if passed:
            fetch_attempt.check_importable()
        else:
            with pytest.raises(ValueError):
                fetch_attempt.check_importable()

    def test_counter5_tr_warning(self, organizations, counter_report_type_named, platforms):
        cr_type = counter_report_type_named("TR", version=5)

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=5,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        with (Path(__file__).parent / "data/counter5/5_TR_with_warning.json").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=creds,
            counter_report=cr_type,
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt(fetch_attempt)

        assert fetch_attempt.status == AttemptStatus.SUCCESS
        assert fetch_attempt.import_batch.accesslog_set.count() == 8
        assert fetch_attempt.error_code == "3032"
        assert fetch_attempt.log == (
            "Errors: \n\nWarnings: Warning #3032: Usage No Longer Available for Requested Dates"
        )

    @pytest.mark.parametrize(
        ["filename", "report_type", "counter_version", "start_date", "status"],
        [
            (
                "counter5/5_TR_ProQuestEbookCentral.json",
                "TR",
                5,
                "2018-04-01",
                AttemptStatus.SUCCESS,
            ),
            (
                "counter5/5_TR_ProQuestEbookCentral_exception.json",
                "TR",
                5,
                "2018-04-01",
                AttemptStatus.IMPORT_FAILED,
            ),
            ("counter5/5_TR_with_warning.json", "TR", 5, "2018-04-01", AttemptStatus.SUCCESS),
            (
                "counter51/DR_sample_r51-one-month.json",
                "DR",
                51,
                "2018-11-01",
                AttemptStatus.NO_DATA,
            ),
            (
                "counter51/DR_sample_r51-one-month.json",
                "DR",
                51,
                "2022-01-01",
                AttemptStatus.SUCCESS,
            ),
        ],
    )
    def test_counter5_imports(
        self,
        organizations,
        counter_report_type_named,
        platforms,
        filename,
        report_type,
        counter_version,
        start_date,
        status,
    ):
        cr_type = counter_report_type_named(report_type, version=counter_version)

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=counter_version,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        with (Path(__file__).parent / f"data/{filename}").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=creds,
            counter_report=cr_type,
            start_date=start_date,
            end_date=month_end(parse_date(start_date)),
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt(fetch_attempt)

        assert fetch_attempt.status == status, "check status"

    @pytest.mark.parametrize("autocreate", (True, False))
    def test_auto_create_metrics(
        self, organizations, counter_report_types, platforms, autocreate, settings
    ):
        settings.AUTOMATICALLY_CREATE_METRICS = autocreate

        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=5,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )

        with (Path(__file__).parent / "data/counter5/C5_PR_test.json").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "C5_PR_test.json"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=creds,
            counter_report=counter_report_types["pr"],
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        if autocreate:
            metric_count = Metric.objects.count()
            import_one_sushi_attempt(fetch_attempt)
            assert metric_count + 7 == Metric.objects.count(), "7 new metrics created"
        else:
            metric_count = Metric.objects.count()
            with pytest.raises(UnknownMetric):
                import_one_sushi_attempt(fetch_attempt)
            assert metric_count == Metric.objects.count(), "no new metric created"

    def test_wiping_empty_ibs(
        self, organizations, counter_report_types, platforms, credentials, report_types
    ):
        # existing empty ib
        ib = ImportBatchFactory(
            date="2018-04-01",
            platform=platforms["standalone"],
            report_type=report_types["tr"],
            organization=organizations["standalone"],
        )
        assert ib.pk is not None
        assert ib.accesslog_set.all().count() == 0, "new ib is empty"

        with (Path(__file__).parent / "data/counter5/counter5_tr_test1.json").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=credentials["standalone_tr"],
            counter_report=counter_report_types["tr"],
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt(fetch_attempt)

        assert fetch_attempt.status == AttemptStatus.SUCCESS
        assert ImportBatch.objects.filter(pk=ib.pk).exists() is False, "empty ib was deleted"

        # existing ib with data
        ib = ImportBatch.objects.order_by("pk").last()
        fetch_attempt = FetchAttemptFactory.create(
            credentials=credentials["standalone_tr"],
            counter_report=counter_report_types["tr"],
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )
        with pytest.raises(DataAlreadyPresent):
            import_one_sushi_attempt(fetch_attempt)

        assert ImportBatch.objects.filter(pk=ib.pk).exists() is True, "non-empty ib exists"

    def test_clashing_import_batch_saved(
        self, organizations, counter_report_types, platforms, credentials, report_types
    ):
        with (Path(__file__).parent / "data/counter5/counter5_tr_test1.json").open() as f:
            data_file = ContentFile(f.read())
            data_file.name = "something.json"

        fetch_attempt = FetchAttemptFactory.create(
            credentials=credentials["standalone_tr"],
            counter_report=counter_report_types["tr"],
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

        import_one_sushi_attempt_task(fetch_attempt.pk)
        fetch_attempt.refresh_from_db()

        assert fetch_attempt.status == AttemptStatus.SUCCESS

        # do another attempt for the same date
        ib = fetch_attempt.import_batch
        fetch_attempt = FetchAttemptFactory.create(
            credentials=credentials["standalone_tr"],
            counter_report=counter_report_types["tr"],
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )
        # we run the task, but without delay, so it runs synchronously as normal function
        import_one_sushi_attempt_task(fetch_attempt.pk)
        fetch_attempt.refresh_from_db()

        assert fetch_attempt.status == AttemptStatus.IMPORT_FAILED
        assert fetch_attempt.import_batch is None
        assert fetch_attempt.clashing_import_batch == ib


@pytest.mark.django_db
class TestImportErrorCodeFromJson:
    """
    Builds COUNTER5 TR JSON on the fly and checks that `Report_Header.Exceptions[].Code`
    is normalized into `SushiFetchAttempt.error_code` after import.

    Uses real nibbler + nigiri parsing (no mocks). Well-formed COUNTER warning codes yield
    SUCCESS;     invalid ``Code`` shapes (dict, list, ``null``) are treated as fatal by nigiri,
    ``validate_data`` raises; ``None`` maps to an empty ``error_code``, other invalid
    types map to ``unknown``.
    """

    @staticmethod
    def _fetch_attempt_with_json(
        payload: dict, counter_report_type_named, organizations, platforms
    ):
        cr_type = counter_report_type_named("TR", version=5)
        creds = SushiCredentials.objects.create(
            organization=organizations["empty"],
            platform=platforms["empty"],
            counter_version=5,
            lock_level=UL_ORG_ADMIN,
            url="http://a.b.c/",
        )
        raw = json.dumps(payload, ensure_ascii=False)
        data_file = ContentFile(raw.encode("utf-8"))
        data_file.name = "synthesized-tr.json"
        return FetchAttemptFactory.create(
            credentials=creds,
            counter_report=cr_type,
            start_date="2018-04-01",
            end_date="2018-04-30",
            data_file=data_file,
            status=AttemptStatus.IMPORTING,
        )

    @pytest.mark.parametrize(
        ("code_in_json", "expected_error_code", "expected_status"),
        (
            pytest.param(3032, "3032", AttemptStatus.SUCCESS, id="int-warning"),
            pytest.param("3032", "3032", AttemptStatus.SUCCESS, id="str-warning"),
            pytest.param(3040, "3040", AttemptStatus.SUCCESS, id="int-partial-data-warning"),
            pytest.param({"k": "v"}, "unknown", AttemptStatus.IMPORT_FAILED, id="dict-code"),
            pytest.param([], "unknown", AttemptStatus.IMPORT_FAILED, id="list-empty-code"),
            pytest.param(["3032"], "unknown", AttemptStatus.IMPORT_FAILED, id="list-nonempty-code"),
            pytest.param(True, "True", AttemptStatus.IMPORT_FAILED, id="bool-code-int-subclass"),
            pytest.param(None, "", AttemptStatus.IMPORT_FAILED, id="null-code"),
        ),
    )
    def test_warning_code_from_report_header_normalized_after_import(
        self,
        tr_with_warning_json_template,
        counter_report_type_named,
        organizations,
        platforms,
        code_in_json,
        expected_error_code,
        expected_status,
    ):
        data = copy.deepcopy(tr_with_warning_json_template)
        data["Report_Header"]["Exceptions"][0]["Code"] = code_in_json

        fetch_attempt = self._fetch_attempt_with_json(
            data, counter_report_type_named, organizations, platforms
        )
        import_one_sushi_attempt(fetch_attempt)
        fetch_attempt.refresh_from_db()

        assert fetch_attempt.status == expected_status
        assert fetch_attempt.error_code == expected_error_code
