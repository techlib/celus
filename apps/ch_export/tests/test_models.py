from unittest.mock import patch

import pytest
from core.fake_data import IntegrationFactory
from django.db import IntegrityError
from organizations.fake_data import OrganizationFactory

from ch_export.cubes import ch_export_client, create_ch_merged_table
from ch_export.models import AccessLogExport, MergableRTS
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
class TestAccessLogExport:
    @pytest.fixture(params=[True, False])
    def organization(self, request):
        return OrganizationFactory() if request.param else None

    def test_create_populates_ch_database_and_ch_password(self, organization, ch_export_clickhouse):
        """
        When an AccessLogExport is created, it should populate the ch_database and ch_password
        fields.
        It should also create the corresponding Clickhouse database and user.
        """
        exp = AccessLogExport.objects.create(organization=organization)
        assert exp.ch_database != ""
        assert exp.ch_password != ""
        out = ch_export_client.execute(
            "EXISTS DATABASE {db:Identifier}",
            {"db": exp.ch_database},
            settings={"server_side_params": True},
        )
        assert out[0][0]
        out = ch_export_client.execute("SHOW USERS")
        assert exp.ch_database in [user[0] for user in out]

    def test_save_keeps_ch_database_and_ch_password(self, organization):
        exp = AccessLogExport.objects.create(organization=organization)
        original_ch_database = exp.ch_database
        original_ch_password = exp.ch_password
        exp.save()
        assert exp.ch_database == original_ch_database
        assert exp.ch_password == original_ch_password

    def test_export_ensures_creation_of_clickhouse_database_and_user(
        self, organization, ch_export_clickhouse
    ):
        """
        Test that if the database or user disappear after the export is created,
        it will be recreated before new data export is started.
        """
        exp = AccessLogExport.objects.create(organization=organization)
        ch_export_client.execute(f"DROP DATABASE {exp.ch_database}")
        ch_export_client.execute(f"DROP USER {exp.ch_database}")
        assert not ch_export_client.execute(f"EXISTS DATABASE {exp.ch_database}")[0][0]
        exp.create_batch(start_tasks=False)
        assert ch_export_client.execute(f"EXISTS DATABASE {exp.ch_database}")[0][0]
        assert exp.ch_database in [user[0] for user in ch_export_client.execute("SHOW USERS")]

    @pytest.mark.parametrize(
        ["has_org", "integration_short_name", "expected_suffix"],
        [(True, None, ""), (True, "cm", "_cm"), (False, None, ""), (False, "cm", "_cm")],
    )
    def test_db_name_includes_integration_suffix(
        self, has_org, integration_short_name, expected_suffix
    ):
        org = OrganizationFactory() if has_org else None
        integration = (
            IntegrationFactory(short_name=integration_short_name)
            if integration_short_name
            else None
        )
        exp = AccessLogExport(organization=org, integration=integration)
        with patch("ch_export.cubes.ch_export_database_prefix", return_value="celus"):
            name = exp.db_name()
        if has_org:
            assert name == f"celus_{org.pk}{expected_suffix}"
        else:
            assert name == f"celus_all{expected_suffix}"

    def test_cannot_create_multiple_exports_without_organization(self):
        AccessLogExport.objects.create()
        with pytest.raises(IntegrityError):
            AccessLogExport.objects.create()

    def test_report_types_includes_c5x_report_types_without_import_batches(
        self,
        organization,
        counter_report_types,
        dr,
        dr51,
        ir,
        ir_m1,
        ir51,
        ir51_m1,
        pr,
        pr51,
        tr,
        tr51,
    ):
        """
        Report types linked to C5.x CounterReportTypes should be included in report_types()
        even without any import batches.
        """

        exp = AccessLogExport.objects.create(organization=organization)
        report_types = exp.report_types()

        for rt in [dr, dr51, ir, ir_m1, ir51, ir51_m1, pr, pr51, tr, tr51]:
            assert rt in report_types, f"{rt} is present"


@pytest.mark.django_db
class TestMergableRTS:
    @pytest.mark.parametrize(
        "primary,secondary,fields",
        (
            (
                "tr51",
                "tr",
                {
                    "metric_id",
                    "metric__short_name",
                    "organization_id",
                    "organization__name",
                    "platform_id",
                    "platform__name",
                    "platform__counter_registry_id",
                    "title_id",
                    "title__name",
                    "title__pub_type",
                    "title__isbn",
                    "title__issn",
                    "title__issn_l",
                    "title__eissn",
                    "title__doi",
                    "title__proprietary_ids",
                    "access_type",
                    "access_method",
                    "data_type",
                    "yop",
                    "yop__number",
                    "publisher",
                    "platform_in_counter_data",
                    "value",
                    "date",
                    "import_batch_id",
                },
            ),
            (
                "dr51",
                "dr",
                {
                    "metric_id",
                    "metric__short_name",
                    "organization_id",
                    "organization__name",
                    "platform_id",
                    "platform__name",
                    "platform__counter_registry_id",
                    "title_id",
                    "title__name",
                    "title__pub_type",
                    "title__isbn",
                    "title__issn",
                    "title__issn_l",
                    "title__eissn",
                    "title__doi",
                    "title__proprietary_ids",
                    "access_method",
                    "data_type",
                    "publisher",
                    "platform_in_counter_data",
                    "value",
                    "date",
                    "import_batch_id",
                },
            ),
            (
                "pr51",
                "pr",
                {
                    "metric_id",
                    "metric__short_name",
                    "organization_id",
                    "organization__name",
                    "platform_id",
                    "platform__name",
                    "platform__counter_registry_id",
                    "access_method",
                    "data_type",
                    "platform_in_counter_data",
                    "value",
                    "date",
                    "import_batch_id",
                },
            ),
            (
                "ir51_m1",
                "ir_m1",
                {
                    "metric_id",
                    "metric__short_name",
                    "organization_id",
                    "organization__name",
                    "platform_id",
                    "platform__name",
                    "platform__counter_registry_id",
                    "item_id",
                    "item__name",
                    "item__publication_date",
                    "item__isbn",
                    "item__issn",
                    "item__eissn",
                    "item__doi",
                    "item__proprietary_ids",
                    "publisher",
                    "platform_in_counter_data",
                    "value",
                    "date",
                    "import_batch_id",
                },
            ),
        ),
    )
    def test_view_fields(self, counter_report_types, primary, secondary, fields):
        assert (
            set(
                MergableRTS.view_fields(
                    counter_report_types[primary].report_type,
                    counter_report_types[secondary].report_type,
                )
            )
            == fields
        )


@pytest.mark.clickhouse
@pytest.mark.django_db
class TestCreateChMergedTable:
    def test_emails_admins_when_tables_missing(self, ch_export_clickhouse):
        """When required tables don't exist, async_mail_admins should be called."""
        exp = AccessLogExport.objects.create()
        with patch("ch_export.cubes.async_mail_admins") as mock_mail:
            create_ch_merged_table(
                exp.ch_database,
                "TR",
                "nonexistent_primary",
                "nonexistent_secondary",
                ["date", "value"],
            )
            mock_mail.delay.assert_called_once()
            subject, body = mock_mail.delay.call_args.args
            assert "merged tables" in subject.lower()
            assert "nonexistent_primary" in body
            assert "nonexistent_secondary" in body
