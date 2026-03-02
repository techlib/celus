from collections import Counter

import pytest
from django.db.models import Count
from logs.fake_data import CounterRecordFactory

from publications.logic.title_management import TitleManager, TitleRec
from publications.logic.validation import normalize_isbn, normalize_title
from publications.models import Title


@pytest.mark.django_db
class TestTitleManager:
    def test_mangled_isbn(self):
        """
        Test for a bug that TitleManager looks for data in database with non-normalized isbn
        but uses normalized ISBN when storing new data. This discrepancy may lead to
        database level integrity error because of constraints.
        :return:
        """
        Title.objects.create(name="Foo", isbn="978-0-07-174521-5")
        tm = TitleManager()
        record = TitleRec(
            name="Foo", isbn="978- 0-07-174521-5", issn="", eissn="", doi="", pub_type="U"
        )
        record = tm.normalize_title_rec(record)
        tm.prefetch_titles(records=[record])
        tm.get_or_create(record)

    def test_resolve_unknown_title_pub_types_in_db(self):
        Title.objects.create(
            name="Book",
            isbn="0-8037-4412-9",
            issn="",
            eissn="",
            doi="",
            pub_type=Title.PUB_TYPE_UNKNOWN,
        )
        Title.objects.create(
            name="Book with DOI",
            isbn="0-5312-8211-2",
            issn="",
            eissn="",
            doi="https://dx.doi.org/10.0000/test",
            pub_type=Title.PUB_TYPE_UNKNOWN,
        )
        Title.objects.create(
            name="Journal",
            isbn="",
            issn="1111-2222",
            eissn="",
            doi="",
            pub_type=Title.PUB_TYPE_UNKNOWN,
        )
        Title.objects.create(
            name="eJournal",
            isbn="",
            issn="",
            eissn="3333-4444",
            doi="",
            pub_type=Title.PUB_TYPE_UNKNOWN,
        )
        Title.objects.create(
            name="Hybrid",
            isbn="0-7660-9350-6",
            issn="1111-2222",
            eissn="",
            doi="",
            pub_type=Title.PUB_TYPE_UNKNOWN,
        )
        assert Title.objects.count() == 5
        assert Title.objects.filter(pub_type=Title.PUB_TYPE_UNKNOWN).count() == 5
        TitleManager.resolve_unknown_title_pub_types_in_db()
        assert (
            list(Title.objects.order_by("pub_type").values("pub_type").annotate(count=Count("id")))
        ) == [
            {"pub_type": Title.PUB_TYPE_BOOK, "count": 2},
            {"pub_type": Title.PUB_TYPE_JOURNAL, "count": 2},
            {"pub_type": Title.PUB_TYPE_UNKNOWN, "count": 1},
        ]

    @pytest.mark.parametrize(["reverse"], [(True,), (False,)])  # reverses order of titles bellow
    @pytest.mark.parametrize(
        ["db_title", "in_title", "merge"],
        [
            pytest.param({"name": "AAA"}, {"name": "AAA"}, True, id="simple name match"),
            pytest.param({"name": "AAA"}, {"name": "BBB"}, False, id="simple name mismatch"),
            # at least one matching ID is required
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                {"name": "AAA"},
                False,
                id="incoming has no matching ID",
            ),
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                True,
                id="matching name and isbn",
            ),
            # one matching ID should be enough
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "doi": "xxx"},
                True,
                id="matching name and isbn with extra id",
            ),
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "doi": "xxx"},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "issn": "1111-2222"},
                True,
                id="matching name and isbn with extra id on both sides",
            ),
            # no mismatch between IDs is allowed
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "doi": "xxx"},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "doi": "yyy"},
                False,
                id="clashing ids even though the rest matches",
            ),
            # proprietary IDs may also serve for matching
            pytest.param(
                {"name": "AAA", "proprietary_ids": ["XXX"]},
                {"name": "AAA", "proprietary_ids": ["XXX"]},
                True,
                id="match based on proprietary id",
            ),
            # proprietary IDs matching is case-insensitive
            pytest.param(
                {"name": "AAA", "proprietary_ids": ["XXX"]},
                {"name": "AAA", "proprietary_ids": ["XxX"]},
                True,
                id="case-insensitive match based on proprietary id",
            ),
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "proprietary_ids": ["XXX"]},
                {"name": "AAA", "proprietary_ids": ["XXX"]},
                True,
                id="match on proprietary id with extra id on one side",
            ),
            # mismatching proprietary IDs are no problem if other ids match
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "proprietary_ids": ["XXX"]},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "proprietary_ids": ["YYY"]},
                True,
                id="matching name and id with mismatch in proprietary ids",
            ),
            # matching proprietary IDs do not "save it" when other IDs mismatch
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "proprietary_ids": ["XXX"]},
                {"name": "AAA", "isbn": "978-1-4028-9462-6", "proprietary_ids": ["XXX"]},
                False,
                id="matching name and proprietary id with mismatch in other id",
            ),
            # uri merge - one way
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "uri": "https://aaa.bb/"},
                True,
                id="one way uri merge",
            ),
            # uri merge - two way
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "uri": "https://bbb.aa/"},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "uri": "https://aaa.bb/"},
                True,
                id="two way uri merge",
            ),
            # pub_type upgrade
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "pub_type": Title.PUB_TYPE_UNKNOWN},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "pub_type": Title.PUB_TYPE_BOOK},
                True,
                id="pub_type upgrade",
            ),
            # pub_type upgrade
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0", "pub_type": Title.PUB_TYPE_JOURNAL},
                {"name": "AAA", "isbn": "978-3-16-148410-0", "pub_type": Title.PUB_TYPE_BOOK},
                True,
                id="pub_type upgrade",
            ),
            # isbn normalization
            pytest.param(
                {"name": "AAA", "isbn": "978-3-16-148410-0"},
                {"name": "AAA", "isbn": "9783161484100"},
                True,
                id="isbn normalization",
            ),
            # title normalization
            pytest.param(
                {"name": "AAA  BBB", "isbn": "978-3-16-148410-0"},
                {"name": "AAA BBB", "isbn": "978-3-16-148410-0"},
                True,
                id="title normalization",
            ),
            # case insensitive merging
            pytest.param(
                {"name": "NATURE", "isbn": "978-3-16-148410-0"},
                {"name": "Nature", "isbn": "978-3-16-148410-0"},
                True,
                id="case insensitive title",
            ),
            # title only based match with one proprietary ID
            pytest.param(
                {"name": "Nature", "proprietary_ids": []},
                {"name": "Nature", "proprietary_ids": ["foo"]},
                True,
                id="title only based match with one empty prop id",
            ),
            # title only based match with no proprietary ID
            pytest.param({"name": "Nature"}, {"name": "Nature"}, True, id="title only based match"),
            # title + proprietary ID
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["bar"]},
                {"name": "Nature", "proprietary_ids": ["foo"]},
                False,
                id="title only based match - prop id mismatch",
            ),
            # title + proprietary IDs with different order
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["bar", "foo"]},
                {"name": "Nature", "proprietary_ids": ["foo", "bar"]},
                True,
                id="title only based match - proprietary ids different order",
            ),
            # title + proprietary IDs subset
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["bar", "foo"]},
                {"name": "Nature", "proprietary_ids": ["foo"]},
                True,
                id="same title + one set of proprietary ids is subset of other",
            ),
            # title + proprietary IDs with an intersection
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["bar", "foo"]},
                {"name": "Nature", "proprietary_ids": ["foo", "boo"]},
                True,
                id="same title + sets of proprietary ids have intersection",
            ),
            # title + proprietary IDs subset + other ids on one side - real life Nature from SD
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["SN:41586"]},
                {
                    "name": "Nature",
                    "proprietary_ids": [
                        "EBSCOhost:KBID:50974",
                        "ProQuest:40569",
                        "SN:41586",
                        "gale:0359",
                    ],
                    "issn": "0028-0836",
                    "eissn": "1476-4687",
                    "doi": "10.1038/41586.1476-4687",
                },
                True,
                id="same title + one set of proprietary ids is subset of other + other ids are "
                "present on one side",
            ),
            # title + different IDs
            pytest.param(
                {"name": "Nature", "proprietary_ids": ["bar"], "issn": "1234-5678"},
                {"name": "Nature", "isbn": "978-3-16-148410-0"},
                False,
                id="same title but no matching ids",
            ),
            # strange thing seen in production
            pytest.param(
                {
                    "name": "Sakarya Üniversitesi İlahiyat Fakültesi Dergisi (SAUIFD)",
                    "issn": "2146-9806",
                    "eissn": "1304-6535",
                    "proprietary_ids": [],
                },
                {
                    "name": "Sakarya Üniversitesi İlahiyat Fakültesi Dergisi (SAUIFD)",
                    "issn": "2146-9806",
                    "eissn": "1304-6535",
                    "proprietary_ids": ["EBSCOhost:KBID:898430"],
                },
                True,
                id="turkish I problem",
            ),
        ],
    )
    def test_get_or_create_merging_strategy(
        self, db_title: dict, in_title: dict, merge: bool, reverse: bool
    ):
        if reverse:
            # switch db_title <-> in_title because the result should not depend on the order
            # of imports, so we get some extra testing for free and do not need to create
            # reversed tests manually
            db_title, in_title = in_title, db_title
        # prepare the db_title in the database as if it were imported before
        db_title = dict(db_title)  # create copy not to change it for the following run if modified
        # the following would normally happen on first import of the title
        db_title["name"] = normalize_title(db_title["name"])
        if "uri" in db_title:
            # uri is stored in an array, so we need to wrap it here
            db_uri = db_title.pop("uri")
            db_title["uris"] = [db_uri]
        if "isbn" in db_title:
            # this would normally happen on first import of the title
            db_title["isbn"] = normalize_isbn(db_title["isbn"])
        Title.objects.create(**db_title)
        assert Title.objects.count() == 1
        # now process the in_title
        title_rec = TitleRec(**in_title)
        assert isinstance(title_rec.proprietary_ids, set)
        tm = TitleManager()
        # the following is necessary because normalization would normally be carried out
        # in `counter_record_to_title_rec` which we do not use here
        title_rec = tm.normalize_title_rec(title_rec)
        tm.prefetch_titles([title_rec])
        tm.get_or_create(title_rec)
        if merge:
            assert Title.objects.count() == 1, "titles should be merged"
            # compare all different IDs and check they were merged from both records
            title = Title.objects.get()
            for id_attr in "isbn", "issn", "eissn", "doi":
                # id_attrs should be merged
                exp_value = db_title.get(id_attr, "") or in_title.get(id_attr, "")
                if id_attr == "isbn":
                    exp_value = normalize_isbn(exp_value)
                assert getattr(title, id_attr) == exp_value, (
                    f'{id_attr} is DB should be "{exp_value}"'
                )
            assert set(title.proprietary_ids) == set(db_title.get("proprietary_ids", "")) | set(
                in_title.get("proprietary_ids", [])
            )
            assert set(title.uris) == set(
                filter(None, [*db_title.get("uris", []), in_title.get("uri")])
            )
            db_pub_type = db_title.get("pub_type", Title.PUB_TYPE_UNKNOWN)
            in_pub_type = in_title.get("pub_type", Title.PUB_TYPE_UNKNOWN)
            if db_pub_type != Title.PUB_TYPE_UNKNOWN:
                assert title.pub_type == db_pub_type, "DB pub_type should be preserved"
            elif in_pub_type != Title.PUB_TYPE_UNKNOWN:
                assert title.pub_type == in_pub_type, "Incoming pub_type should be used"
            else:
                assert title.pub_type == Title.PUB_TYPE_UNKNOWN, "pub_type should be unknown"
            # check that when reimporting the same in_record that it does not hit database again
            # (this checks that the pre-fetched data in TitleManager are properly updated on merge)
            tm.stats = Counter()
            tm.get_or_create(title_rec)
            assert tm.stats["existing"] == 1, "the reimported title should be there in full"
        else:
            assert Title.objects.count() == 2, "titles should not be merged"

    def test_get_or_create(self):
        """
        Creating same title
        """
        tm = TitleManager()
        record = TitleRec(name="TITLE", pub_type=Title.PUB_TYPE_BOOK, isbn="977-481-83-13d6-2")

        # creating same title
        pk1 = tm.get_or_create(record)
        assert tm.stats["created"] == 1
        assert tm.stats["existing"] == 0
        pk2 = tm.get_or_create(record)
        assert tm.stats["created"] == 1
        assert tm.stats["existing"] == 1
        assert pk1 is not None
        assert pk2 is not None
        assert pk1 == pk2

    def test_get_or_create_with_two_winners(self):
        """
        Test a real-world situation where there are two matching candidates in the DB.

        The challenge here is that if we pick the wrong one and then 'upgrade it' using the
        data from the incoming data, it would start clashing with the other record, which we
        need to avoid.
        """
        Title.objects.create(name="A", issn="1111-2222")
        t2 = Title.objects.create(name="A", issn="1111-2222", eissn="2222-1111")

        tm = TitleManager()
        record = TitleRec(name="A", issn="1111-2222", eissn="2222-1111")
        tm.prefetch_titles([record])
        pk = tm.get_or_create(record)
        assert tm.stats["existing"] == 1, "find existing, not upgrade other if we don't have to"
        assert pk == t2.pk

    def test_get_or_create_same_score_same_ordering(self):
        """
        Test a situation when two titles have exactly the same score.

        In this case the older title (with lower pk) should be picked.
        Note that this test was added to aviod non-deterministic result
        based on db sorting.
        """
        Title.objects.create(name="A", doi="https://x/", eissn="2222-1111")
        title = Title.objects.create(name="A", issn="1111-2222", doi="https://x/")
        Title.objects.create(name="A", issn="1111-2222", eissn="2222-1111")

        tm = TitleManager()
        record = TitleRec(name="A", issn="1111-2222")
        pk = tm.get_or_create(record)
        assert tm.stats["existing"] == 1, "find existing, not upgrade other if we don't have to"
        assert pk == title.pk, "oldest title with highest score was picked"

    def test_get_or_create_with_three_winners(self):
        """
        Test a real-world situation where there are two matching candidates in the DB.

        The challenge here is that if we pick the wrong one and then 'upgrade it' using the
        data from the incoming data, it would start clashing with the other record, which we
        need to avoid.
        """
        Title.objects.create(name="A", issn="1111-2222")
        Title.objects.create(name="A", issn="1111-2222", eissn="2222-1111")
        t3 = Title.objects.create(name="A", issn="1111-2222", eissn="2222-1111", doi="https://x/")

        tm = TitleManager()
        record = TitleRec(name="A", issn="1111-2222", eissn="2222-1111")
        tm.prefetch_titles([record])
        pk = tm.get_or_create(record)
        assert tm.stats["existing"] == 1, "find existing, not upgrade other if we don't have to"
        assert pk == t3.pk

    @pytest.mark.parametrize(
        ["ids", "attrs"],
        [
            ({"Print_ISSN": "1111-2222"}, {"issn": "1111-2222"}),
            (
                {"Print_ISSN": "1111-2222", "Proprietary": "FOO"},
                {"issn": "1111-2222", "proprietary_ids": {"FOO"}},
            ),
            # test normalization as well
            (
                {"Print_ISSN": "1111- 2222 ", "Proprietary": " FOO ", "ISBN": "978-3-16-148410-0"},
                {"issn": "1111-2222", "proprietary_ids": {"FOO"}, "isbn": "9783161484100"},
            ),
            # garbage in ISBN
            (
                {
                    "Print_ISSN": "1111- 2222 ",
                    "Proprietary": " FOO ",
                    "ISBN": "978-3-16-148410-0 (print); 978-3-16-148411-1 (ebook)",
                },
                {"issn": "1111-2222", "proprietary_ids": {"FOO"}, "isbn": "9783161484100"},
            ),
            # garbage in ISSN
            (
                {"Print_ISSN": "1111- 2222 (print)", "Proprietary": " FOO "},
                {"issn": "1111-2222", "proprietary_ids": {"FOO"}},
            ),
            (
                {"Print_ISSN": "garbage 1111-2222", "Proprietary": " FOO "},
                {"issn": "1111-2222", "proprietary_ids": {"FOO"}},
            ),
            (
                {"Print_ISSN": "garbagegarbage", "Proprietary": " FOO "},
                {"issn": "garbagega", "proprietary_ids": {"FOO"}},
            ),
        ],
    )
    def test_counter_record_to_title_rec(self, ids, attrs):
        cr = CounterRecordFactory.create(title_ids=ids)
        tm = TitleManager()
        title_rec = tm.counter_record_to_title_rec(cr)
        for key, value in attrs.items():
            assert getattr(title_rec, key) == value
        for key in ["issn", "eissn", "isbn", "doi", "proprietary_ids", "uri"]:
            if key not in attrs:
                assert not getattr(title_rec, key), "unset attribute should be empty"

    @pytest.mark.parametrize(
        "data_type,expected_pub_type",
        [
            ("Journal", Title.PUB_TYPE_JOURNAL),
            ("Book", Title.PUB_TYPE_BOOK),
            ("Database", Title.PUB_TYPE_DATABASE),
            ("Other", Title.PUB_TYPE_OTHER),
            ("Report", Title.PUB_TYPE_REPORT),
            ("Newspaper_or_Newsletter", Title.PUB_TYPE_NEWSPAPER),
            ("Multimedia", Title.PUB_TYPE_MULTIMEDIA),
            ("Article", Title.PUB_TYPE_ARTICLE),
            ("Book_Segment", Title.PUB_TYPE_BOOK_SEGMENT),
            ("Dataset", Title.PUB_TYPE_DATASET),
            ("Platform", Title.PUB_TYPE_PLATFORM),
            ("Repository_Item", Title.PUB_TYPE_REPOSITORY_ITEM),
            ("Thesis_or_Dissertation", Title.PUB_TYPE_THESIS_OR_DISSERTATION),
            ("Audiovisual", Title.PUB_TYPE_AUDIOVISUAL),
            ("Image", Title.PUB_TYPE_IMAGE),
            ("Interactive_Resource", Title.PUB_TYPE_INTERACTIVE_RESOURCE),
            ("Sound", Title.PUB_TYPE_SOUND),
            (None, Title.PUB_TYPE_JOURNAL),  # issn => journal
        ],
    )
    def test_counter_record_to_item_rec_with_data_types(self, data_type, expected_pub_type):
        cr = CounterRecordFactory.create(
            title_ids={"Print_ISSN": "1111-2222"},
            dimension_data={"Data_Type": data_type} if data_type else {},
        )
        tm = TitleManager()
        title_rec = tm.counter_record_to_title_rec(cr)
        assert title_rec.pub_type == expected_pub_type
