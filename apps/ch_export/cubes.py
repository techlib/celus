from typing import Optional

from clickhouse_driver import Client
from core.tasks import async_mail_admins
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from hcube.api.models.cube import Cube
from hcube.api.models.dimensions import (
    BooleanDimension,
    DateTimeDimension,
    IntDimension,
    StringDimension,
)
from hcube.backends.clickhouse import ClickhouseCubeBackend
from logs.logic.export_analytical.exports.hcube import assert_valid_identifier, sanitize_identifier

ch_export_client: Optional[Client] = None
if settings.CLICKHOUSE_EXPORT_HOST:
    ch_export_client = Client(
        user=settings.CLICKHOUSE_EXPORT_USER,
        password=settings.CLICKHOUSE_EXPORT_PASSWORD,
        host=settings.CLICKHOUSE_EXPORT_HOST,
        port=settings.CLICKHOUSE_EXPORT_PORT,
        secure=settings.CLICKHOUSE_EXPORT_SECURE,
        verify=settings.CLICKHOUSE_EXPORT_VERIFY,
    )


def ch_export_database_prefix() -> str:
    return sanitize_identifier("export_" + settings.DATABASES["default"]["NAME"])


def create_ch_export_database(db: str) -> ClickhouseCubeBackend:
    if not ch_export_client:
        raise ImproperlyConfigured("Clickhouse export backend is not configured")
    assert_valid_identifier(db)
    ch_export_client.execute(
        "CREATE DATABASE IF NOT EXISTS {db:Identifier}",
        {"db": db},
        settings={"server_side_params": True},
    )


def create_ch_export_backend(db: str) -> ClickhouseCubeBackend:
    return ClickhouseCubeBackend(
        database=db,
        user=settings.CLICKHOUSE_EXPORT_USER,
        password=settings.CLICKHOUSE_EXPORT_PASSWORD,
        host=settings.CLICKHOUSE_EXPORT_HOST,
        port=settings.CLICKHOUSE_EXPORT_PORT,
        secure=settings.CLICKHOUSE_EXPORT_SECURE,
        verify=settings.CLICKHOUSE_EXPORT_VERIFY,
    )


def create_ch_export_user(db: str, username: str, password: str) -> str:
    if not ch_export_client:
        raise ImproperlyConfigured("Clickhouse export backend is not configured")
    assert_valid_identifier(db)
    assert_valid_identifier(username)
    ch_export_client.execute(
        "CREATE USER OR REPLACE %(username)s IDENTIFIED BY %(password)s",
        {"username": username, "password": password},
    )
    ch_export_client.execute(f"GRANT SELECT ON {db}.* TO {username}")
    return password


def drop_obsolete_report_type_tables(database: str, active_table_names: set[str]) -> list[str]:
    """
    Drop ClickHouse tables in `database` that correspond to a known Django ReportType but
    are no longer active (i.e. not present in `active_table_names`).

    The cross-check against all existing ReportType short names acts as a safety filter:
    only tables whose names match a known report type are ever considered for removal.
    Everything else — tag tables, merged views, or any externally created tables — is
    left completely untouched.

    Returns the list of dropped table names.
    """
    from logs.models import ReportType  # noqa - avoid module-level circular import

    all_rt_table_names = {
        sanitize_identifier(sn) for sn in ReportType.objects.values_list("short_name", flat=True)
    }
    existing_tables = {
        row[0]
        for row in ch_export_client.execute(
            "SELECT name FROM system.tables WHERE database = %(db)s AND engine != 'View'",
            {"db": database},
        )
    }

    to_drop = (existing_tables & all_rt_table_names) - active_table_names
    for table in to_drop:
        ch_export_client.execute(f"DROP TABLE IF EXISTS {database}.{table}")

    return list(to_drop)


def create_ch_merged_table(
    database: str, rt_common: str, rt_primary: str, rt_secondary: str, fields: list[str]
):
    rt_primary_table = f"{database}.{rt_primary}"
    rt_primary_exists = ch_export_client.execute(f"EXISTS TABLE {rt_primary_table}")[0][0] == 1

    rt_secondary_table = f"{database}.{rt_secondary}"
    rt_secondary_exists = ch_export_client.execute(f"EXISTS TABLE {rt_secondary_table}")[0][0] == 1
    if not rt_primary_exists or not rt_secondary_exists:
        # Tables were not created yet => bail
        async_mail_admins.delay(
            "Failed to created merged tables in clickhouse db export",
            f"At least on of the tables ({rt_primary_table} or {rt_secondary_table}) "
            "is missing in the export db thus merged table can't be created",
        )
        return

    query = f"""\
CREATE OR REPLACE VIEW {database}.{rt_common}_merged AS
SELECT
{"".join(f"    {e},\n" for e in fields)}
    '{rt_primary}' as source_report
FROM {database}.{rt_primary}

UNION ALL

SELECT
{"".join(f"    {e},\n" for e in fields)}
    '{rt_secondary}' as source_report
FROM {database}.{rt_secondary}
LEFT ANTI JOIN {database}.{rt_primary}
    ON {rt_secondary}.date = {rt_primary}.date
   AND {rt_secondary}.organization_id = {rt_primary}.organization_id
   AND {rt_secondary}.platform_id = {rt_primary}.platform_id
"""
    ch_export_client.execute(query)


class TitleTagCube(Cube):
    title_id = IntDimension(signed=False, bits=32, help_text="Internal CELUS id of the title")
    tag_id = IntDimension(signed=False, bits=32, help_text="Internal CELUS id of the tag")
    tag__name = StringDimension(clickhouse={"low_cardinality": True}, help_text="Name of the tag")
    tag_class_id = IntDimension(
        signed=False, bits=32, help_text="Internal CELUS id of the tag class"
    )
    tag_class__name = StringDimension(
        clickhouse={"low_cardinality": True}, help_text="Name of the tag class"
    )
    internal = BooleanDimension(help_text="Whether the tag is internal")
    last_update = DateTimeDimension(help_text="Timestamp of the last sync")

    class Clickhouse:
        table_name = "title_tags"
        primary_key = ["tag_class_id", "tag_id", "title_id"]
        sorting_key = ["tag_class_id", "tag_id", "title_id"]
        engine = "MergeTree"
        use_lightweight_deletes = True


class OrganizationTagCube(Cube):
    organization_id = IntDimension(
        signed=False, bits=32, help_text="Internal CELUS id of the organization"
    )
    tag_id = IntDimension(signed=False, bits=32, help_text="Internal CELUS id of the tag")
    tag__name = StringDimension(clickhouse={"low_cardinality": True}, help_text="Name of the tag")
    tag_class_id = IntDimension(
        signed=False, bits=32, help_text="Internal CELUS id of the tag class"
    )
    tag_class__name = StringDimension(
        clickhouse={"low_cardinality": True}, help_text="Name of the tag class"
    )
    internal = BooleanDimension(help_text="Whether the tag is internal")
    last_update = DateTimeDimension(help_text="Timestamp of the last sync")

    class Clickhouse:
        table_name = "organization_tags"
        primary_key = ["tag_class_id", "tag_id", "organization_id"]
        sorting_key = ["tag_class_id", "tag_id", "organization_id"]
        engine = "MergeTree"
        use_lightweight_deletes = True


class PlatformTagCube(Cube):
    platform_id = IntDimension(signed=False, bits=32, help_text="Internal CELUS id of the platform")
    tag_id = IntDimension(signed=False, bits=32, help_text="Internal CELUS id of the tag")
    tag__name = StringDimension(clickhouse={"low_cardinality": True}, help_text="Name of the tag")
    tag_class_id = IntDimension(
        signed=False, bits=32, help_text="Internal CELUS id of the tag class"
    )
    tag_class__name = StringDimension(
        clickhouse={"low_cardinality": True}, help_text="Name of the tag class"
    )
    internal = BooleanDimension(help_text="Whether the tag is internal")
    last_update = DateTimeDimension(help_text="Timestamp of the last sync")

    class Clickhouse:
        table_name = "platform_tags"
        primary_key = ["tag_class_id", "tag_id", "platform_id"]
        sorting_key = ["tag_class_id", "tag_id", "platform_id"]
        engine = "MergeTree"
        use_lightweight_deletes = True
