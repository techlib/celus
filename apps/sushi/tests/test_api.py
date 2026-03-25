from datetime import date
from io import BytesIO
from unittest import mock

import pandas as pd
import pytest
from django.urls import reverse
from freezegun import freeze_time
from logs.fake_data import ImportBatchFactory
from openpyxl import load_workbook
from reversion.models import Version
from scheduler.fake_data import FetchIntentionFactory
from scheduler.models import FetchIntention

from sushi.fake_data import CounterReportTypeFactory, CredentialsFactory, FetchAttemptFactory
from sushi.models import DeleteCredentials, SushiCredentials
from sushi.tasks import delete_credentials_task
from test_scenarios.basic import *  # noqa


@pytest.mark.django_db
class TestSushiCredentialsAPI:
    @pytest.mark.django_db(transaction=True)
    @pytest.mark.parametrize(
        [
            "user",
            "delete_credentials",
            "delete_fetchintentions",
            "delete_data",
            "delete_fetchattempts_and_related_importbatches",
            "reversion_created",
            "status_code",
        ],
        [
            ["admin2", True, True, True, True, True, 202],
            ["admin1", False, False, True, False, False, 404],
            ["user2", False, False, True, False, False, 404],
            ["admin2", True, True, False, False, True, 202],
            ["admin1", False, False, False, False, False, 404],
        ],
    )
    def test_destroy(
        self,
        credentials,
        clients,
        user,
        basic1,
        delete_fetchattempts_and_related_importbatches,
        delete_credentials,
        delete_fetchintentions,
        delete_data,
        reversion_created,
        status_code,
    ):
        cr: SushiCredentials = credentials["standalone_tr"]
        fetch_attempts = FetchAttemptFactory.create_batch(2, credentials=cr)
        fi = FetchIntentionFactory(credentials=cr, attempt=fetch_attempts[0])

        cr_queryset = SushiCredentials.objects.filter(pk=cr.pk)
        fi_queryset = FetchIntention.objects.filter(pk=fi.pk)

        assert cr_queryset.exists()
        assert fi_queryset.exists()

        with mock.patch("sushi.views.delete_credentials_task") as mock_task:
            url = reverse("sushi-credentials-detail", args=[cr.pk])
            url += f"?delete_data={delete_data}"
            res = clients[user].delete(url)
            assert res.status_code == status_code

            cr.refresh_from_db()
            # Check credentials state
            if not delete_credentials:
                assert cr.to_delete == DeleteCredentials.NO
            else:
                if delete_fetchattempts_and_related_importbatches:
                    assert cr.to_delete == DeleteCredentials.WITH_DATA
                else:
                    assert cr.to_delete == DeleteCredentials.WITHOUT_DATA
                # Check that deletion of credentials was plannened
                mock_task.delay.assert_called_with(cr.pk)

        deleted_count = Version.objects.get_deleted(SushiCredentials).count()
        # Now try to perfrom the task
        with mock.patch("sushi.tasks.delete_fetchattempts_and_related_importbatches") as mock_task:
            delete_credentials_task(cr.pk)

            if delete_credentials_task and delete_fetchattempts_and_related_importbatches:
                fa_pks = [fa.pk for fa in fetch_attempts]
                mock_task.assert_called_with(fa_pks)
            else:
                mock_task.assert_not_called()

        # Test reversion
        new_deleted_count = Version.objects.get_deleted(SushiCredentials).count()
        if reversion_created:
            assert new_deleted_count == deleted_count + 1
        else:
            assert new_deleted_count == deleted_count

        # Check everything was deleted
        if delete_credentials:
            assert not cr_queryset.exists()
        else:
            assert cr_queryset.exists()

        if delete_fetchintentions:
            assert not fi_queryset.exists()
        else:
            assert fi_queryset.exists()

    @pytest.mark.parametrize("delete_data", (True, False))
    def test_recreate_destroyed_credentials(
        self,
        basic1,
        credentials,
        clients,
        platforms,
        organizations,
        counter_report_types,
        delete_data,
    ):
        SushiCredentials.objects.all().delete()

        def create_credentials(expected_status):
            resp = clients["master_admin"].post(
                reverse("sushi-credentials-list"),
                {
                    "title": "Test title",
                    "platform_id": platforms["root"].pk,
                    "organization_id": organizations["root"].pk,
                    "url": "http://sushi.example.com",
                    "requestor_id": "rrrrr",
                    "customer_id": "ccccc",
                    "counter_version": "5",
                    "counter_reports": [counter_report_types["tr"].pk],
                },
            )
            assert resp.status_code == expected_status
            return resp

        cred_pk = create_credentials(201).data["pk"]
        assert SushiCredentials.objects.count() == 1
        assert SushiCredentials.objects.filter(to_delete=DeleteCredentials.NO).count() == 1
        create_credentials(400)
        assert SushiCredentials.objects.count() == 1
        assert SushiCredentials.objects.filter(to_delete=DeleteCredentials.NO).count() == 1

        url = reverse("sushi-credentials-detail", args=[cred_pk])
        url += f"?delete_data={delete_data}"
        res = clients["master_admin"].delete(url)
        assert res.status_code == 202
        assert SushiCredentials.objects.count() == 1
        assert SushiCredentials.objects.filter(to_delete=DeleteCredentials.NO).count() == 0
        # recreate credentials
        cred_pk = create_credentials(201).data["pk"]
        assert SushiCredentials.objects.count() == 2
        assert SushiCredentials.objects.filter(to_delete=DeleteCredentials.NO).count() == 1


def get_core_attrs_credentials():
    return {
        "title": None,
        "organization": None,
        "publisher/vendor/platform": None,
        "SUSHI url": None,
        "requestor id": None,
        "customer id": None,
    }


def get_empty_credentials_c4():
    empty_credentials_c4 = get_core_attrs_credentials()
    empty_credentials_c4.update(
        {
            key: None
            for key in [
                "http username",
                "http password",
                "extra params",
                "BR1",
                "BR2",
                "BR3",
                "DB1",
                "DB2",
                "JR1",
                "JR1a",
                "JR1GOA",
                "JR2",
                "JR5",
                "MR1",
                "PR1",
            ]
        }
    )
    return empty_credentials_c4


def get_empty_credentials_c5():
    empty_credentials_c5 = get_core_attrs_credentials()
    empty_credentials_c5.update(
        {key: None for key in ["api key", "platform filter", "DR", "IR_M1", "PR", "TR"]}
    )
    return empty_credentials_c5


def get_empty_credentials_c51():
    empty_credentials_c51 = get_core_attrs_credentials()
    empty_credentials_c51.update(
        {key: None for key in ["api key", "platform filter", "DR", "IR", "IR_M1", "PR", "TR"]}
    )
    return empty_credentials_c51


@pytest.fixture
def credentials_dict(credentials):
    standalone_br1_jr1 = get_empty_credentials_c4()
    cr = credentials["standalone_br1_jr1"]
    standalone_br1_jr1.update(
        {
            "title": cr.title,
            "organization": cr.organization.name_en,
            "publisher/vendor/platform": cr.platform.name_en,
            "SUSHI url": cr.url,
            "requestor id": cr.requestor_id,
            "customer id": cr.customer_id,
            "http username": cr.http_username,
            "http password": cr.http_password,
            "extra params": str(cr.extra_params),
            "BR1": "active",
            "JR1": "active",
        }
    )

    branch_pr = get_empty_credentials_c5()
    cr = credentials["branch_pr"]
    branch_pr.update(
        {
            "title": cr.title,
            "organization": cr.organization.name_en,
            "publisher/vendor/platform": cr.platform.name_en,
            "SUSHI url": cr.url,
            "requestor id": cr.requestor_id,
            "customer id": cr.customer_id,
            "api key": cr.api_key,
            "platform filter": str(cr.extra_params["platform"])
            if "platform" in cr.extra_params
            else None,
            "PR": "active",
        }
    )

    standalone_tr = get_empty_credentials_c5()
    cr = credentials["standalone_tr"]
    standalone_tr.update(
        {
            "title": cr.title,
            "organization": cr.organization.name_en,
            "publisher/vendor/platform": cr.platform.name_en,
            "SUSHI url": cr.url,
            "requestor id": cr.requestor_id,
            "customer id": cr.customer_id,
            "api key": cr.api_key,
            "platform filter": str(cr.extra_params["platform"])
            if "platform" in cr.extra_params
            else None,
            "TR": "active",
        }
    )

    standalone_ir51 = get_empty_credentials_c51()
    cr = credentials["standalone_ir51"]
    standalone_ir51.update(
        {
            "title": cr.title,
            "organization": cr.organization.name_en,
            "publisher/vendor/platform": cr.platform.name_en,
            "SUSHI url": cr.url,
            "requestor id": cr.requestor_id,
            "customer id": cr.customer_id,
            "api key": cr.api_key,
            "platform filter": str(cr.extra_params["platform"])
            if "platform" in cr.extra_params
            else None,
            "IR": "active",
        }
    )

    del credentials
    return locals()


@pytest.fixture
def sushi_cred_dataframe_fixture(credentials_dict):
    su_all = {
        "Credentials-COUNTER4": pd.DataFrame(credentials_dict["standalone_br1_jr1"], index=[0]),
        "Credentials-COUNTER5": pd.DataFrame(
            [credentials_dict["branch_pr"], credentials_dict["standalone_tr"]]
        ),
        "Credentials-COUNTER5.1": pd.DataFrame(credentials_dict["standalone_ir51"], index=[0]),
    }
    su_standalone = {
        "Credentials-COUNTER4": pd.DataFrame(credentials_dict["standalone_br1_jr1"], index=[0]),
        "Credentials-COUNTER5": pd.DataFrame(credentials_dict["standalone_tr"], index=[0]),
        "Credentials-COUNTER5.1": pd.DataFrame(credentials_dict["standalone_ir51"], index=[0]),
    }
    admin1_root = {
        "Credentials-COUNTER4": pd.DataFrame(get_empty_credentials_c4(), index=[]),
        "Credentials-COUNTER5": pd.DataFrame(get_empty_credentials_c5(), index=[]),
        "Credentials-COUNTER5.1": pd.DataFrame(get_empty_credentials_c51(), index=[]),
    }
    admin2_standalone = {
        "Credentials-COUNTER4": pd.DataFrame(credentials_dict["standalone_br1_jr1"], index=[0]),
        "Credentials-COUNTER5": pd.DataFrame(credentials_dict["standalone_tr"], index=[0]),
        "Credentials-COUNTER5.1": pd.DataFrame(credentials_dict["standalone_ir51"], index=[0]),
    }
    return locals()


@pytest.fixture
def sushi_cred_with_platforms_dataframe_fixture(sushi_cred_dataframe_fixture):
    def sort(df, all_organizations) -> pd.DataFrame:
        to_sort_by = ["publisher/vendor/platform", "title"]
        if all_organizations:
            to_sort_by.insert(1, "organization")
        return df.sort_values(by=to_sort_by, ignore_index=True)

    def add_platforms_to_dataframe(df, platforms):
        new_platform_df = pd.DataFrame({"publisher/vendor/platform": platforms})
        df = pd.concat([df, new_platform_df])
        return df

    def get_the_dict_of_dataframes(df_map, platforms, all_organizations=False, organizations=None):
        dict_of_dataframes = {}
        for sheetname in ["Credentials-COUNTER5", "Credentials-COUNTER5.1"]:
            used_platforms = {e[2] for e in df_map[sheetname].to_records()}
            df = add_platforms_to_dataframe(
                df_map[sheetname], [e for e in platforms if e not in used_platforms]
            )
            df = df.drop(columns=["SUSHI url", "TR", "DR", "PR", "IR", "IR_M1"], errors="ignore")
            if not all_organizations:
                df.drop(columns=["organization"], inplace=True)
            df = sort(df, all_organizations)
            dict_of_dataframes[sheetname] = df
        if all_organizations:
            dict_of_dataframes["Organizations"] = pd.DataFrame({"organization": organizations})
        return dict_of_dataframes

    su_all = get_the_dict_of_dataframes(
        sushi_cred_dataframe_fixture["su_all"],
        platforms=["root", "shared", "brain", "branch"],
        all_organizations=True,
        organizations=["empty", "master", "root", "branch", "standalone"],
    )

    su_standalone = get_the_dict_of_dataframes(
        sushi_cred_dataframe_fixture["su_standalone"],
        platforms=["shared", "brain"],
        all_organizations=False,
    )

    admin1_root = get_the_dict_of_dataframes(
        sushi_cred_dataframe_fixture["admin1_root"],
        platforms=["root", "shared", "brain"],
        all_organizations=False,
    )

    admin2_standalone = get_the_dict_of_dataframes(
        sushi_cred_dataframe_fixture["admin2_standalone"],
        platforms=["shared", "brain"],
        all_organizations=False,
    )

    return {
        "su_all": su_all,
        "su_standalone": su_standalone,
        "admin1_root": admin1_root,
        "admin2_standalone": admin2_standalone,
    }


@pytest.mark.django_db
class TestSushiCredentialsExport:
    @pytest.mark.parametrize(
        ["identity", "organization", "status_code"],
        [
            ["su", "standalone", 200],
            ["su", "branch", 200],
            ["su", None, 200],
            ["admin1", None, 404],
            ["admin1", "standalone", 404],
            ["admin1", "branch", 200],
            ["admin2", None, 404],
            ["admin2", "standalone", 200],
            ["admin2", "branch", 404],
            ["user1", None, 404],
            ["user1", "standalone", 404],
            ["user1", "branch", 404],
            ["user2", None, 404],
            ["user2", "standalone", 404],
            ["user2", "branch", 404],
        ],
    )
    def test_user_permission_for_credentials_export(
        self, clients, identity, basic1, credentials, organization, organizations, status_code
    ):
        organization_id = organizations[organization].pk if organization else -1
        url = reverse("sushi-credentials-export-credentials")
        url += f"?organization={organization_id}"
        resp = clients[identity].post(url, data=[x.pk for x in credentials.values()], format="json")
        assert resp.status_code == status_code

    @pytest.mark.parametrize(
        ["identity", "organization", "case"],
        [
            ["su", None, "su_all"],
            ["su", "standalone", "su_standalone"],
            ["admin1", "root", "admin1_root"],
            ["admin2", "standalone", "admin2_standalone"],
        ],
    )
    def test_dataframes_in_credentials_export(
        self,
        identity,
        clients,
        basic1,
        credentials,
        sushi_cred_dataframe_fixture,
        organizations,
        organization,
        case,
    ):
        organization_id = organizations[organization].pk if organization else -1
        url = reverse("sushi-credentials-export-credentials")
        url += f"?organization={organization_id}"
        resp = clients[identity].post(url, data=[x.pk for x in credentials.values()], format="json")
        resp_workbook = load_workbook(filename=BytesIO(resp.content), read_only=True)
        sheetnames = {"Credentials-COUNTER4", "Credentials-COUNTER5", "Credentials-COUNTER5.1"}
        assert sheetnames == set(resp_workbook.sheetnames)
        for sheetname in sheetnames:
            if sheetname not in sushi_cred_dataframe_fixture[case]:
                # Missing the kind of credentials in the list
                # => skip
                continue
            ws = resp_workbook[sheetname]
            data = list(ws.values)[1:]
            resp_df = pd.DataFrame(data=data, columns=[cell.value for cell in ws[1]])
            assert sushi_cred_dataframe_fixture[case][sheetname].equals(resp_df)

    @pytest.mark.parametrize(
        ["identity", "organization", "status_code"],
        [
            ["su", "standalone", 200],
            ["su", "branch", 200],
            ["su", None, 200],
            ["admin1", None, 404],
            ["admin1", "standalone", 404],
            ["admin1", "branch", 200],
            ["admin2", None, 404],
            ["admin2", "standalone", 200],
            ["admin2", "branch", 404],
            ["user1", None, 404],
            ["user1", "standalone", 404],
            ["user1", "branch", 404],
            ["user2", None, 404],
            ["user2", "standalone", 404],
            ["user2", "branch", 404],
        ],
    )
    def test_user_permission_for_credentials_import_template(
        self, clients, identity, basic1, organization, organizations, status_code
    ):
        organization_id = organizations[organization].pk if organization else -1
        url = reverse("sushi-credentials-import-template")
        url += f"?organization={organization_id}"
        resp = clients[identity].get(url)
        assert resp.status_code == status_code

    @pytest.mark.parametrize(
        ["identity", "organization", "case", "sheetnames"],
        [
            [
                "su",
                None,
                "su_all",
                ["Explanation", "Credentials-COUNTER5", "Credentials-COUNTER5.1", "Organizations"],
            ],
            [
                "su",
                "standalone",
                "su_standalone",
                ["Explanation", "Credentials-COUNTER5", "Credentials-COUNTER5.1"],
            ],
            [
                "admin1",
                "root",
                "admin1_root",
                ["Explanation", "Credentials-COUNTER5", "Credentials-COUNTER5.1"],
            ],
            [
                "admin2",
                "standalone",
                "admin2_standalone",
                ["Explanation", "Credentials-COUNTER5", "Credentials-COUNTER5.1"],
            ],
        ],
    )
    def test_dataframes_in_credentials_import_template(
        self,
        identity,
        clients,
        basic1,
        organizations,
        organization,
        case,
        sushi_cred_with_platforms_dataframe_fixture,
        sheetnames,
    ):
        organization_id = organizations[organization].pk if organization else -1
        url = reverse("sushi-credentials-import-template")
        resp = clients[identity].get(url, {"organization": organization_id})
        resp_workbook = load_workbook(filename=BytesIO(resp.content), read_only=True)
        assert set(sheetnames) == set(resp_workbook.sheetnames)
        for sheetname in sheetnames:
            if sheetname == "Explanation":
                continue
            ws = resp_workbook[sheetname]
            data = list(ws.values)[1:]
            resp_df = pd.DataFrame(data=data, columns=[cell.value for cell in ws[1]])
            cols_to_drop = [col for col in resp_df.columns if col is None]
            resp_df.drop(cols_to_drop, axis=1, inplace=True)
            resp_df.dropna(axis=0, how="all", inplace=True)
            assert sushi_cred_with_platforms_dataframe_fixture[case][sheetname].equals(resp_df)


@pytest.mark.django_db
class TestSushiFetchAttemptAPI:
    url = reverse("sushi-attempts-list")

    def test_list(self, admin_client):
        cr = CredentialsFactory()
        FetchIntentionFactory.create_batch(5, credentials=cr, attempt__credentials=cr)
        resp = admin_client.get(self.url)
        assert resp.status_code == 200
        assert resp.json()["count"] == 5

    def test_list_filter_by_credentials(self, admin_client):
        cr1 = CredentialsFactory()
        cr2 = CredentialsFactory()
        FetchIntentionFactory.create_batch(4, credentials=cr1, attempt__credentials=cr1)
        FetchIntentionFactory.create_batch(6, credentials=cr2, attempt__credentials=cr2)

        resp = admin_client.get(self.url, {"credentials": cr1.pk})
        assert resp.status_code == 200
        assert resp.json()["count"] == 4

        resp = admin_client.get(self.url, {"credentials": cr2.pk})
        assert resp.status_code == 200
        assert resp.json()["count"] == 6

    def test_list_filter_by_report(self, admin_client):
        cr = CredentialsFactory()
        crt1 = CounterReportTypeFactory(code="TR")
        crt2 = CounterReportTypeFactory(code="DR")
        FetchIntentionFactory.create_batch(
            4,
            credentials=cr,
            counter_report=crt1,
            attempt__credentials=cr,
            attempt__counter_report=crt1,
        )
        FetchIntentionFactory.create_batch(
            3,
            credentials=cr,
            counter_report=crt2,
            attempt__credentials=cr,
            attempt__counter_report=crt2,
        )

        resp = admin_client.get(self.url, {"report": crt1.pk})
        assert resp.status_code == 200
        assert resp.json()["count"] == 4

        resp = admin_client.get(self.url, {"report": crt2.pk})
        assert resp.status_code == 200
        assert resp.json()["count"] == 3

        resp = admin_client.get(self.url)
        assert resp.status_code == 200
        assert resp.json()["count"] == 7, "no report filter returns all"

    def test_list_filter_by_month(self, admin_client):
        cr = CredentialsFactory()
        FetchIntentionFactory.create_batch(
            3,
            credentials=cr,
            attempt__credentials=cr,
            attempt__start_date=date(2020, 1, 1),
            attempt__end_date=date(2020, 1, 31),
        )
        FetchIntentionFactory(
            credentials=cr,
            attempt__credentials=cr,
            attempt__start_date=date(2020, 1, 1),
            attempt__end_date=date(2020, 3, 31),
        )
        FetchIntentionFactory.create_batch(
            2,
            credentials=cr,
            attempt__credentials=cr,
            attempt__start_date=date(2020, 3, 1),
            attempt__end_date=date(2020, 3, 31),
        )

        resp = admin_client.get(self.url, {"month": "2020-01"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 4, "jan-only + jan-mar spans January"

        resp = admin_client.get(self.url, {"month": "2020-02"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 1, "only jan-mar spans February"

        resp = admin_client.get(self.url, {"month": "2020-03"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 3, "jan-mar + mar-only spans March"

    def test_list_filter_by_counter_version(self, admin_client):
        cr5 = CredentialsFactory(counter_version=5)
        cr4 = CredentialsFactory(counter_version=4)
        FetchIntentionFactory.create_batch(4, credentials=cr5, attempt__credentials=cr5)
        FetchIntentionFactory.create_batch(3, credentials=cr4, attempt__credentials=cr4)

        resp = admin_client.get(self.url, {"counter_version": "5"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 4

        resp = admin_client.get(self.url, {"counter_version": "4"})
        assert resp.status_code == 200
        assert resp.json()["count"] == 3

    def test_list_ordering(self, admin_client):
        cr = CredentialsFactory()
        FetchIntentionFactory.create_batch(5, credentials=cr, attempt__credentials=cr)

        resp = admin_client.get(self.url, {"order_by": "timestamp", "desc": "false"})
        assert resp.status_code == 200
        timestamps = [r["timestamp"] for r in resp.json()["results"]]
        assert timestamps == sorted(timestamps)

        resp = admin_client.get(self.url, {"order_by": "timestamp", "desc": "true"})
        assert resp.status_code == 200
        timestamps = [r["timestamp"] for r in resp.json()["results"]]
        assert timestamps == sorted(timestamps, reverse=True)

    def test_list_latest_filter(self, admin_client):
        """
        ?latest=true returns the latest attempt per (start_date, counter_version, platform,
        organization, counter_report) combination that has an import_batch, or the latest
        without one if no import_batch exists for that combination.
        """
        cr = CredentialsFactory()
        crt = CounterReportTypeFactory(code="TR")

        # Combination A (start_date 2020-01-01): 2 attempts without import_batch, 1 with
        with freeze_time("2020-01-10"):
            fi_a1 = FetchIntentionFactory(
                credentials=cr,
                counter_report=crt,
                attempt__credentials=cr,
                attempt__counter_report=crt,
                attempt__start_date=date(2020, 1, 1),
                attempt__end_date=date(2020, 1, 31),
            )
        with freeze_time("2020-01-20"):
            FetchIntentionFactory(
                credentials=cr,
                counter_report=crt,
                attempt__credentials=cr,
                attempt__counter_report=crt,
                attempt__start_date=date(2020, 1, 1),
                attempt__end_date=date(2020, 1, 31),
            )
        with freeze_time("2020-01-30"):
            fi_a3 = FetchIntentionFactory(
                credentials=cr,
                counter_report=crt,
                attempt__credentials=cr,
                attempt__counter_report=crt,
                attempt__start_date=date(2020, 1, 1),
                attempt__end_date=date(2020, 1, 31),
            )
        fi_a3.attempt.import_batch = ImportBatchFactory()
        fi_a3.attempt.save()

        # Combination B (start_date 2020-03-01): 2 attempts without import_batch
        with freeze_time("2020-03-10"):
            FetchIntentionFactory(
                credentials=cr,
                counter_report=crt,
                attempt__credentials=cr,
                attempt__counter_report=crt,
                attempt__start_date=date(2020, 3, 1),
                attempt__end_date=date(2020, 3, 31),
            )
        with freeze_time("2020-03-20"):
            fi_b2 = FetchIntentionFactory(
                credentials=cr,
                counter_report=crt,
                attempt__credentials=cr,
                attempt__counter_report=crt,
                attempt__start_date=date(2020, 3, 1),
                attempt__end_date=date(2020, 3, 31),
            )

        resp = admin_client.get(self.url)
        assert resp.status_code == 200
        assert resp.json()["count"] == 5, "no filter returns all 5 attempts"

        resp = admin_client.get(self.url, {"latest": "true"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] == 2, "latest returns one per combination"
        returned_pks = {r["pk"] for r in data["results"]}
        # Combination A: fi_a3 has the only import_batch → selected regardless of timestamp
        assert fi_a3.attempt.pk in returned_pks, (
            "attempt with import_batch selected for combination A"
        )
        # Combination B: no import_batch → latest (fi_b2) selected
        assert fi_b2.attempt.pk in returned_pks, "latest attempt selected for combination B"
        # The non-latest without import_batch for A and B are excluded
        assert fi_a1.attempt.pk not in returned_pks, "non-import_batch attempt for A excluded"

    def test_modified_field(self, admin_client):
        """
        The `modified` field is True when credentials were changed after the attempt was created,
        i.e. the stored credentials_version_hash differs from the current credentials.version_hash.
        """
        cr = CredentialsFactory()
        FetchIntentionFactory(credentials=cr, attempt__credentials=cr)

        resp = admin_client.get(self.url)
        assert resp.status_code == 200
        results = resp.json()["results"]
        assert len(results) == 1
        assert results[0]["modified"] is False, "credentials unchanged since attempt creation"

        cr.requestor_id = "updated_requestor_id_that_forces_hash_change"
        cr.save()

        resp = admin_client.get(self.url)
        results = resp.json()["results"]
        assert results[0]["modified"] is True, "credentials changed after attempt was created"

    @pytest.mark.parametrize(
        ["user", "status_code", "expected_count"],
        [
            # unauthenticated users are rejected
            ["unauthenticated", 401, None],
            # superuser and master-org members see all organizations
            ["su", 200, 4],
            ["master_admin", 200, 4],
            # admin1 manages root+branch; only branch_pr credential belongs to branch
            ["admin1", 200, 1],
            # admin2 manages standalone; 3 credentials belong to standalone
            ["admin2", 200, 3],
            # attempts can be listed only by admins
            ["user1", 200, 0],
            ["user2", 200, 0],
            ["master_user", 200, 0],
        ],
    )
    def test_list_authorization(
        self, clients, basic1, credentials, user, status_code, expected_count
    ):
        """
        Each user sees only attempts whose credentials belong to organization,
        where he acts as admin.
        Unauthenticated requests are rejected with 403.
        """
        for cr in credentials.values():
            FetchAttemptFactory(credentials=cr)

        resp = clients[user].get(self.url)
        assert resp.status_code == status_code
        if expected_count is not None:
            assert resp.json()["count"] == expected_count
