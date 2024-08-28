from io import StringIO

import pytest
from publications.fake_data import TitleFactory

from tags.logic.titles_lists import CsvTitleListReader


@pytest.mark.django_db
class TestCsvTitleListReader:
    def test_column_name_parsing(self):
        reader = CsvTitleListReader()
        with open("test-data/tagging_batch/plain-title-list.csv", "r") as infile:
            # we just need parsing of the column names, so we do just one iteration
            next(reader.parse_data(infile))
            assert reader.column_names == {"isbn": "ISBN", "issn": "issn", "eissn": "eISSN"}, (
                "column names are correctly extracted from data"
            )

    def test_record_generation(self):
        reader = CsvTitleListReader()
        with open("test-data/tagging_batch/plain-title-list.csv", "r") as infile:
            data = list(reader.parse_data(infile))
        assert len(data) == 7
        assert data[0].title_rec.isbn == "9780787960186"
        assert data[0].tag_names == []

    @pytest.mark.parametrize(
        ["batch_size", "num_queries"], [(1, 7), (2, 4), (6, 2), (10, 1), (1000, 1)]
    )
    def test_title_matching(self, batch_size, num_queries, django_assert_num_queries):
        TitleFactory.create(isbn="9780787960186")
        TitleFactory.create(issn="1234-5678")
        TitleFactory.create(issn_l="1225-1225")
        reader = CsvTitleListReader()
        with open("test-data/tagging_batch/plain-title-list.csv", "r") as infile:
            with django_assert_num_queries(num_queries):
                data = list(reader.process_source(infile, batch_size=batch_size))
        assert len(data) == 7
        assert [len(rec.title_ids) for rec in data] == [1, 1, 0, 0, 1, 0, 1]

    def test_explicit_tags_extraction(self):
        reader = CsvTitleListReader(tag_name_column="tag")
        with open("test-data/tagging_batch/plain-title-list-with-tags.csv", "r") as infile:
            data = list(reader.parse_data(infile))
        assert len(data) == 7
        assert data[0].title_rec.isbn == "9780787960186"
        assert data[0].tag_names == ["prase"]

    @pytest.mark.parametrize(
        "tag_col", ["tag", "tag ", " TAG", " tAg\t", "TaG\n", "TAG\r\n", "\ntag"]
    )
    def test_explicit_tags_extraction_with_mangled_col_name(self, tag_col):
        infile = StringIO(f'ISSN,"{tag_col}"\n1234-5678,prase')
        reader = CsvTitleListReader(tag_name_column="tag")
        infile.seek(0)
        data = list(reader.parse_data(infile))
        assert len(data) == 1
        assert data[0].title_rec.issn == "1234-5678"
        assert data[0].tag_names == ["prase"]

    def test_explicit_tags_extraction_nonexistent_col_name(self):
        infile = StringIO("ISSN,tags\n1234-5678,prase")
        infile.seek(0)
        reader = CsvTitleListReader(tag_name_column="tag")
        with pytest.raises(ValueError):
            list(reader.parse_data(infile))
