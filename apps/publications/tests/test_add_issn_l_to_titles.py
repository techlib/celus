from datetime import datetime

import pytest

from publications.fake_data import TitleFactory
from publications.logic.title_management import synchronize_issn_ls, update_issn_to_issnl_model
from publications.models import IssnToIssnL


@pytest.mark.django_db
class TestUpdateIssnLMappingTable:
    table_path_1 = "data/TestAddIssnL.txt"
    table_path_2 = "data/TestAddIssnL_2.txt"

    def test_load_new_table(self):
        assert len(IssnToIssnL.objects.all()) == 0

        update_issn_to_issnl_model(self.table_path_1)

        assert len(IssnToIssnL.objects.all()) == 8

    def test_load_the_same_table(self):
        assert len(IssnToIssnL.objects.all()) == 0

        # update the table with the same data twice
        update_issn_to_issnl_model(self.table_path_1)

        # state of the database after the first call
        issnl_objects_before = list(IssnToIssnL.objects.all())

        update_issn_to_issnl_model(self.table_path_1)

        issnl_objects_after = list(IssnToIssnL.objects.all())

        assert len(issnl_objects_before) == len(issnl_objects_after)

        for initial_obj, second_obj in zip(issnl_objects_before, issnl_objects_after, strict=True):
            assert initial_obj.pk == second_obj.pk  # Primary keys remain the same
            assert initial_obj.issn == second_obj.issn
            assert initial_obj.issn_l == second_obj.issn_l

    def test_load_modified_table(self):
        assert len(IssnToIssnL.objects.all()) == 0
        # update the table with the same data twice
        update_issn_to_issnl_model(self.table_path_1)

        assert len(IssnToIssnL.objects.all()) == 8

        correct_results = [
            ("1234-5678", "5678-1234"),
            ("8765-4321", "1234-5678"),
            ("7777-8888", "1111-1111"),
            ("3333-4444", "1111-1111"),
            ("1212-1212", "2121-2121"),
            ("1515-1515", "5151-5151"),
            ("0007-0007", "7777-7777"),
            ("0008-0008", "8888-8888"),
        ]

        for issn, issn_l in correct_results:
            row = IssnToIssnL.objects.get(issn=issn)
            assert row.issn_l == issn_l

        # This table changes mapping of three issns into 0000-0000
        # It also does not include the mapping row for 1515-1515
        # It adds one new issnL mapping for 1111-1111

        update_issn_to_issnl_model(self.table_path_2)

        # It adds one new issnL mapping for 1111-1111
        assert len(IssnToIssnL.objects.all()) == 9

        new_results = [
            ("1234-5678", "0000-0000"),
            ("8765-4321", "1234-5678"),
            ("7777-8888", "1111-1111"),
            ("3333-4444", "0000-0000"),
            ("1212-1212", "2121-2121"),
            ("1515-1515", "5151-5151"),
            ("0007-0007", "7777-7777"),
            ("0008-0008", "0000-0000"),
            ("1111-1111", "1111-1111"),
        ]

        for issn, issn_l in new_results:
            row = IssnToIssnL.objects.get(issn=issn)
            assert row.issn_l == issn_l


@pytest.mark.django_db
class TestAddingIssnL:
    table_path = "data/TestAddIssnL.txt"

    @pytest.mark.parametrize(
        ["issn", "eissn", "expected_issn_l"],
        [
            pytest.param("1234-5678", "", "5678-1234", id="only_issn_found"),
            pytest.param("", "8765-4321", "1234-5678", id="only_eissn_found"),
            pytest.param("2222-2227", "", "2222-2227", id="only_issn_notfound_valid"),
            pytest.param("2222-2223", "", "", id="only_issn_notfound_invalid"),
            pytest.param("", "1111-1119", "1111-1119", id="only_eissn_notfound_valid"),
            pytest.param("", "1111-1111", "", id="only_eissn_notfound_invalid"),
            pytest.param("7777-8888", "3333-4444", "1111-1111", id="both_found_and_same"),
            pytest.param("1212-1212", "1313-1313", "2121-2121", id="both_present_issn_found"),
            pytest.param("1414-1414", "1515-1515", "5151-5151", id="both_present_eissn_found"),
            pytest.param("0007-0007", "0008-0008", "7777-7777", id="both_found_and_conflict"),
            pytest.param("5555-5551", "4444-4443", "4444-4443", id="both_notfound_both_valid"),
            pytest.param("5555-5551", "5555-5550", "5555-5551", id="both_notfound_issn_valid"),
            pytest.param("5555-5550", "5555-5551", "5555-5551", id="both_notfound_eissn_valid"),
            pytest.param("5555-5555", "4444-4444", "", id="both_notfound_both_invalid"),
        ],
    )
    def test_adding_issn_l_parametrized(self, issn, eissn, expected_issn_l):
        title = TitleFactory.create(issn=issn, eissn=eissn)
        update_issn_to_issnl_model(self.table_path)
        synchronize_issn_ls(datetime.today().strftime("%Y-%m-%d"))

        title.refresh_from_db()
        assert title.issn_l == expected_issn_l
