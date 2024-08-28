from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
from django.urls import reverse
from events.models import EventImportance
from logs.fake_data import create_interest_for_title
from logs.models import DimensionText
from nibbler.logic.dict_reader import get_dict_reader_from_csv
from organizations.fake_data import OrganizationFactory

from publications.fake_data import PlatformFactory, TitleFactory, TitleOverlapBatchFactory
from publications.logic.title_list_overlap import CsvTitleListOverlapReader
from publications.models import TitleOverlapBatch, TitleOverlapBatchState
from publications.tasks import process_title_overlap_batch_task
from publications.tests.conftest import interest_rt  # noqa - fixtures
from publications.tests.test_api import (  # noqa - fixtures
    MockTask,
    real_world_data_with_interest,
    real_world_data_with_interest_and_configs,
)
from test_scenarios.basic import (  # noqa - fixtures
    basic1,
    clients,
    data_sources,
    identities,
    organizations,
    platforms,
    users,
)


@pytest.mark.django_db
class TestTitleListOverlap:
    @pytest.mark.parametrize(
        ["batch_size", "num_queries"], [(1, 7), (2, 4), (6, 2), (7, 1), (10, 1), (1000, 1)]
    )
    @pytest.mark.parametrize(
        ["t2_full_text_interest", "expected_counts"],
        [
            (True, [1, 1, 0, 0, 1, 0, 1]),
            (False, [1, 0, 0, 0, 0, 0, 0]),  # t2 will not be matched with only no license
        ],
    )
    def test_title_matching(
        self,
        interest_rt,
        t2_full_text_interest,
        expected_counts,
        batch_size,
        num_queries,
        django_assert_max_num_queries,
    ):
        p_foo = PlatformFactory.create(name="Foo")
        p_bar = PlatformFactory.create(name="Bar")
        # t1 is on platform Foo only
        t1 = TitleFactory.create(isbn="9780787960186")
        create_interest_for_title(
            t1, platforms=[p_foo], dates=["2020-01-01"], create_full_text=True
        )
        # t2 is on both platforms
        t2 = TitleFactory.create(issn="1234-5678")
        create_interest_for_title(
            t2, platforms=[p_foo], dates=["2019-01-01"], create_full_text=t2_full_text_interest
        )
        create_interest_for_title(
            t2, platforms=[p_bar], dates=["2019-03-01"], create_full_text=t2_full_text_interest
        )
        # t3 is on both platforms
        t3 = TitleFactory.create(issn_l="1225-1225")
        create_interest_for_title(
            t3, platforms=[p_foo], dates=["2019-01-01"], create_full_text=t2_full_text_interest
        )
        create_interest_for_title(
            t3, platforms=[p_bar], dates=["2019-03-01"], create_full_text=t2_full_text_interest
        )

        reader = CsvTitleListOverlapReader()
        dump = BytesIO()
        with open("test-data/tagging_batch/plain-title-list.csv", "r") as infile:
            with django_assert_max_num_queries(num_queries * 2 + 2):  # 2 queries per batch
                data = list(reader.process_source(infile, batch_size=batch_size, dump_file=dump))
        assert len(data) == 7
        assert [len(rec.title_ids) for rec in data] == expected_counts
        # check the dump file
        dump.seek(0)
        dump_reader = get_dict_reader_from_csv(dump)
        reader_recs = list(dump_reader)
        assert dump_reader.fieldnames == [
            "Name",
            "ISBN",
            "issn",
            "eISSN",
            "note",
            "_Found on platforms_",
            "_First usage data_",
            "_Last usage data_",
            "_Matched titles_",
        ]
        for i, rec in enumerate(reader_recs):
            if expected_counts[i] == 0:
                assert rec["_Matched titles_"] == "0"
                assert rec["_Found on platforms_"] == ""
                assert rec["_First usage data_"] == ""
                assert rec["_Last usage data_"] == ""
            else:
                assert rec["_Matched titles_"] == str(expected_counts[i])
                if int(rec[None][0]) == t1.pk:
                    assert rec["_Found on platforms_"] == "Foo"
                    assert rec["_First usage data_"] == "2020-01-01"
                    assert rec["_Last usage data_"] == "2020-01-01"
                else:
                    assert rec["_Found on platforms_"] == "Bar, Foo"
                    assert rec["_First usage data_"] == "2019-01-01"
                    assert rec["_Last usage data_"] == "2019-03-01"

    @pytest.mark.parametrize(
        [
            "t1_pfoo_org",
            "t2_pfoo_org",
            "t2_pbar_org",
            "query_org",
            "full_text_interest",
            "no_license_interest",
            "t1_pfoo_match",
            "t2_pfoo_match",
            "t2_pbar_match",
        ],
        [
            # both types of interest
            (0, 0, 0, 0, True, True, True, True, True),  # the same org for all titles
            (0, 1, 1, 0, True, True, True, False, False),  # t2 not matched because of different org
            (0, 1, 1, 1, True, True, False, True, True),  # t1 not matched because of different org
            (0, 0, 1, 0, True, True, True, True, False),  # t2 only matched on Foo
            # only full text interest - same as both types of interest
            (0, 0, 0, 0, True, False, True, True, True),  # the same org for all titles
            (0, 1, 1, 0, True, False, True, False, False),  # t2 not matched - different org
            (0, 1, 1, 1, True, False, False, True, True),  # t1 not matched because of different org
            (0, 0, 1, 0, True, False, True, True, False),  # t2 only matched on Foo
            # only no license interest - nothing matches because of the lack of interest
            (0, 0, 0, 0, False, True, False, False, False),
            (0, 1, 1, 0, False, True, False, False, False),
            (0, 1, 1, 1, False, True, False, False, False),
            (0, 0, 1, 0, False, True, False, False, False),
        ],
    )
    def test_title_matching_organizations(
        self,
        t1_pfoo_org,
        t2_pfoo_org,
        t2_pbar_org,
        query_org,
        full_text_interest,
        no_license_interest,
        t1_pfoo_match,
        t2_pfoo_match,
        t2_pbar_match,
        interest_rt,
    ):
        orgs = OrganizationFactory.create_batch(2)
        p_foo = PlatformFactory.create(name="Foo")
        p_bar = PlatformFactory.create(name="Bar")
        # t1 is on platform Foo only
        t1 = TitleFactory.create(isbn="9780787960186")
        create_interest_for_title(
            t1,
            org=orgs[t1_pfoo_org],
            platforms=[p_foo],
            dates=["2020-01-01"],  # need different dates for each title to create new IBs
            create_full_text=full_text_interest,
            create_no_license=no_license_interest,
        )
        # t2 is on both platforms
        t2 = TitleFactory.create(issn="1234-5678")
        create_interest_for_title(
            t2,
            org=orgs[t2_pfoo_org],
            platforms=[p_foo],
            dates=["2019-01-01"],
            create_full_text=full_text_interest,
            create_no_license=no_license_interest,
        )
        create_interest_for_title(
            t2,
            org=orgs[t2_pbar_org],
            platforms=[p_bar],
            dates=["2019-03-01"],
            create_full_text=full_text_interest,
            create_no_license=no_license_interest,
        )

        reader = CsvTitleListOverlapReader(organization=orgs[query_org])
        dump = BytesIO()
        input_data = StringIO("Name,ISBN,issn\nFoo,9780787960186,\nBar,,1234-5678\n")
        data = list(reader.process_source(input_data, dump_file=dump))
        assert len(data) == 2
        # check the dump file
        dump.seek(0)
        dump_reader = get_dict_reader_from_csv(dump)
        t1_rec, t2_rec = list(dump_reader)
        if t1_pfoo_match:
            assert "Foo" in t1_rec["_Found on platforms_"]
        else:
            assert "Foo" not in t1_rec["_Found on platforms_"]
        if t2_pfoo_match:
            assert "Foo" in t2_rec["_Found on platforms_"]
        else:
            assert "Foo" not in t2_rec["_Found on platforms_"]
        if t2_pbar_match:
            assert "Bar" in t2_rec["_Found on platforms_"]
        else:
            assert "Bar" not in t2_rec["_Found on platforms_"]

    def test_title_matching_with_interest_config(self, real_world_data_with_interest_and_configs):
        org = real_world_data_with_interest_and_configs["organization"]

        reader = CsvTitleListOverlapReader(organization=org)
        dump = BytesIO()
        input_data = StringIO("Name,ISBN,issn\nFoo,9780787960186,\nBar,,1234-5678\n")
        data = list(reader.process_source(input_data, dump_file=dump))
        assert len(data) == 2
        # check the dump file
        dump.seek(0)
        dump_reader = get_dict_reader_from_csv(dump)
        t1_rec = list(dump_reader)[0]
        assert t1_rec["_Matched titles_"] == "1"

    def test_title_matching_with_interest_config_without_oa(
        self, real_world_data_with_interest_and_configs
    ):
        """
        Similar to the test above, but tests that when I delete "Controlled" interest and and use
        config without "Free" interest, the titles without OA will not be matched.

        Note: the used org interest config already filters out "Free" interest - we just use it
        """
        org = real_world_data_with_interest_and_configs["organization"]
        interest_rt = real_world_data_with_interest_and_configs["interest_rt"]
        at_dim_attr = interest_rt.dim_name_to_dim_attr("Access_Type")
        dt = DimensionText.objects.get(dimension__short_name="Access_Type", text="Controlled")
        interest_rt.accesslog_set.filter(**{at_dim_attr: dt.pk}).delete(i_know_what_i_am_doing=True)

        reader = CsvTitleListOverlapReader(organization=org)
        dump = BytesIO()
        input_data = StringIO("Name,ISBN,issn\nFoo,9780787960186,\nBar,,1234-5678\n")
        data = list(reader.process_source(input_data, dump_file=dump))
        assert len(data) == 2
        # check the dump file
        dump.seek(0)
        dump_reader = get_dict_reader_from_csv(dump)
        t1_rec = list(dump_reader)[0]
        assert t1_rec["_Matched titles_"] == "0"


plain_test_file = Path(__file__).parent / "../../../test-data/tagging_batch/plain-title-list.csv"


@pytest.mark.django_db
class TestTitleOverlapBatchModel:
    def test_title_overlap_batch_no_titles(self, inmemory_media, admin_user, interest_rt):
        batch = TitleOverlapBatchFactory.create(
            source_file=plain_test_file, last_updated_by=admin_user
        )
        base_event_count = admin_user.assigned_events.count()
        assert batch.state == TitleOverlapBatchState.INITIAL
        batch.process()
        assert batch.state == TitleOverlapBatchState.DONE
        assert "stats" in batch.processing_info
        assert batch.processing_info["stats"]["row_count"] == 7
        assert batch.processing_info["stats"]["no_match"] == 7
        assert batch.processing_info["stats"]["unique_matched_titles"] == 0
        assert batch.processing_info["recognized_columns"] == ["eISSN", "ISBN", "issn"]
        assert batch.annotated_file.name.endswith("-annotated.csv")
        reader = get_dict_reader_from_csv(batch.annotated_file.file.file)
        assert "_Matched titles_" in reader.fieldnames
        assert "_Found on platforms_" in reader.fieldnames
        # check that an event informing about the processing was created
        assert admin_user.assigned_events.count() == base_event_count + 1
        event = admin_user.assigned_events.order_by("-created").first()
        assert (
            event.description == "Number of rows processed: 7\nNumber of unique titles matched: 0"
        )
        assert event.importance == EventImportance.NORMAL

    @pytest.mark.parametrize(
        ["used_org", "matched_rows", "matched_titles"], [(0, 3, 2), (1, 0, 0), (-1, 3, 2)]
    )
    def test_title_overlap_batch_with_titles(
        self, inmemory_media, used_org, matched_rows, matched_titles, interest_rt
    ):
        # two organizations
        orgs = OrganizationFactory.create_batch(2)
        # two titles - both connected to the first organization
        t1 = TitleFactory.create(isbn="9780787960186")
        create_interest_for_title(t1, org=orgs[0])
        t2 = TitleFactory.create(issn="1234-5678")
        create_interest_for_title(t2, org=orgs[0])
        # create the batch
        org = orgs[used_org] if used_org >= 0 else None
        batch = TitleOverlapBatchFactory.create(source_file=plain_test_file, organization=org)
        assert batch.state == TitleOverlapBatchState.INITIAL
        batch.process()
        assert batch.state == TitleOverlapBatchState.DONE
        assert batch.processing_info["stats"]["row_count"] == 7
        assert batch.processing_info["stats"]["no_match"] == 7 - matched_rows
        assert batch.processing_info["stats"]["unique_matched_titles"] == matched_titles

    def test_title_overlap_batch_with_error(self, inmemory_media, admin_user):
        batch = TitleOverlapBatchFactory.create(
            source_file=plain_test_file, last_updated_by=admin_user
        )
        base_event_count = admin_user.assigned_events.count()
        with patch("publications.models.TitleOverlapBatch.process_source_file") as mock:
            mock.side_effect = Exception("Some error")
            batch.process()
            assert batch.state == TitleOverlapBatchState.FAILED
            # check that an event informing about the processing was created
            assert admin_user.assigned_events.count() == base_event_count + 1
            event = admin_user.assigned_events.order_by("-created").first()
            assert event.importance == EventImportance.HIGH
            assert (
                event.description == "An error occurred while processing the title list: Some error"
            )


@pytest.mark.django_db
class TestTitleOverlapBatchAPI:
    @pytest.mark.parametrize(("user_type", "expected_count"), [("admin1", 1), ("user1", 0)])
    def test_title_overlap_batch_list(self, clients, users, user_type, expected_count):
        """
        Check that each user can only see his own batches.
        """
        TitleOverlapBatchFactory.create(last_updated_by=users["admin1"])
        response = clients[user_type].get(reverse("title-overlap-batch-list"))
        assert response.status_code == 200
        assert len(response.data) == expected_count

    @pytest.mark.parametrize(
        ("user_type", "can_create_with_standalone_org", "can_create_no_org"),
        [
            ("unauthenticated", None, None),
            ("invalid", None, None),
            ("user1", False, False),
            ("user2", True, False),  # belongs to standalone org
            ("master_admin", True, True),  # is consortium admin
            ("master_user", True, True),  # is consortium read-only user
            ("admin1", False, False),
            ("admin2", True, False),  # is admin of standalone org
            ("su", True, True),  # is superuser
        ],
    )
    @pytest.mark.parametrize("assign_org", [True, False])
    def test_create_batch_permissions(
        self,
        clients,
        organizations,
        basic1,
        inmemory_media,
        user_type,
        can_create_with_standalone_org,
        can_create_no_org,
        assign_org,
    ):
        """
        Test that user can only assign organization to which he belongs to the batch.
        """
        # create the batch
        org = organizations["standalone"] if assign_org else None
        with open(plain_test_file, "rb") as f:
            # we need to mock the task so that it is not executed in the test environment
            response = clients[user_type].post(
                reverse("title-overlap-batch-list"),
                data={"source_file": f, "organization": org.pk if org else ""},
                format="multipart",
            )
        success = can_create_with_standalone_org if assign_org else can_create_no_org
        if success is None:
            # user is not authenticated
            assert response.status_code == 401
        elif success:
            assert response.status_code == 201
            if assign_org:
                assert TitleOverlapBatch.objects.get(pk=response.data["pk"]).organization == org
            else:
                assert TitleOverlapBatch.objects.get(pk=response.data["pk"]).organization is None
        else:
            assert response.status_code == 403

    def test_create_batch(self, admin_client, inmemory_media, interest_rt):
        """
        Check the workflow of creating a batch and the structure of the serialized data.
        """
        # create the batch
        with (
            open(plain_test_file, "rb") as f,
            patch("publications.views.process_title_overlap_batch_task") as mock,
        ):
            response = admin_client.post(
                reverse("title-overlap-batch-list"), data={"source_file": f}, format="multipart"
            )
            assert not mock.delay.called
        assert response.status_code == 201
        batch = TitleOverlapBatch.objects.get(pk=response.data["pk"])
        assert batch.state == TitleOverlapBatchState.INITIAL
        # check the serialized data
        assert isinstance(response.data["pk"], int)
        assert isinstance(response.data["state"], str)
        assert (
            isinstance(response.data["organization"], int) or response.data["organization"] is None
        )
        assert isinstance(response.data["source_file"], str)
        assert response.data["source_file"].endswith(".csv")
        assert response.data["annotated_file"] is None
        assert isinstance(response.data["processing_info"], dict)
        # perform the processing task synchronously
        batch.state = TitleOverlapBatchState.PROCESSING
        batch.save()
        process_title_overlap_batch_task(batch.pk)
        # check the batch data
        response = admin_client.get(reverse("title-overlap-batch-detail", args=[batch.pk]))
        assert response.status_code == 200
        assert response.data["state"] == TitleOverlapBatchState.DONE
        assert response.data["annotated_file"].endswith("-annotated.csv")

    def test_process_batch(self, admin_client, inmemory_media, interest_rt):
        """
        Check the endpoint for processing a batch in the context of the workflow of creating a batch
        and then processing it.
        """
        # create the batch
        with open(plain_test_file, "rb") as f:
            response = admin_client.post(
                reverse("title-overlap-batch-list"), data={"source_file": f}, format="multipart"
            )
        assert response.status_code == 201
        batch = TitleOverlapBatch.objects.get(pk=response.data["pk"])
        assert batch.state == TitleOverlapBatchState.INITIAL
        # call the process endpoint
        with patch("publications.views.process_title_overlap_batch_task") as mock:
            mock.delay.return_value = MockTask()
            response = admin_client.post(reverse("title-overlap-batch-process", args=[batch.pk]))
            assert response.status_code == 202
            assert response.data["batch"]["state"] == TitleOverlapBatchState.PROCESSING
            assert "task_id" in response.data
            assert mock.delay.called
        # simulate the processing task synchronously
        process_title_overlap_batch_task(batch.pk)
        # check the batch data
        response = admin_client.get(reverse("title-overlap-batch-detail", args=[batch.pk]))
        assert response.status_code == 200
        assert response.data["state"] == TitleOverlapBatchState.DONE
        assert response.data["annotated_file"].endswith("-annotated.csv")

    @pytest.mark.parametrize(("user_type", "can_delete"), [("admin1", True), ("user1", False)])
    def test_title_overlap_batch_delete(self, clients, users, user_type, can_delete):
        """
        Check that each user can only see his own batches.
        """
        batch = TitleOverlapBatchFactory.create(last_updated_by=users["admin1"])
        response = clients[user_type].delete(reverse("title-overlap-batch-detail", args=[batch.pk]))
        if can_delete:
            assert response.status_code == 204
        else:
            assert response.status_code == 404
