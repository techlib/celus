import csv
from datetime import timedelta

import pyarrow.parquet as pq
import pytest
from ch_export.cubes import OrganizationTagCube, PlatformTagCube, TitleTagCube
from ch_export.models import AccessLogExport, AccessLogExportBatch, AccessLogExportTask
from core.fake_data import UserFactory
from django.db.models import Q
from django.utils import timezone
from tags.fake_data import TagClassFactory, TagFactory
from tags.models import AccessibleBy, OrganizationTag, PlatformTag, Tag, TitleTag

from logs.cubes import ch_backend
from logs.fake_data import DimensionTextFactory, ImportBatchFullFactory, ReportTypeFactory
from logs.logic.export_analytical import (
    CsvExport,
    HCubeExport,
    ParquetExport,
    convert_list_to_csv_row,
)
from logs.logic.export_analytical.exports.generic import yop_to_number
from logs.models import AccessLog, ImportBatch
from test_scenarios.basic import *  # noqa - fixtures


def other_tags(access_logs):
    tag_class = TagClassFactory.create(name="INTERNAL TAG CLASS", internal=True)
    tag1 = TagFactory.create(tag_class=tag_class, name="INTERNAL TAG")

    TitleTag.objects.create(tag=tag1, target_id=access_logs[0].target_id)


@pytest.fixture
def tag_data():
    tr = ReportTypeFactory()
    ib = ImportBatchFullFactory(report_type=tr)
    access_logs = list(AccessLog.objects.filter(import_batch=ib))

    tag_class = TagClassFactory.create(name="Test Tag Class", internal=False)
    tag1 = TagFactory.create(tag_class=tag_class, name="Tag1", can_see=AccessibleBy.EVERYBODY)
    tag2 = TagFactory.create(tag_class=tag_class, name="Tag2", can_see=AccessibleBy.EVERYBODY)
    tag3 = TagFactory.create(
        tag_class=tag_class, name="Tag3", can_see=AccessibleBy.OWNER, owner=UserFactory()
    )

    TitleTag.objects.create(tag=tag1, target_id=access_logs[0].target_id)
    TitleTag.objects.create(tag=tag1, target_id=access_logs[1].target_id)
    TitleTag.objects.create(tag=tag2, target_id=access_logs[1].target_id)
    TitleTag.objects.create(tag=tag3, target_id=access_logs[2].target_id)

    OrganizationTag.objects.create(tag=tag1, target_id=access_logs[0].organization_id)
    OrganizationTag.objects.create(tag=tag3, target_id=access_logs[0].organization_id)

    PlatformTag.objects.create(tag=tag1, target_id=access_logs[0].platform_id)
    PlatformTag.objects.create(tag=tag3, target_id=access_logs[0].platform_id)

    other_tags(access_logs)
    return locals()


@pytest.mark.parametrize(
    "yop_str,expected",
    [
        # Empty / falsy values
        ("", 0),
        (None, 0),
        # Exactly 4 digits — valid year
        ("2020", 2020),
        ("0001", 1),
        ("9999", 9999),
        # any 1-4 digit number — valid
        ("202", 202),
        ("1", 1),
        # more than 4 digits — invalid
        ("12345", 0),
        ("123456789012", 0),
        # Non-numeric strings
        ("abc", 0),
        # Mixed text with exactly 4 digits embedded
        ("Year: 2021", 2021),
        ("2023 Acme", 2023),
        ("a1234b", 1234),
        ("1234a", 1234),
        ("a1234", 1234),
        ("1896-1899", 1896),
        # Mixed text with more than 4 consecutive digits — invalid
        ("abc12345def", 0),
        ("12345a", 0),
        ("a12345", 0),
        # mixed text with less than 4 digits — invalid
        ("123a", 0),
        ("a123", 0),
        ("a123b6", 0),
    ],
    ids=lambda val: repr(val),
)
def test_extract_yop_number(yop_str, expected):
    assert yop_to_number(yop_str) == expected


def test_convert_list_to_csv_row():
    result = convert_list_to_csv_row(["Tag1", "Tag2"])
    assert result == "Tag1,Tag2"

    result = convert_list_to_csv_row(["Tag, with comma", 'Tag with "quotes"'])
    assert result == '"Tag, with comma","Tag with ""quotes"""'


@pytest.mark.clickhouse
@pytest.mark.usefixtures("clickhouse_on_off")
@pytest.mark.django_db(transaction=True)
class TestAnalyticalExport:
    # These represent the occurrences of a given value in a given
    # col. Only the columns mentioned are checked. It works but makes the test
    # unfortunately dependent on the test data.
    EXPECTED_DATA_SLICER = {
        "metric__short_name": {"m1": 1296, "m2": 1296, "m3": 1296},
        "organization__name": {
            "Organization 1": 1296,
            "Organization 2": 1296,
            "Organization 3": 1296,
        },
        "platform__name": {"Platform 1": 1296, "Platform 2": 1296, "Platform 3": 1296},
        "title__name": {"Title 1": 1296, "Title 2": 1296, "Title 3": 1296},
        "title__isbn": {"123456789": 1296, "": 2592},
        "title__issn_l": {"": 3888},
        "dim1name": {"A": 1296, "B": 1296, "C": 1296},
        "dim2name": {"XX": 972, "YY": 972, "ZZ": 972, "A": 972},
    }

    def test_csv_slicer(self, flexible_slicer_test_data):
        path = "/tmp/analytical_export_test_slicer.csv"
        CsvExport(
            output=path,
            force_overwrite=True,
            report_type=flexible_slicer_test_data["report_types"][1],
        ).export()

        with open(path, newline="") as fp:
            reader = csv.DictReader(fp)
            header = (
                "metric_id,metric__short_name,organization_id,organization__name,platform_id,"
                "platform__name,platform__counter_registry_id,title_id,title__name,title__pub_type,"
                "title__isbn,title__issn,title__eissn,title__issn_l,title__doi,title__proprietary_ids,dim1name,dim2name,value,date,import_batch_id".split(
                    ","
                )
            )
            print(f"reader fieldnames: {reader.fieldnames}")
            assert reader.fieldnames == header

            count = {k: {} for k in self.EXPECTED_DATA_SLICER.keys()}
            for row in reader:
                for k in count.keys():
                    count[k].setdefault(row[k], 0)
                    count[k][row[k]] += 1

            assert count == self.EXPECTED_DATA_SLICER

    def test_csv_factory(self):
        dt1 = DimensionTextFactory.create(text="translated1")
        dt2 = DimensionTextFactory.create(text="translated2")
        # Use original dimension short_names for ReportType so the DimensionText objects
        # are correctly linked via their dimensions
        dim_short_names = [dt1.dimension.short_name, dt2.dimension.short_name]
        tr = ReportTypeFactory(dimensions=dim_short_names)
        # Column names in the export are lowercased
        dim_cols = [d.lower() for d in dim_short_names]
        ibs: list[ImportBatch] = [
            ImportBatchFullFactory(create_accesslogs__dim1=dt1.id),
            ImportBatchFullFactory(create_accesslogs__dim2=dt2.id),
            ImportBatchFullFactory(create_accesslogs__dim1=dt1.id, create_accesslogs__dim2=dt2.id),
            *ImportBatchFullFactory.create_batch(3, report_type=tr),
        ]

        path = "/tmp/analytical_export_test_factory.csv"
        backend = CsvExport(output=path, force_overwrite=True, report_type=tr)
        backend.export()
        with open(path, newline="") as fp:
            reader = csv.DictReader(fp)
            expected_header = list(backend.cols.values())
            assert dim_cols[0] in expected_header
            assert dim_cols[1] in expected_header
            assert reader.fieldnames == expected_header

            fields_reverse = {v: k for k, v in backend.cols.items()}

            # we're dealing with 100 rows from ImportBatches, so it's not slow
            count = 0
            INT_HEADERS = {h for h in expected_header if h.endswith("_id") and "__" not in h}
            # Array columns that need special handling
            ARRAY_COLS = {"title__proprietary_ids", "item__proprietary_ids"}
            for row in reader:
                count += 1
                # Build filter kwargs accounting for optional UUID in platform__counter_registry_id
                q = Q()
                for k in expected_header:
                    if k in dim_cols:
                        continue
                    if k == "platform__counter_registry_id" and row[k] == "":
                        # UUID cannot be filtered using empty string
                        q &= Q(**{f"{fields_reverse[k]}__isnull": True})
                        continue
                    elif k in ARRAY_COLS:
                        # Array columns: empty string means empty array
                        if row[k] == "" or row[k] is None:
                            q &= Q(**{f"{fields_reverse[k]}": []})
                        else:
                            q &= Q(
                                **{f"{fields_reverse[k]}": [x.strip() for x in row[k].split("|")]}
                            )
                    else:
                        q &= Q(**{fields_reverse[k]: int(row[k]) if k in INT_HEADERS else row[k]})
                assert AccessLog.objects.filter(q).count() == 1, "row not found in db"

                # check for translations of DimensionText
                if int(row["import_batch_id"]) == ibs[0].id:
                    assert row[dim_cols[0]] == "translated1"
                    assert row[dim_cols[1]] == ""
                elif int(row["import_batch_id"]) == ibs[1].id:
                    assert row[dim_cols[0]] == ""
                    assert row[dim_cols[1]] == "translated2"
                elif int(row["import_batch_id"]) == ibs[2].id:
                    assert row[dim_cols[0]] == "translated1"
                    assert row[dim_cols[1]] == "translated2"
                else:
                    assert row[dim_cols[0]] == ""
                    assert row[dim_cols[1]] == ""
            assert count == AccessLog.objects.filter(report_type=tr).count()

    def test_parquet_slicer(self, flexible_slicer_test_data):
        path = "/tmp/analytical_export_test_slicer.parquet"
        ParquetExport(
            output=path,
            force_overwrite=True,
            report_type=flexible_slicer_test_data["report_types"][1],
        ).export()

        table = pq.read_table(path)
        expected_columns = (
            "metric_id,metric__short_name,organization_id,organization__name,platform_id,"
            "platform__name,platform__counter_registry_id,title_id,title__name,title__pub_type,title__isbn,title__issn,"
            "title__eissn,title__issn_l,title__doi,title__proprietary_ids,dim1name,dim2name,value,date,import_batch_id".split(
                ","
            )
        )
        assert list(table.column_names) == expected_columns

        # Check that we have the expected data
        assert table.num_rows > 0
        metric_names = table.column("metric__short_name").to_pylist()
        org_names = table.column("organization__name").to_pylist()
        platform_names = table.column("platform__name").to_pylist()
        assert "m1" in metric_names
        assert "Organization 1" in org_names
        assert "Platform 1" in platform_names

        # Check data types
        metric_ids = table.column("metric_id").to_pylist()
        title_ids = table.column("title_id").to_pylist()
        values = table.column("value").to_pylist()
        plat_cr_ids = table.column("platform__counter_registry_id").to_pylist()
        prop_ids = table.column("title__proprietary_ids").to_pylist()
        assert all(isinstance(x, int) for x in metric_ids), (
            f"Expected integers for metric_id, got {[type(x) for x in metric_ids[:3]]}"
        )
        assert all(isinstance(x, int) for x in title_ids), (
            f"Expected integers for title_id, got {[type(x) for x in title_ids[:3]]}"
        )
        assert all(isinstance(x, int) for x in values), (
            f"Expected integers for value, got {[type(x) for x in values[:3]]}"
        )
        assert all(isinstance(x, str) for x in plat_cr_ids), (
            f"Expected strings for platform__counter_registry_id,\
            got {[type(x) for x in plat_cr_ids[:3]]}"
        )
        assert all(isinstance(x, list) for x in prop_ids), (
            f"Expected lists for title__proprietary_ids, got {[type(x) for x in prop_ids[:3]]}"
        )

    def test_csv_yop_number_column(self, tmp_path):
        # Report type with a single YOP dimension
        tr = ReportTypeFactory(dimensions=["YOP"])
        ImportBatchFullFactory(report_type=tr)

        path = tmp_path / "analytical_export_test_yop.csv"
        CsvExport(output=str(path), force_overwrite=True, report_type=tr).export()

        with path.open(newline="") as fp:
            reader = csv.DictReader(fp)
            header = reader.fieldnames

        # Both columns should be present and yop__number should follow yop
        assert "yop" in header
        assert "yop__number" in header
        assert header[header.index("yop") + 1] == "yop__number"

    def test_parquet_yop_number_column(self, tmp_path):
        # Report type with a single YOP dimension
        tr = ReportTypeFactory(dimensions=["YOP"])
        ImportBatchFullFactory(report_type=tr)

        path = tmp_path / "analytical_export_test_yop.parquet"
        ParquetExport(output=str(path), force_overwrite=True, report_type=tr).export()

        table = pq.read_table(path)
        cols = list(table.column_names)

        # Both columns should be present and yop__number should follow yop
        assert "yop" in cols
        assert "yop__number" in cols
        assert cols[cols.index("yop") + 1] == "yop__number"

        # And it should be an integer column
        yop_numbers = table.column("yop__number").to_pylist()
        assert all(isinstance(v, int) for v in yop_numbers)


@pytest.mark.clickhouse
@pytest.mark.usefixtures("clickhouse_db")
@pytest.mark.django_db(transaction=True)
class TestHCubeExport:
    _export_table_name = "test_hcube_export_clickhouse"

    @pytest.fixture
    def export_table(self):
        """
        We need to ensure proper cleanup of the exported tables.
        We export into the same datatabase as the main database, but the automatic cleanup
        (done in the `clickhouse_db` fixture) only takes care of the normal tables -
        not the export tables. So we need to drop them here.
        """
        with ch_backend.pool.get_client() as client:
            for table in [
                self._export_table_name,
                OrganizationTagCube.Clickhouse.table_name,
                PlatformTagCube.Clickhouse.table_name,
                TitleTagCube.Clickhouse.table_name,
            ]:
                client.execute(f"DROP TABLE IF EXISTS {ch_backend.database}.{table}")
                ch_backend._table_exists.pop(table, None)
        yield self._export_table_name

    def test_hcube_clickhouse(self, flexible_slicer_test_data, export_table):
        rt = flexible_slicer_test_data["report_types"][1]

        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=rt)
        export.export()

        count = {k: {} for k in TestAnalyticalExport.EXPECTED_DATA_SLICER.keys()}
        for row in export.cube_backend.get_records(export.cube.query()):
            for k in count.keys():
                val = getattr(row, k)
                count[k].setdefault(val, 0)
                count[k][val] += 1

        assert count == TestAnalyticalExport.EXPECTED_DATA_SLICER
        with export.cube_backend.pool.get_client() as client:
            comment = client.execute(
                "SELECT comment FROM system.tables WHERE database = %(db)s AND name = %(table)s;",
                {"db": export.cube_backend.database, "table": export_table},
            )[0][0]
            assert "last update: " in comment, "Expected the comment to be set on the table"
            assert rt.name in comment, "Expected the report type name to be in the comment"

        # Create AccessLogExportTask records to mark the first export as done,
        # so the second export correctly detects no modifications
        sync_time = timezone.now()
        for org in flexible_slicer_test_data["organizations"]:
            ale = AccessLogExport.objects.create(organization=org)
            batch = AccessLogExportBatch.objects.create(export=ale)
            AccessLogExportTask.objects.create(
                batch=batch, report_type=rt, finished=sync_time, error=""
            )

        export = HCubeExport(
            cube_backend=ch_backend, table=export_table, report_type=rt, last_synced=sync_time
        )
        assert export.export() == 0, "exporting twice shouldn't update anything"

    def test_hcube_title_tags_internal(self, tag_data, export_table):
        """
        Test that internal tags are also exported and have `internal` flag set to True.
        """
        tr = tag_data["tr"]
        access_logs = tag_data["access_logs"]

        # Export the main data
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        # Populate tag tables using the batch refresh method
        export_obj = AccessLogExport(organization=None)
        batch = AccessLogExportBatch(export=export_obj)

        # Call refresh_export_tags with the test backend
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)

        # Query title_tags table and verify it's populated correctly
        title_tags_map = {}
        internal_tags = Tag.objects.filter(tag_class__internal=True).values_list("id", flat=True)
        for row in export.cube_backend.get_records(TitleTagCube.query()):
            if row.title_id not in title_tags_map:
                title_tags_map[row.title_id] = []
            assert row.internal == (row.tag_id in internal_tags), "Internal tag flag is not correct"
            title_tags_map[row.title_id].append(f"{row.tag_class__name} / {row.tag__name}")

        # Sort tags for consistent comparison
        for title_id in title_tags_map:
            title_tags_map[title_id].sort()

        # Verify tags match expectations
        assert access_logs[0].target_id in title_tags_map
        assert title_tags_map[access_logs[0].target_id] == [
            "INTERNAL TAG CLASS / INTERNAL TAG",
            "Test Tag Class / Tag1",
        ]

        assert access_logs[1].target_id in title_tags_map
        assert title_tags_map[access_logs[1].target_id] == [
            "Test Tag Class / Tag1",
            "Test Tag Class / Tag2",
        ]
        # only owner tag
        assert access_logs[2].target_id not in title_tags_map

    def test_hcube_title_tags_join(self, tag_data, export_table):
        """
        Test that the tag table can be joined with the main export table.
        """
        tr = tag_data["tr"]
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        # Populate tag tables using the batch refresh method
        export_obj = AccessLogExport(organization=None)
        batch = AccessLogExportBatch(export=export_obj)
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)

        tags_title_ids = set()
        for row in export.cube_backend.get_records(TitleTagCube.query()):
            tags_title_ids.add(row.title_id)

        main_table_title_ids = set()
        for row in export.cube_backend.get_records(export.cube.query()):
            main_table_title_ids.add(row.title_id)

        for title_id in tags_title_ids:
            assert title_id in main_table_title_ids, (
                f"Title {title_id} has tags but doesn't exist in main export"
            )

    def test_hcube_platform_tags(self, tag_data, export_table):
        """
        Test that platform tags are populated correctly.
        """

        tr = tag_data["tr"]
        access_logs = tag_data["access_logs"]

        # Export the main data
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        # Populate tag tables using the batch refresh method
        # Create minimal export objects to use the refresh method
        export_obj = AccessLogExport(organization=None)
        batch = AccessLogExportBatch(export=export_obj)

        # Call refresh_export_tags with the test backend
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)

        # Query tag tables and verify they're populated correctly
        platform_tags = {}
        for row in export.cube_backend.get_records(PlatformTagCube.query()):
            if row.platform_id not in platform_tags:
                platform_tags[row.platform_id] = []
            platform_tags[row.platform_id].append(f"{row.tag_class__name} / {row.tag__name}")

        assert access_logs[0].platform_id in platform_tags.keys()
        assert len(platform_tags[access_logs[0].platform_id]) == 1
        assert platform_tags[access_logs[0].platform_id][0] == "Test Tag Class / Tag1"

    def test_hcube_organization_tags(self, tag_data, export_table):
        """
        Test that tag tables (title_tags, organization_tags, platform_tags) are populated
        correctly and can be queried alongside the main export table.
        """

        tr = tag_data["tr"]
        access_logs = tag_data["access_logs"]

        # Export the main data
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        # Populate tag tables using the batch refresh method
        # Create minimal export objects to use the refresh method
        export_obj = AccessLogExport(organization=None)
        batch = AccessLogExportBatch(export=export_obj)

        # Call refresh_export_tags with the test backend
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)

        # Query tag tables and verify they're populated correctly
        organization_tags = {}
        for row in export.cube_backend.get_records(OrganizationTagCube.query()):
            if row.organization_id not in organization_tags:
                organization_tags[row.organization_id] = []
            organization_tags[row.organization_id].append(
                f"{row.tag_class__name} / {row.tag__name}"
            )

        assert access_logs[0].organization_id in organization_tags.keys()
        assert len(organization_tags[access_logs[0].organization_id]) == 1
        assert organization_tags[access_logs[0].organization_id][0] == "Test Tag Class / Tag1"

    def test_hcube_schema_change_triggers_full_reexport(
        self, flexible_slicer_test_data, export_table
    ):
        """
        When the export table schema changes (new columns added), all existing data
        should be deleted and fully re-exported to ensure data consistency.
        """
        rt = flexible_slicer_test_data["report_types"][1]

        # First export — creates and populates the table
        export1 = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=rt)
        first_count = export1.export()
        assert first_count > 0

        # Create AccessLogExportTask records to mark the first export as done,
        # so the second export correctly detects no modifications
        sync_time = timezone.now()
        for org in flexible_slicer_test_data["organizations"]:
            ale = AccessLogExport.objects.create(organization=org)
            batch = AccessLogExportBatch.objects.create(export=ale)
            AccessLogExportTask.objects.create(
                batch=batch, report_type=rt, finished=sync_time, error=""
            )

        # Second export with same schema — should be incremental (no new data)
        export2 = HCubeExport(
            cube_backend=ch_backend, table=export_table, report_type=rt, last_synced=sync_time
        )
        assert export2.export() == 0, "No changes, so nothing should be exported"

        # Simulate a schema change by dropping a column from the ClickHouse table.
        # When the next HCubeExport is created, sync_storage will detect the missing column,
        # add it back, and the `if added:` check will delete all records to force a full re-export.
        with ch_backend.pool.get_client() as client:
            client.execute(f"ALTER TABLE {ch_backend.database}.{export_table} DROP COLUMN dim1name")

        # Third export — should detect the schema change and do a full re-export
        export3 = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=rt)
        third_count = export3.export()
        assert third_count == first_count, "After schema change, all data should be re-exported"

    def test_hcube_one_organization(self, tag_data, export_table):
        """
        Test that when we create export for 1 organization,
        the organization tag table does not get created.
        """
        tr = tag_data["tr"]
        access_logs = tag_data["access_logs"]
        organization = access_logs[0].organization

        # Export the main data
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        # Populate tag tables using the batch refresh method
        export_obj = AccessLogExport(organization=organization)
        batch = AccessLogExportBatch(export=export_obj)
        batch.refresh_export_tags(backend=export.cube_backend, organization=organization)

        # verify that the organization tags table does not exist
        with export.cube_backend.pool.get_client() as client:
            exists = (
                client.execute(
                    "EXISTS TABLE {db:Identifier}.{table:Identifier}",
                    {
                        "db": export.cube_backend.database,
                        "table": OrganizationTagCube.Clickhouse.table_name,
                    },
                    settings={"server_side_params": True},
                )[0][0]
                == 1
            )
        assert not exists

    def test_hcube_modified_import_batches_re_exported(self, export_table):
        """
        Test that modified import batches are deleted from remote and re-exported.
        """
        tr = ReportTypeFactory()
        ibs = [ImportBatchFullFactory(report_type=tr) for _ in range(2)]

        # First export
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()
        initial_count = sum(1 for _ in ch_backend.get_records(export.cube.query()))
        assert set(export.affected_import_batch_ids) == {ib.pk for ib in ibs}, (
            "affected import batches are populated"
        )

        # Create finished AccessLogExportTasks for each organization to simulate a previous
        # successful export. The finished time must be after last_clickhoused of all ibs
        # so they appear as already synced.
        sync_time = timezone.now()
        for ib in ibs:
            ale = AccessLogExport.objects.create(organization=ib.organization)
            batch = AccessLogExportBatch.objects.create(export=ale)
            AccessLogExportTask.objects.create(
                batch=batch, report_type=tr, finished=sync_time, error=""
            )

        # Simulate modification of one import batch by setting last_clickhoused after
        # the last export task finished time
        future_time = timezone.now() + timedelta(seconds=1)
        ImportBatch.objects.filter(pk=ibs[0].pk).update(last_clickhoused=future_time)

        # Second export
        export2 = HCubeExport(
            cube_backend=ch_backend, table=export_table, report_type=tr, last_synced=sync_time
        )
        count = export2.export()

        # The modified batch should have been re-exported
        assert count > 0, "Modified import batch should have been re-exported"
        assert set(export2.affected_import_batch_ids) == {ibs[0].pk}
        assert export2.stats.get("modified_ibs_count", 0) == 1
        assert export2.stats.get("deleted_ibs_count", 0) == 0

        # Verify data is still in remote
        final_count = sum(1 for _ in ch_backend.get_records(export2.cube.query()))
        assert final_count == initial_count, "Data count should remain the same after re-export"

    def test_hcube_tag_cubes_have_last_update(self, tag_data, export_table):
        """
        After refresh_export_tags(), all rows in each tag cube should have a last_update
        that is a recent datetime, and all rows within a cube share the same timestamp.
        """
        tr = tag_data["tr"]

        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()

        export_obj = AccessLogExport(organization=None)
        batch = AccessLogExportBatch(export=export_obj)

        # Truncate microseconds because ClickHouse DateTime64 has millisecond precision
        before = timezone.now().replace(microsecond=0)
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)
        after = timezone.now()

        for cube_cls in [TitleTagCube, OrganizationTagCube, PlatformTagCube]:
            timestamps = set()
            for row in export.cube_backend.get_records(cube_cls.query()):
                assert row.last_update is not None
                assert before <= row.last_update.replace(tzinfo=before.tzinfo) <= after
                timestamps.add(row.last_update)
            if timestamps:
                assert len(timestamps) == 1, (
                    f"All rows in {cube_cls.__name__} should share the same last_update"
                )

        # Retry to be sure that last_update values are updated
        before = timezone.now().replace(microsecond=0)
        batch.refresh_export_tags(backend=export.cube_backend, organization=None)
        after = timezone.now()

        for cube_cls in [TitleTagCube, OrganizationTagCube, PlatformTagCube]:
            timestamps = set()
            for row in export.cube_backend.get_records(cube_cls.query()):
                assert row.last_update is not None
                assert before <= row.last_update.replace(tzinfo=before.tzinfo) <= after
                timestamps.add(row.last_update)
            if timestamps:
                assert len(timestamps) == 1, (
                    f"All rows in {cube_cls.__name__} should share the same last_update"
                )

    def test_hcube_export_rows_have_last_update(self, export_table):
        """
        After HCubeExport.export(), rows in the dynamic cube should have last_update set.
        """
        tr = ReportTypeFactory()
        ImportBatchFullFactory(report_type=tr)

        # Truncate microseconds because ClickHouse DateTime64 has millisecond precision
        before = timezone.now().replace(microsecond=0)
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()
        after = timezone.now()

        rows = list(ch_backend.get_records(export.cube.query()))
        assert len(rows) > 0
        timestamps = set()
        for row in rows:
            assert row.last_update is not None
            assert before <= row.last_update.replace(tzinfo=before.tzinfo) <= after
            timestamps.add(row.last_update)
        assert len(timestamps) == 1, "All rows should share the same last_update"

        # Retry to be sure that last_update values are updated
        before = timezone.now().replace(microsecond=0)
        export = HCubeExport(cube_backend=ch_backend, table=export_table, report_type=tr)
        export.export()
        after = timezone.now()

        rows = list(ch_backend.get_records(export.cube.query()))
        assert len(rows) > 0
        timestamps = set()
        for row in rows:
            assert row.last_update is not None
            assert before <= row.last_update.replace(tzinfo=before.tzinfo) <= after
            timestamps.add(row.last_update)
        assert len(timestamps) == 1, "All rows should share the same last_update"
