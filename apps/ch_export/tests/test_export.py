from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from core.fake_data import UserFactory
from core.models import SourceFileMixin
from django.conf import ImproperlyConfigured
from django.core.files.storage.memory import ContentFile
from django.core.management import call_command
from django.utils import timezone
from logs.fake_data import (
    ImportBatchFullFactory,
    InterestGroupFactory,
    ManualDataUploadFactory,
    MetricFactory,
)
from logs.logic.custom_import import import_custom_data
from logs.logic.data_import import import_counter_records
from logs.logic.export_analytical.exports.generic import AnalyticalExportBackend
from logs.logic.export_analytical.exports.hcube import get_dynamic_cube
from logs.models import (
    AccessLog,
    ImportBatch,
    MduMethod,
    MduState,
    ReportInterestMetric,
    ReportMaterializationSpec,
    ReportType,
)
from logs.tests.conftest import counter_records, report_type_nd  # noqa - fixture
from organizations.fake_data import OrganizationFactory
from organizations.models import Organization, UserOrganization
from organizations.tests.conftest import organizations  # noqa - fixture
from publications.fake_data import PlatformFactory
from publications.models import Title
from publications.tests.conftest import interest_rt  # noqa - fixture
from sushi.fake_data import CounterReportTypeFactory
from tags.fake_data import TagForTitleFactory
from tags.models import AccessibleBy

from ch_export.cubes import ch_export_client
from ch_export.fake_data import AccessLogExportFactory
from ch_export.models import AccessLogExport, AccessLogExportBatch, AccessLogExportTask
from test_scenarios.counter_data import (
    counter_report_types,  # noqa - fixture
    dimensions,  # noqa - fixture
    dr,  # noqa - fixture
    dr51,  # noqa - fixture
    ir,  # noqa - fixture
    ir51,  # noqa - fixture
    ir51_m1,  # noqa - fixture
    ir_m1,  # noqa - fixture
    pr,  # noqa - fixture
    pr51,  # noqa - fixture
    tr,  # noqa - fixture
    tr51,  # noqa - fixture
)


@pytest.mark.django_db
class TestAccessLogExportTaskExport:
    @pytest.fixture
    def organization(self):
        return Organization.objects.create(name="Test Org", short_name="test")

    @pytest.fixture
    def report_type(self):
        return ReportType.objects.create(name="Test Report", short_name="tr")

    @pytest.fixture
    def export(self, organization):
        return AccessLogExport.objects.create(organization=organization)

    @pytest.fixture
    def task(self, export, report_type):
        batch = AccessLogExportBatch.objects.create(export=export)
        return AccessLogExportTask.objects.create(batch=batch, report_type=report_type)

    @pytest.fixture
    def mock_setup(self):
        """Central fixture for all mocking setup"""
        with (
            patch("logs.logic.export_analytical.HCubeExport") as mock_hcube,
            patch("ch_export.models.AccessLogExport.ch_backend") as mock_ch_backend,
        ):
            mock_backend = Mock()
            mock_ch_backend.return_value = mock_backend
            mock_instance = Mock()
            mock_hcube.return_value = mock_instance

            yield {
                "hcube": mock_hcube,
                "ch_backend": mock_ch_backend,
                "backend": mock_backend,
                "instance": mock_instance,
            }

    def _assert_common_behavior(self, task, mocks):
        """Helper to assert common behavior across tests"""
        # Verify timestamps are set
        assert task.started is not None
        assert task.finished is not None
        assert task.started <= task.finished

        # Verify HCubeExport was called
        mocks["hcube"].assert_called_once()
        call_kwargs = mocks["hcube"].call_args[1]

        # Verify required parameters
        assert call_kwargs["table"] == "tr"
        assert call_kwargs["report_type"] == task.report_type
        assert call_kwargs["organization"] == task.batch.export.organization
        assert call_kwargs["cube_backend"] == mocks["backend"]
        assert "stderr" in call_kwargs

        return call_kwargs

    def test_export_with_error(self, task, mock_setup):
        mock_setup["instance"].export.side_effect = ValueError("Test error")

        with pytest.raises(ValueError):
            task.export_to_ch()

        assert "Test error" in task.error
        assert "Log follows:" in task.error
        self._assert_common_behavior(task, mock_setup)

    def test_cleanup_on_error(self, task, mock_setup):
        mock_setup["instance"].export.side_effect = ValueError("XXX Test error")

        # Record original values
        original_values = {"started": task.started, "finished": task.finished, "error": task.error}

        with pytest.raises(ValueError):
            task.export_to_ch()

        task.refresh_from_db()
        assert task.started != original_values["started"]
        assert task.finished != original_values["finished"]
        assert task.error != original_values["error"]
        assert task.started < task.finished
        assert "XXX Test error" in task.error


@pytest.mark.clickhouse
@pytest.mark.usefixtures("ch_export_clickhouse")
@pytest.mark.django_db(transaction=True)
class TestWithoutClickhouse:
    def test_export_without_clickhouse_fails(self, settings):
        settings.CLICKHOUSE_SYNC_ACTIVE = False
        settings.CLICKHOUSE_QUERY_ACTIVE = False

        ib = ImportBatchFullFactory.create()
        exp = AccessLogExportFactory.create(organization=ib.organization)
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="1"
        )
        with pytest.raises(ImproperlyConfigured):
            task.export_to_ch()


@pytest.mark.clickhouse
@pytest.mark.usefixtures("clickhouse_db", "ch_export_clickhouse")
@pytest.mark.django_db(transaction=True)
class TestRealAccessLogExportTaskExport:
    @classmethod
    def table_exists(cls, db, table):
        return ch_export_client.execute(f"EXISTS TABLE {db}.{table}")[0][0] == 1

    @classmethod
    def table_count(cls, db, table):
        return ch_export_client.execute(f"SELECT COUNT(*) FROM {db}.{table}")[0][0]

    @classmethod
    def assert_last_update_between(cls, db, table, before, after):
        last_updates = ch_export_client.execute(f"SELECT last_update FROM {db}.{table}")
        assert last_updates, "There should be records in the exported table"
        assert all(before <= row[0] <= after for row in last_updates), (
            f"last_update should be between {before} and {after}"
        )

    def test_basic_sync(self):
        ib = ImportBatchFullFactory.create()
        exp = AccessLogExportFactory.create(organization=ib.organization)
        assert not self.table_exists(exp.ch_database, ib.report_type.short_name)
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.error == ""
        assert self.table_exists(exp.ch_database, ib.report_type.short_name)
        assert self.table_count(exp.ch_database, ib.report_type.short_name) > 0
        assert self.table_count(exp.ch_database, ib.report_type.short_name) == ib.record_count

    def test_export_after_new_data(self):
        ib = ImportBatchFullFactory.create()
        exp = AccessLogExportFactory.create(organization=ib.organization)
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="1"
        )
        task.export_to_ch()
        count = self.table_count(exp.ch_database, ib.report_type.short_name)
        assert task.stats["new_records_count"] == count
        assert task.stats["deleted_ibs_count"] == 0
        assert task.stats["new_ibs_count"] == 1
        assert task.stats["total_ib_count"] == 1

        # create new data
        ImportBatchFullFactory.create(organization=ib.organization, report_type=ib.report_type)
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="2"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.error == ""
        new_count = self.table_count(exp.ch_database, ib.report_type.short_name)
        assert new_count > count
        assert task.stats["new_records_count"] == (new_count - count)
        assert task.stats["deleted_ibs_count"] == 0
        assert task.stats["new_ibs_count"] == 1
        assert task.stats["total_ib_count"] == 2

    def test_export_after_deleted_data(self):
        ib = ImportBatchFullFactory.create()
        ib2 = ImportBatchFullFactory.create(
            organization=ib.organization, report_type=ib.report_type
        )
        exp = AccessLogExportFactory.create(organization=ib.organization)
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="1"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.error == ""
        assert task.stats["deleted_ibs_count"] == 0
        assert task.stats["new_ibs_count"] == 2
        assert task.stats["total_ib_count"] == 2
        assert task.stats["new_records_count"] == 40

        # delete the second import batch
        ib2.delete()
        task = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="2"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.stats["deleted_ibs_count"] == 1
        assert task.stats["new_ibs_count"] == 0
        assert task.stats["total_ib_count"] == 1
        assert task.stats["new_records_count"] == 0

    @pytest.mark.parametrize(
        "counter_rt",
        [
            pytest.param(False, id="counter_rt__table_dropped"),
            pytest.param(True, id="counter_rt__table_emptied"),
        ],
    )
    def test_obsolete_report_type_table_cleaned_up(self, counter_rt):
        """
        When all data for a report type is deleted between export runs, the next export
        should clean up the corresponding ClickHouse table:

        - Non-COUNTER report types (no CounterReportType link): the table should be dropped.

        - COUNTER report types (linked to a COUNTER 5.x CounterReportType): the table
          should remain but be empty (these reports should be always present in the export)
        """
        if counter_rt:
            crt = CounterReportTypeFactory.create()
            ib = ImportBatchFullFactory.create(report_type=crt.report_type)
        else:
            ib = ImportBatchFullFactory.create()

        rt = ib.report_type
        exp = AccessLogExportFactory.create(organization=ib.organization)
        assert rt in list(exp.report_types())

        # First export: populate the CH table for the report type
        export_batch1 = exp.create_batch(start_tasks=False)
        for report_type in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch1, report_type=report_type, task_id=f"{report_type.short_name}-1"
            )
            task.export_to_ch()
        assert self.table_exists(exp.ch_database, rt.short_name)
        assert self.table_count(exp.ch_database, rt.short_name) > 0

        # Delete all import batches — removes non-whitelisted RTs from report_types()
        ib.delete()

        assert (rt in list(exp.report_types())) == counter_rt, (
            "After deleting all data, only whitelisted report types should remain in report_types()"
        )

        # Plant an unrelated table in the export DB to verify it survives the cleanup
        unrelated_table = "unrelated_custom_tool_data"
        ch_export_client.execute(
            f"CREATE TABLE IF NOT EXISTS {exp.ch_database}.{unrelated_table} "
            "(id UInt32) ENGINE = MergeTree() ORDER BY id"
        )
        assert self.table_exists(exp.ch_database, unrelated_table)

        # Second export: non-whitelisted RT gets no task; whitelisted RT gets a task that
        # empties the table via the normal _pre_export() diff
        export_batch2 = exp.create_batch(start_tasks=False)
        for report_type in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch2, report_type=report_type, task_id=f"{report_type.short_name}-2"
            )
            task.export_to_ch()

        if counter_rt:
            assert self.table_exists(exp.ch_database, rt.short_name)
            assert self.table_count(exp.ch_database, rt.short_name) == 0, (
                "COUNTER report type table should exist but be empty - all data is deleted"
            )
        else:
            assert not self.table_exists(exp.ch_database, rt.short_name), (
                "non-COUNTER report type table should be dropped after all data is deleted"
            )
        assert self.table_exists(exp.ch_database, unrelated_table), (
            "Unrelated tables in the export database must not be removed during cleanup"
        )

    def test_export_with_interest_and_materialization(
        self, counter_records, organizations, report_type_nd, interest_rt
    ):
        """
        Test export in presence of interest and materialized reports.
        The interest should be exported into a separate table, materialized reports should not be
        exported.
        It also tests that a report type without data is not exported.
        """
        platform = PlatformFactory.create()
        report_type = report_type_nd(1)
        rt2 = report_type_nd(1, short_name="rt2")  # this will be empty
        organization = organizations[0]
        # now define the interest
        ReportInterestMetric.objects.create(
            report_type=report_type,
            metric=MetricFactory.create(short_name="Hits"),
            interest_group=InterestGroupFactory(short_name="ig1", position=1),
        )
        # and materialized view
        rt_no_title_spec = ReportMaterializationSpec.objects.create(
            base_report_type=report_type, keep_target=False
        )
        rt_no_title = ReportType.objects.create(
            materialization_spec=rt_no_title_spec, short_name="no_title", name="no_title"
        )
        # and materialized interest to cover all possible cases
        int_no_title_spec = ReportMaterializationSpec.objects.create(
            base_report_type=interest_rt, keep_target=False
        )
        int_no_title = ReportType.objects.create(
            materialization_spec=int_no_title_spec, short_name="int_no_title", name="int_no_title"
        )
        assert rt_no_title.approx_record_count == 0
        # import the data
        data1 = [
            ["Title1", "2018-01-01", "1v1", 1],
            ["Title2", "2018-01-01", "1v2", 2],
            ["Title3", "2018-01-01", "1v2", 4],
        ]
        crs1 = counter_records(data1, metric="Hits", platform="Platform1")
        ibs, _stats = import_counter_records(report_type, organization, platform, crs1)
        assert len(ibs) == 1, "only one import batch created"
        assert AccessLog.objects.count() == 3 + 3 + 2 + 1, (
            "3 normal, 3 interest, 2 materialized, 1 materialized interest"
        )
        # export the data
        exp = AccessLogExportFactory.create(organization=organization)
        assert {rt.short_name for rt in exp.report_types()} == {
            report_type.short_name,
            interest_rt.short_name,
        }, "only report_type and interest have data and are exportable"
        export_batch = exp.create_batch(start_tasks=False)
        for rt in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
            )
            task.export_to_ch()
            task.refresh_from_db()
            assert task.finished is not None
            assert task.stats["deleted_ibs_count"] == 0
            assert task.stats["new_ibs_count"] == 1
            assert task.stats["total_ib_count"] == 1
        assert self.table_exists(exp.ch_database, report_type.short_name)
        assert self.table_count(exp.ch_database, report_type.short_name) == 3
        assert self.table_exists(exp.ch_database, interest_rt.short_name)
        assert self.table_count(exp.ch_database, interest_rt.short_name) == 3
        assert not self.table_exists(exp.ch_database, rt2.short_name)
        assert not self.table_exists(exp.ch_database, rt_no_title.short_name)
        assert not self.table_exists(exp.ch_database, int_no_title.short_name)

        # add more data a check again
        # the export logic is trying to compare old and new import batches, so potential
        # logic errors are possible if some data is already present in the export database.
        data2 = [
            ["Title4", "2018-02-01", "1v1", 1],
            ["Title5", "2018-02-01", "1v2", 2],
            ["Title6", "2018-02-01", "1v2", 4],
        ]
        crs2 = counter_records(data2, metric="Hits", platform="Platform1")
        ibs, _stats = import_counter_records(report_type, organization, platform, crs2)
        assert len(ibs) == 1, "only one import batch created"
        export_batch = exp.create_batch(start_tasks=False)
        for rt in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-2"
            )
            task.export_to_ch()
            task.refresh_from_db()
            assert task.finished is not None
            assert task.stats["deleted_ibs_count"] == 0
            assert task.stats["new_ibs_count"] == 1
            assert task.stats["total_ib_count"] == 2
        assert self.table_count(exp.ch_database, report_type.short_name) == 6
        assert self.table_count(exp.ch_database, interest_rt.short_name) == 6
        assert not self.table_exists(exp.ch_database, rt2.short_name)
        assert not self.table_exists(exp.ch_database, rt_no_title.short_name)
        assert not self.table_exists(exp.ch_database, int_no_title.short_name)

    @pytest.fixture
    def tr51_mdu_with_data(self, settings, tmp_path):
        """
        Creates all COUNTER reports and imports data for TR51
        """

        # make sure all reports have the correct dimensions
        call_command("check_report_type_dimensions", "--fix-it")
        platform = PlatformFactory.create()
        organization = Organization.objects.create(name="Test Org", short_name="test")
        rt = ReportType.objects.get(short_name="TR51")

        settings.MEDIA_ROOT = tmp_path
        filename = "TR_sample_r51.json"

        with (Path(__file__).parent.parent.parent.parent / "test-data/counter51" / filename).open(
            "rb"
        ) as f:
            data_file = ContentFile(f.read())
            data_file.name = filename
        checksum, size = SourceFileMixin.checksum_fileobj(data_file)

        mdu = ManualDataUploadFactory.create(
            platform=platform,
            organization=organization,
            report_type=rt,
            method=MduMethod.COUNTER,
            checksum=checksum,
            file_size=size,
            data_file=data_file,
            state=MduState.PREFLIGHT,
            preflight={"log_count": 1},
        )

        import_custom_data(mdu, None)
        mdu.refresh_from_db()

        assert mdu.is_processed
        assert mdu.import_batches.count() == 12, "12 months of data"
        assert all(ib.report_type == rt for ib in mdu.import_batches.all())

        return mdu

    def test_export_of_tr_report(self, tr51_mdu_with_data):
        """
        Real world export of TR report - check the structure of the exported table,
        etc.
        """
        mdu = tr51_mdu_with_data
        rt = mdu.report_type
        organization = mdu.organization

        # let's export the data
        exp = AccessLogExportFactory.create(organization=organization)
        assert rt in exp.report_types()
        export_batch = exp.create_batch(start_tasks=False)
        task = AccessLogExportTask.objects.create(
            batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.stats["deleted_ibs_count"] == 0
        assert task.stats["new_ibs_count"] == 12
        assert task.stats["total_ib_count"] == 12

        # check that the TR51 table exists
        assert self.table_exists(exp.ch_database, rt.short_name)

        # check that the columns are as expected
        table = ch_export_client.execute(
            "SELECT name,comment FROM system.columns WHERE database = %(db)s AND table = %(table)s",
            {"db": exp.ch_database, "table": rt.short_name},
        )
        assert [row[0] for row in table] == [
            "organization_id",
            "organization__name",
            "platform_id",
            "platform__name",
            "platform__counter_registry_id",
            "date",
            "metric_id",
            "metric__short_name",
            "title_id",
            "title__name",
            "title__pub_type",
            "title__isbn",
            "title__issn",
            "title__eissn",
            "title__issn_l",
            "title__doi",
            "title__proprietary_ids",
            "access_type",
            "access_method",
            "data_type",
            "yop",
            "yop__number",
            "publisher",
            "platform_in_counter_data",
            "import_batch_id",
            "last_update",
            "value",  # metric is last
        ]
        # check comments
        exporter = task.create_exporter()
        for row in table:
            if row[0] != "value":
                assert row[1] == exporter.cube._dimensions[row[0]].help_text
            else:
                assert row[1] == exporter.cube._metrics[row[0]].help_text

    def test_tr_structure_with_preexisting_data(self, tr51_mdu_with_data):
        """
        Test that the structure of the exported table is updated when it changes.
        """
        mdu = tr51_mdu_with_data
        rt = mdu.report_type
        organization = mdu.organization

        exp = AccessLogExportFactory.create(organization=organization)
        ch_backend = exp.ch_backend()

        # create the export table with only part of the columns
        COLS = {
            **AnalyticalExportBackend.BASIC_COLS,
            **AnalyticalExportBackend.TITLE_COLS,
            **AnalyticalExportBackend.APPEND_COLS,
        }

        cube = get_dynamic_cube(
            rt.short_name, COLS | {"dim2": "access_method", "dim7": "wtf"}, dim_help_texts={}
        )
        ch_backend.initialize_storage(cube)
        # check the columns
        table = ch_export_client.execute(
            "SELECT name FROM system.columns WHERE database = %(db)s AND table = %(table)s",
            {"db": exp.ch_database, "table": rt.short_name},
        )
        assert [row[0] for row in table] == [
            "organization_id",
            "organization__name",
            "platform_id",
            "platform__name",
            "platform__counter_registry_id",
            "date",
            "metric_id",
            "metric__short_name",
            "title_id",
            "title__name",
            "title__pub_type",
            "title__isbn",
            "title__issn",
            "title__eissn",
            "title__issn_l",
            "title__doi",
            "title__proprietary_ids",
            "access_method",
            "wtf",  # made up column - should be removed after sync
            "import_batch_id",
            "last_update",
            "value",  # metric is last
        ]

        # now perform the export and make sure there are all the missing columns
        export_batch = exp.create_batch(start_tasks=False)
        task = AccessLogExportTask.objects.create(
            batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None
        assert task.stats["deleted_ibs_count"] == 0
        assert task.stats["new_ibs_count"] == 12
        assert task.stats["total_ib_count"] == 12

        # check that the columns are as expected
        table = ch_export_client.execute(
            "SELECT name,comment FROM system.columns WHERE database = %(db)s AND table = %(table)s",
            {"db": exp.ch_database, "table": rt.short_name},
        )
        assert [row[0] for row in table] == [
            "organization_id",
            "organization__name",
            "platform_id",
            "platform__name",
            "platform__counter_registry_id",
            "date",
            "metric_id",
            "metric__short_name",
            "title_id",
            "title__name",
            "title__pub_type",
            "title__isbn",
            "title__issn",
            "title__eissn",
            "title__issn_l",
            "title__doi",
            "title__proprietary_ids",
            "access_type",
            "access_method",
            "data_type",
            "yop",
            "yop__number",
            "publisher",
            "platform_in_counter_data",
            "import_batch_id",
            "last_update",
            "value",  # metric is last
        ]

    @pytest.mark.parametrize(
        "export_organization,tag_org_admins_exported,tag_org_users_exported,tag_cons_admins_exported",
        [("one_org", True, True, False), ("consortium", False, False, True)],
        ids=["one_organization", "whole_consortium"],
    )
    def test_export_with_tags(
        self,
        tr51_mdu_with_data,
        export_organization,
        tag_org_admins_exported,
        tag_org_users_exported,
        tag_cons_admins_exported,
    ):
        """
        Test how specific tags are exported for one-organization vs whole-consortium exports.
        """
        mdu = tr51_mdu_with_data
        organization = mdu.organization

        user = UserFactory.create()
        if export_organization == "one_org":
            UserOrganization.objects.create(user=user, organization=organization, is_admin=True)
        su = UserFactory.create(is_superuser=True)

        # create tags
        titles = list(Title.objects.all())
        assert len(titles) == 11, "11 titles in the database"
        tag_everybody = TagForTitleFactory.create(name="Tag1", can_see=AccessibleBy.EVERYBODY)
        tag_personal = TagForTitleFactory.create(
            name="Tag2", can_see=AccessibleBy.OWNER, owner=user
        )
        tag_org_users = TagForTitleFactory.create(
            name="Tag3", can_see=AccessibleBy.ORG_USERS, owner_org=organization
        )
        tag_org_admins = TagForTitleFactory.create(
            name="Tag4", can_see=AccessibleBy.ORG_ADMINS, owner_org=organization
        )
        tag_cons_admins = TagForTitleFactory.create(name="Tag5", can_see=AccessibleBy.CONS_ADMINS)
        tag_other_org = TagForTitleFactory.create(
            name="Tag6", can_see=AccessibleBy.ORG_USERS, owner_org=OrganizationFactory()
        )
        # tag some titles
        tag_everybody.tag(titles[0], su)
        tag_personal.tag(titles[1], su)
        tag_org_users.tag(titles[2], su)
        tag_org_admins.tag(titles[3], su)
        tag_cons_admins.tag(titles[4], su)
        tag_other_org.tag(titles[5], su)

        # create the export
        exp_org = organization if export_organization == "one_org" else None
        exp = AccessLogExportFactory.create(organization=exp_org)
        export_batch = exp.create_batch(start_tasks=False)
        export_batch.refresh_export_tags()

        # check the exported data
        tags_in_db = {
            row[0]: row[1]
            for row in ch_export_client.execute(
                f"SELECT tag_id, COUNT(*) FROM {exp.ch_database}.title_tags GROUP BY tag_id"
            )
        }
        assert tag_everybody.id in tags_in_db, "everybody can see - should be exported"
        assert tag_personal.id not in tags_in_db, "personal tag - should not be exported"
        assert (tag_org_admins.id in tags_in_db) is tag_org_admins_exported, (
            "organization admins tag export depends on scope"
        )
        assert (tag_org_users.id in tags_in_db) is tag_org_users_exported, (
            "organization users tag export depends on scope"
        )
        assert (tag_cons_admins.id in tags_in_db) is tag_cons_admins_exported, (
            "consortium admins tag export depends on scope"
        )
        assert tag_other_org.id not in tags_in_db, "other organization - no export"

        assert all(v == 1 for v in tags_in_db.values()), "all tags should be exported exactly once"

    def test_merged_tables(self, counter_report_types, organizations):
        exp = AccessLogExportFactory.create(organization=organizations[0])
        export_batch = exp.create_batch(start_tasks=False)
        for rt in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
            )
            task.export_to_ch()
            task.refresh_from_db()

        assert self.table_exists(exp.ch_database, "TR_merged")
        assert self.table_exists(exp.ch_database, "DR_merged")
        assert self.table_exists(exp.ch_database, "PR_merged")
        assert self.table_exists(exp.ch_database, "IR_M1_merged")

        # Retry to be sure that it will work for the second time
        export_batch = exp.create_batch(start_tasks=False)
        for rt in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-2"
            )
            task.export_to_ch()
            task.refresh_from_db()
        assert self.table_exists(exp.ch_database, "TR_merged")
        assert self.table_exists(exp.ch_database, "DR_merged")
        assert self.table_exists(exp.ch_database, "PR_merged")
        assert self.table_exists(exp.ch_database, "IR_M1_merged")

    def test_merged_tables_include_yop_number_column(self, counter_report_types, organizations):
        """TR_merged and other merged views that have yop dimension must include yop__number."""
        exp = AccessLogExportFactory.create(organization=organizations[0])
        export_batch = exp.create_batch(start_tasks=False)
        for rt in exp.report_types():
            task = AccessLogExportTask.objects.create(
                batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
            )
            task.export_to_ch()
            task.refresh_from_db()

        # TR has yop dimension, so TR_merged view must have yop__number column
        tr_merged_columns = ch_export_client.execute(
            "SELECT name FROM system.columns WHERE database = %(db)s AND table = %(table)s",
            {"db": exp.ch_database, "table": "TR_merged"},
        )
        column_names = [row[0] for row in tr_merged_columns]
        assert "yop__number" in column_names, (
            "TR_merged view must include yop__number column (same as TR/TR51 export tables)"
        )
        # Sanity: yop should appear before yop__number
        assert "yop" in column_names
        assert column_names.index("yop__number") == column_names.index("yop") + 1

    def test_yop_converted_to_yop_number_in_export(self, tr51_mdu_with_data):
        """
        Data with non-empty yop must have yop__number correctly set to the numeric year
        during chexport (e.g. yop='2022' -> yop__number=2022).
        """
        from logs.logic.export_analytical.exports.generic import yop_to_number

        mdu = tr51_mdu_with_data
        rt = mdu.report_type
        organization = mdu.organization

        exp = AccessLogExportFactory.create(organization=organization)
        export_batch = exp.create_batch(start_tasks=False)
        task = AccessLogExportTask.objects.create(
            batch=export_batch, report_type=rt, task_id=f"{rt.short_name}-1"
        )
        task.export_to_ch()
        task.refresh_from_db()
        assert task.finished is not None

        rows_with_yop = ch_export_client.execute(
            f"SELECT yop, yop__number FROM {exp.ch_database}.{rt.short_name} WHERE yop != ''"
        )
        assert len(rows_with_yop) > 0, (
            "Test data must contain at least one row with non-empty yop to verify conversion"
        )
        for yop_str, yop_number in rows_with_yop:
            expected = yop_to_number(yop_str)
            assert yop_number == expected, (
                f"yop={yop_str!r} should convert to yop__number={expected}, got {yop_number}"
            )

    @pytest.mark.parametrize(
        "timezone_name", ["UTC", "Europe/Prague", "America/New_York", "Asia/Tokyo"]
    )
    def test_modified_import_batch_re_exported(self, settings, timezone_name):
        """
        Test that when an import batch is modified after export (simulated by
        updating last_clickhoused), it gets re-exported.
        """
        settings.TIME_ZONE = timezone_name

        ib = ImportBatchFullFactory.create()
        exp = AccessLogExportFactory.create(organization=ib.organization)
        table = ib.report_type.short_name

        # First export
        task1 = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="1"
        )
        before1 = timezone.now()
        task1.export_to_ch()
        after1 = timezone.now()

        ib.refresh_from_db()
        assert task1.stats["new_ibs_count"] == 1
        assert task1.stats.get("modified_ibs_count", 0) == 0
        assert before1 <= task1.finished <= after1
        self.assert_last_update_between(exp.ch_database, table, before1, after1)

        # Second export - no changes, should not re-export
        task2 = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="2"
        )
        before2 = timezone.now()
        task2.export_to_ch()
        after2 = timezone.now()
        assert task2.stats["new_ibs_count"] == 0
        assert task2.stats.get("modified_ibs_count", 0) == 0
        assert before2 <= task2.finished <= after2
        # last_update unchanged - still within task1's window
        self.assert_last_update_between(exp.ch_database, table, before1, after1)

        # Simulate modification by setting last_clickhoused after last sync
        future_time = timezone.now()
        ImportBatch.objects.filter(pk=ib.pk).update(last_clickhoused=future_time)

        # Third export - should detect modification and re-export
        task3 = AccessLogExportTask.objects.create(
            batch=exp.create_batch(start_tasks=False), report_type=ib.report_type, task_id="3"
        )
        before3 = timezone.now()
        task3.export_to_ch()
        after3 = timezone.now()

        assert task3.stats["modified_ibs_count"] == 1, "Modified batch should be detected"
        assert task3.stats["deleted_ibs_count"] == 0, "Nothing deleted"
        assert task3.stats["new_ibs_count"] == 0, "Nothing created"
        assert before3 <= task3.finished <= after3
        self.assert_last_update_between(exp.ch_database, table, before3, after3)
