import json
from datetime import date
from unittest.mock import patch

import pytest
from ch_export.models import AccessLogExport
from django.utils import timezone
from logs.fake_data import ImportBatchFactory, ManualDataUploadFactory
from logs.models import FlexibleReport
from organizations.fake_data import OrganizationFactory
from organizations.models import Organization
from publications.fake_data import PlatformFactory
from rest_framework.fields import DateTimeField
from sushi.fake_data import CounterReportTypeFactory
from sushi.models import (
    AttemptStatus,
    BrokenCredentialsMixin,
    CounterReportsToCredentials,
    SushiCredentials,
    SushiFetchAttempt,
)

from core.fake_data import DataSourceFactory, IntegrationFactory, UserFactory
from core.logic.maximus_sync import (
    get_flexible_reports,
    get_manual_data_uploads,
    get_organizations,
    get_organizations_platforms,
    get_platforms,
    get_sushi_credentials,
    get_users,
    get_users_organizations,
)
from core.models import UL_ORG_ADMIN, User


@pytest.mark.django_db
class TestMaximusSync:
    def test_get_organizations(self, settings):
        settings.MASTER_ORGANIZATIONS = ["MASTER1"]

        assert get_organizations() == []

        o1 = Organization.objects.create(
            name="Alphabet", short_name="Abc", raw_data_import_enabled=True
        )
        check = (
            {
                "ext_id": o1.id,
                "name": "Alphabet",
                "short_name": "Abc",
                "raw_data_import_enabled": True,
                "datahub_enabled_since": None,
                "master_organization": False,
                "country": "",
            },
        )
        out = json.loads(json.dumps(get_organizations()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

        o3 = Organization.objects.create(
            name="Disabled Export Org",
            short_name="Disabled Export Org",
            raw_data_import_enabled=False,
        )
        with (
            patch("ch_export.cubes.create_ch_export_database"),
            patch("ch_export.cubes.create_ch_export_user"),
        ):
            AccessLogExport.objects.create(organization=o3, enabled=False)

        o2 = Organization.objects.create(
            name="Spring Library",
            short_name="Spring Library",
            raw_data_import_enabled=False,
            internal_id="MASTER1",
            country="CZ",
        )
        with (
            patch("ch_export.cubes.create_ch_export_database"),
            patch("ch_export.cubes.create_ch_export_user"),
        ):
            AccessLogExport.objects.create(
                organization=o2,
                enabled=True,
                integration=IntegrationFactory.create(short_name="cm"),
            )
            export = AccessLogExport.objects.create(organization=o2, enabled=True)
        check = (
            check[0],
            {
                "ext_id": o3.id,
                "name": "Disabled Export Org",
                "short_name": "Disabled Export Org",
                "raw_data_import_enabled": False,
                "datahub_enabled_since": None,
                "master_organization": False,
                "country": "",
            },
            {
                "ext_id": o2.id,
                "name": "Spring Library",
                "short_name": "Spring Library",
                "raw_data_import_enabled": False,
                "datahub_enabled_since": DateTimeField().to_representation(export.created),
                "master_organization": True,
                "country": "CZ",
            },
        )
        out = json.loads(json.dumps(get_organizations()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

    @pytest.mark.parametrize(
        "otp_enabled,skip_2fa,expected",
        ((True, True, True), (True, False, False), (False, True, None), (False, False, None)),
    )
    def test_get_users(self, otp_enabled, skip_2fa, expected, settings):
        settings.OTP_ENABLED = otp_enabled
        assert get_users() == []

        date_joined = DateTimeField().to_representation(timezone.now())
        u1 = User.objects.create(username="a", date_joined=date_joined, skip_2fa=skip_2fa)
        check = (
            {
                "ext_id": u1.id,
                "username": "a",
                "first_name": "",
                "last_name": "",
                "email": "",
                "date_joined": date_joined,
                "last_login": None,
                "is_active": True,
                "skip_2fa": expected,
            },
        )
        out = json.loads(json.dumps(get_users()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

        u2 = User.objects.create(
            username="b",
            first_name="Bob",
            last_name="Bobster",
            email="bob@bobster.com",
            date_joined=date_joined,
            is_active=False,
            skip_2fa=skip_2fa,
        )
        check = (
            {
                "ext_id": u1.id,
                "username": "a",
                "first_name": "",
                "last_name": "",
                "email": "",
                "date_joined": date_joined,
                "last_login": None,
                "is_active": True,
                "skip_2fa": expected,
            },
            {
                "ext_id": u2.id,
                "username": "b",
                "first_name": "Bob",
                "last_name": "Bobster",
                "email": "bob@bobster.com",
                "date_joined": date_joined,
                "last_login": None,
                "is_active": False,
                "skip_2fa": expected,
            },
        )
        out = json.loads(json.dumps(get_users()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

    def test_get_users_organizations(self):
        usr = UserFactory.create_batch(3)
        org = OrganizationFactory.create_batch(2)

        assert get_users_organizations() == []

        org[0].users.add(usr[1], through_defaults={"is_admin": True})
        org[1].users.add(usr[1], through_defaults={"is_admin": True})
        org[0].users.add(usr[2])
        check = (
            {"user": usr[1].id, "organization": org[0].id, "is_admin": True},
            {"user": usr[1].id, "organization": org[1].id, "is_admin": True},
            {"user": usr[2].id, "organization": org[0].id, "is_admin": False},
        )
        for d in json.loads(json.dumps(get_users_organizations())):
            assert d in check

        org[0].users.add(usr[0], through_defaults={"is_admin": True})
        org[0].users.remove(usr[1])
        org[1].users.remove(usr[1])
        check = (
            {"user": usr[0].id, "organization": org[0].id, "is_admin": True},
            {"user": usr[2].id, "organization": org[0].id, "is_admin": False},
        )
        for d in json.loads(json.dumps(get_users_organizations())):
            assert d in check

    def test_get_organizations_platforms(self):
        plt = PlatformFactory.create_batch(3)
        org = OrganizationFactory.create_batch(2)

        assert get_users_organizations() == []

        org[0].platforms.add(plt[1])
        org[1].platforms.add(plt[1])
        org[0].platforms.add(plt[2])
        check = (
            {"platform": plt[1].id, "organization": org[0].id},
            {"platform": plt[1].id, "organization": org[1].id},
            {"platform": plt[2].id, "organization": org[0].id},
        )
        for d in json.loads(json.dumps(get_organizations_platforms())):
            assert d in check

        org[0].platforms.add(plt[0])
        org[0].platforms.remove(plt[1])
        org[1].platforms.remove(plt[1])
        check = (
            {"platform": plt[0].id, "organization": org[0].id},
            {"platform": plt[2].id, "organization": org[0].id},
        )
        for d in json.loads(json.dumps(get_organizations_platforms())):
            assert d in check

    @pytest.mark.django_db
    def test_get_platforms(self):
        ds = DataSourceFactory.create(type=2)
        platforms = PlatformFactory.create_batch(2, source=ds)
        check = [
            {
                "ext_id": p.id,
                "short_name": p.short_name,
                "name": p.name,
                "source": str(ds),
                "source_type": ds.get_type_display(),
                "counter_registry_id": None,
            }
            for p in platforms
        ]
        payload = get_platforms()
        assert "ext_id" in payload[0]  # testing regression
        for d in json.loads(json.dumps(payload)):
            assert d in check

    @pytest.mark.django_db
    def test_get_sushi_credentials(self):
        o1 = OrganizationFactory.create()
        platforms = PlatformFactory.create_batch(2)
        ct = (
            CounterReportTypeFactory.create(),
            CounterReportTypeFactory.create(code="X1"),
            CounterReportTypeFactory.create(code="Y2"),
        )
        s = [
            SushiCredentials.objects.create(
                organization=o1,
                platform=platforms[i],
                url="https://example.com/",
                counter_version=5,
                customer_id="1234",
                lock_level=UL_ORG_ADMIN,
            )
            for i in range(2)
        ]
        CounterReportsToCredentials.objects.create(credentials=s[0], counter_report=ct[0])
        CounterReportsToCredentials.objects.create(
            credentials=s[0], counter_report=ct[1], broken=BrokenCredentialsMixin.BROKEN_HTTP
        )
        CounterReportsToCredentials.objects.create(credentials=s[1], counter_report=ct[1])
        CounterReportsToCredentials.objects.create(
            credentials=s[1], counter_report=ct[2], broken=BrokenCredentialsMixin.BROKEN_HTTP
        )

        SushiFetchAttempt.objects.create(
            status=AttemptStatus.SUCCESS,
            credentials=s[0],
            counter_report=ct[0],
            start_date=date.today(),
            end_date=date.today(),
            checksum="abc",
            file_size=123,
        )
        check = [
            {
                "ext_id": s[i].id,
                "organization": o1.id,
                "platform": platforms[i].id,
                "url": "https://example.com/",
                "counter_version": 5,
                "customer_id": "1234",
                "counter_reports": [
                    {"counter_report_type": ct[i].code, "broken": None},
                    {
                        "counter_report_type": ct[i + 1].code,
                        "broken": BrokenCredentialsMixin.BROKEN_HTTP,
                    },
                ],
                "api_key": "",
                "enabled": True,
                "extra_params": {},
                "http_username": "",
                "http_password": "",
                "lock_level": 300,
                "outside_consortium": False,
                "requestor_id": "",
                "broken": None,
                "verified": not bool(i),
            }
            for i in range(2)
        ]
        for d in json.loads(json.dumps(get_sushi_credentials())):
            assert d in check

    def test_get_flexible_reports(self):
        assert get_flexible_reports() == []

        now = DateTimeField().to_representation(timezone.now())
        user = UserFactory.create()

        report = {"filters": []}

        obj = FlexibleReport.objects.create(
            name="Report1", created=now, owner=user, report_config=report
        )
        check = (
            {
                "ext_id": obj.id,
                "name": "Report1",
                "created": now,
                "last_updated": DateTimeField().to_representation(obj.last_updated),
                "owner": user.id,
                "owner_organization": None,
                "report_config": report,
            },
        )
        out = json.loads(json.dumps(get_flexible_reports()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

        org = OrganizationFactory.create()

        obj = FlexibleReport.objects.create(
            name="Report2", created=now, owner_organization=org, report_config=report
        )
        check = (
            check[0],
            {
                "ext_id": obj.id,
                "name": "Report2",
                "created": now,
                "last_updated": DateTimeField().to_representation(obj.last_updated),
                "owner": None,
                "owner_organization": org.id,
                "report_config": report,
            },
        )
        out = json.loads(json.dumps(get_flexible_reports()))
        assert len(out) == len(check)
        for d in out:
            assert d in check

    def test_get_manual_data_uploads(self):
        assert get_manual_data_uploads() == []

        mdu = ManualDataUploadFactory.create(
            nibbler_parser_names=[
                "dynamic.non_counter.custom1.Tabular",
                "dynamic.non_counter.custom2.Tabular",
            ],
            error="import-error",
            error_details={"reason": "broken file"},
            extra={"sheet-0": {"publisher": "ACME"}},
        )
        ib1 = ImportBatchFactory.create(
            organization=mdu.organization,
            platform=mdu.platform,
            report_type=mdu.report_type,
            user=mdu.user,
            date=date(2024, 1, 1),
            record_count=11,
        )
        ib2 = ImportBatchFactory.create(
            organization=mdu.organization,
            platform=mdu.platform,
            report_type=mdu.report_type,
            user=mdu.user,
            date=date(2024, 2, 1),
            record_count=4,
        )
        mdu.import_batches.add(ib1, ib2)

        out = json.loads(json.dumps(get_manual_data_uploads()))
        assert out == [
            {
                "ext_id": mdu.id,
                "organization": mdu.organization_id,
                "platform": mdu.platform_id,
                "created": DateTimeField().to_representation(mdu.created),
                "state": mdu.state,
                "parser_names": [
                    "dynamic.non_counter.custom1.Tabular",
                    "dynamic.non_counter.custom2.Tabular",
                ],
                "imported_record_count": 15,
            }
        ]
