import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import chain, islice
from typing import Dict, Iterable, List, Optional, Set

from core.context_managers import needs_clickhouse_sync
from django.db import connection
from django.db.models import F, Q, Sum
from django.db.transaction import atomic, on_commit
from django.utils.timezone import now
from hcube.api.models.aggregation import Sum as HSum
from hcube.backends.clickhouse.data_sources import PostgresqlSource
from publications.models import Title

from ..cubes import AccessLogCube, ch_backend
from ..models import AccessLog, ImportBatch, ImportBatchSyncLog, ReportType

logger = logging.getLogger(__name__)


ZERO_FILL_VIEW_NAME = "AccessLogCubeZeroFillView"


@needs_clickhouse_sync
def initialize_clickhouse():
    # because the database name that is actually used is not known on module initialization
    # we have to modify the source definition here so that it works inside tests, where the
    # name of the database is modified by prefixing it with 'test_'
    django_db = connection.settings_dict["NAME"]
    for dict_def in AccessLogCube.Clickhouse.dictionaries:
        if isinstance(dict_def.source, PostgresqlSource):
            dict_def.source.database = django_db
    ch_backend.initialize_storage(AccessLogCube)
    create_accesslog_zero_fill_view()


@needs_clickhouse_sync
@atomic()
def sync_import_batch_with_clickhouse(import_batch: ImportBatch, batch_size=10_000) -> int:
    logger.info("Syncing import batch %s with clickhouse", import_batch.pk)
    try:
        sync_log = ImportBatchSyncLog.objects.select_for_update().get(
            import_batch_id=import_batch.pk
        )
    except ImportBatchSyncLog.DoesNotExist:
        # the sync log was deleted before we got the lock, nothing to do anymore
        logger.warning("Sync log for import batch %s does not exist", import_batch.pk)
        return 0
    if sync_log.state in (
        ImportBatchSyncLog.STATE_NO_CHANGE,
        ImportBatchSyncLog.STATE_SYNC,
        ImportBatchSyncLog.STATE_SYNC_INTEREST,
    ):
        # all these states can be handled by simply syncing all the import batch data
        out = 0
        try:
            out = AccessLogCube.sync_import_batch_with_cube(
                ch_backend, import_batch, batch_size=batch_size
            )
        except Exception as exc:
            # we need to keep the exception in a different variable as exc will get out of scope
            # for the on_commit error function
            e = exc
            sync_log.state = ImportBatchSyncLog.STATE_SYNC
            sync_log.save()
            logger.error(
                "Error syncing import batch %s with clickhouse: %s",
                import_batch.pk,
                exc,
                exc_info=True,
            )

            def error():
                raise e

            on_commit(error)
        else:
            sync_log.state = ImportBatchSyncLog.STATE_NO_CHANGE
            sync_log.save()
            # the following way of updating the date does not trigger update of last_updated
            # which is important because otherwise it would be always later than `last_clickhoused`
            # which would interfere with the way we find out-of-sync import batches
            ImportBatch.objects.filter(pk=import_batch.pk).update(last_clickhoused=now())
        return out
    elif sync_log.state == ImportBatchSyncLog.STATE_DELETE:
        # the import batch was already deleted, so we cannot do anything and just leave it
        # to be picked up by celery cleanup task
        logger.warning("Import batch %s was already deleted", import_batch.pk)
        return 0
    else:
        raise ValueError(f"Unhandled state {sync_log.state}")


@needs_clickhouse_sync
@atomic()
def sync_import_batch_interest_with_clickhouse(import_batch: ImportBatch, batch_size=10_000) -> int:
    try:
        sync_log = ImportBatchSyncLog.objects.select_for_update().get(
            import_batch_id=import_batch.pk
        )
    except ImportBatchSyncLog.DoesNotExist:
        # the sync log was deleted before we got the lock, nothing to do anymore
        return 0
    if sync_log.state == ImportBatchSyncLog.STATE_SYNC:
        # sync was not done yet - we can do that and it will sync the interest as well
        return sync_import_batch_with_clickhouse(import_batch, batch_size=batch_size)
    elif sync_log.state in (
        ImportBatchSyncLog.STATE_NO_CHANGE,
        ImportBatchSyncLog.STATE_SYNC_INTEREST,
    ):
        # the import has data synced, but no interest, we can process it as usual
        out = 0
        try:
            out = AccessLogCube.sync_import_batch_interest_with_cube(
                ch_backend, import_batch, batch_size=batch_size
            )
        except Exception as exc:
            # we need to keep the exception in a different variable as exc will get out of scope
            # for the on_commit error function
            e = exc
            sync_log.state = ImportBatchSyncLog.STATE_SYNC_INTEREST
            sync_log.save()

            def error():
                raise e

            on_commit(error)
        else:
            sync_log.state = ImportBatchSyncLog.STATE_NO_CHANGE
            sync_log.save()
            ImportBatch.objects.filter(pk=import_batch.pk).update(last_clickhoused=now())
        return out
    elif sync_log.state == ImportBatchSyncLog.STATE_DELETE:
        # the import batch should be deleted, let's get out of here, we do not need to sync
        return 0
    else:
        raise ValueError(f"Unhandled state {sync_log.state}")


@needs_clickhouse_sync
def sync_accesslogs_with_clickhouse_superfast(
    batch_size=100_000, ignore_timestamps=False, ib_ids: Optional[Iterable[int]] = None
) -> int:
    """
    Does sync by large batches of accesslogs which are sorted by import batch, but accesslogs
    for one import batch may be split into more 'sync batches'.

    Has longer start because it requests the accesslogs sorted by import batch, but then is
    very fast as it does not have to make a query for each import batch.
    """
    total = 0
    to_write = []
    import_batch_ids = set()
    ib_qs = None
    if not ignore_timestamps:
        ib_qs = ImportBatch.objects.filter(
            Q(last_clickhoused__isnull=True) | Q(last_clickhoused__lt=F("last_updated"))
        )
    if ib_ids is not None:
        if ib_qs is None:
            ib_qs = ImportBatch.objects.filter(pk__in=ib_ids)
        else:
            ib_qs = ib_qs.filter(pk__in=ib_ids)
    al_qs = AccessLog.objects.filter(report_type__materialization_spec__isnull=True)
    if ib_qs is not None:
        al_qs = al_qs.filter(import_batch__in=ib_qs)

    al_count = al_qs.count()
    logger.debug("Total ALs to sync: %s", f"{al_count:_}")
    start = time.monotonic()

    for al in al_qs.order_by("import_batch_id").values().iterator():
        to_write.append(AccessLogCube.translate_accesslog_dict_to_cube(al))
        import_batch_ids.add(al["import_batch_id"])
        if len(to_write) >= batch_size:
            ch_backend.store_records(AccessLogCube, to_write)
            total += len(to_write)
            to_write = []
            updated = ImportBatch.objects.filter(pk__in=import_batch_ids).update(
                last_clickhoused=now()
            )
            logger.debug(
                "Synced with ClickHouse: %s records (%.2f %%), ETA: %s, %d import batches",
                f"{total:_}",
                100 * total / al_count,
                timedelta(seconds=(time.monotonic() - start) / total * (al_count - total)),
                updated,
            )
            import_batch_ids = set()
    if to_write:
        ch_backend.store_records(AccessLogCube, to_write)
        ImportBatch.objects.filter(pk__in=import_batch_ids).update(last_clickhoused=now())
    return total + len(to_write)


@needs_clickhouse_sync
@atomic()
def delete_import_batch_from_clickhouse(import_batch_id: int):
    try:
        sync_log = ImportBatchSyncLog.objects.select_for_update().get(
            import_batch_id=import_batch_id
        )
    except ImportBatchSyncLog.DoesNotExist:
        # the sync log was deleted before we got the lock, nothing to do anymore
        return
    # in delete, we do not care about the state of the ImportBatchSyncLog as at this point
    # the ImportBatch has been deleted from postgres and the only thing we can do is to perform
    # the removal of data in clickhouse as well
    try:
        AccessLogCube.delete_import_batch(ch_backend, import_batch_id)
    except Exception as exc:
        # we need to keep the exception in a different variable as exc will get out of scope
        # for the on_commit error function
        e = exc
        sync_log.state = ImportBatchSyncLog.STATE_DELETE
        sync_log.save()

        def error():
            raise e

        on_commit(error)
    else:
        # delete the sync log - it is not of any use anymore
        # Update last_clickhoused in order to reflect that data in CH
        # were deleted
        ImportBatch.objects.filter(pk=sync_log.import_batch_id).update(last_clickhoused=now())
        sync_log.delete()


@needs_clickhouse_sync
@atomic()
def resync_import_batch_with_clickhouse(import_batch: ImportBatch):
    """
    To be used after the content of an import batch has changed in the database, and it needs
    to be re-synced with clickhouse.
    This involves deleting the whole import batch from CH and resyncing it, so use it sparingly
    """
    try:
        sync_log = ImportBatchSyncLog.objects.select_for_update().get(
            import_batch_id=import_batch.pk
        )
    except ImportBatchSyncLog.DoesNotExist:
        # the sync log was deleted before we got the lock, nothing to do anymore
        return
    # in resync mode, we do not care about the state of the ImportBatchSyncLog
    # because this overrides everything as it does both delete and sync
    try:
        AccessLogCube.delete_import_batch(ch_backend, import_batch.pk)
    except Exception as exc:
        # we need to keep the exception in a different variable as exc will get out of scope
        # for the on_commit error function
        e = exc
        sync_log.state = ImportBatchSyncLog.STATE_RESYNC
        sync_log.save()

        def error():
            raise e

        on_commit(error)
    else:
        sync_log.state = ImportBatchSyncLog.STATE_SYNC
        sync_log.save()

        def do_sync():
            sync_import_batch_with_clickhouse(import_batch)

        on_commit(do_sync)


@needs_clickhouse_sync
def process_one_import_batch_sync_log(import_batch_id):
    try:
        # we do not .select_for_update as this is done in the functions called from here
        sync_log = ImportBatchSyncLog.objects.get(pk=import_batch_id)
    except ImportBatchSyncLog.DoesNotExist:
        # it is possible that the sync_log does not exist anymore
        return
    if sync_log.state == ImportBatchSyncLog.STATE_NO_CHANGE:
        # nothing to do - maybe the sync log was processed before we got the lock
        return
    elif sync_log.state == ImportBatchSyncLog.STATE_SYNC:
        ib = ImportBatch.objects.get(pk=sync_log.import_batch_id)
        sync_import_batch_with_clickhouse(ib)
    elif sync_log.state == ImportBatchSyncLog.STATE_SYNC_INTEREST:
        ib = ImportBatch.objects.get(pk=sync_log.import_batch_id)
        sync_import_batch_interest_with_clickhouse(ib)
    elif sync_log.state == ImportBatchSyncLog.STATE_DELETE:
        delete_import_batch_from_clickhouse(sync_log.import_batch_id)
    elif sync_log.state == ImportBatchSyncLog.STATE_RESYNC:
        ib = ImportBatch.objects.get(pk=sync_log.import_batch_id)
        resync_import_batch_with_clickhouse(ib)
    else:
        raise ValueError(f'ImportBatchSyncLog.state has unknown value "{sync_log.state}"')


@needs_clickhouse_sync
def delete_interest_from_import_batches(interest_rt: ReportType, ib_ids: [int]):
    ch_backend.delete_records(
        AccessLogCube.query().filter(report_type_id=interest_rt.pk, import_batch_id__in=ib_ids)
    )


@dataclass
class ComparisonResult:
    stats: Dict[str, int] = field(default_factory=Counter)
    import_batches_to_resync: Set[int] = field(default_factory=set)
    import_batches_to_delete: Set[int] = field(default_factory=set)
    log: List[str] = field(default_factory=list)

    def is_ok(self):
        return not any(key for key in self.stats.keys() if key != "ok")

    def __str__(self):
        return (
            f"ComparisonResult(ibs_to_resync={len(self.import_batches_to_resync)}, "
            f"ibs_to_delete={len(self.import_batches_to_delete)}, stats={self.stats})"
        )


@needs_clickhouse_sync
def compare_db_with_clickhouse() -> ComparisonResult:
    result = ComparisonResult()
    in_db = (
        AccessLog.objects.values("import_batch_id", "metric_id")
        .filter(report_type__materialization_spec__isnull=True)
        .order_by("import_batch_id", "metric_id")
        .annotate(score=Sum("value"))
        .iterator()
    )
    in_ch = ch_backend.get_records(
        AccessLogCube.query()
        .group_by("import_batch_id", "metric_id")
        .order_by("import_batch_id", "metric_id")
        .aggregate(score=HSum("value"))
    )

    ch_rec = next(in_ch, None)
    db_rec = next(in_db, None)
    while db_rec:
        db_ib_id = db_rec["import_batch_id"]
        db_m_id = db_rec["metric_id"]
        db_score = db_rec["score"]
        if ch_rec and (db_ib_id, db_m_id) == (ch_rec.import_batch_id, ch_rec.metric_id):
            # we are on the same record
            if db_score != ch_rec.score:
                result.log.append(f"!! {db_ib_id}, {db_m_id}: DB: {db_score}, CH: {ch_rec.score}")
                result.stats["value mismatch"] += 1
                result.import_batches_to_resync.add(db_ib_id)
            else:
                result.stats["ok"] += 1
            ch_rec = next(in_ch, None)
            db_rec = next(in_db, None)
        elif ch_rec and (db_ib_id, db_m_id) > (ch_rec.import_batch_id, ch_rec.metric_id):
            # this record is only in CH
            while ch_rec and (db_ib_id, db_m_id) > (ch_rec.import_batch_id, ch_rec.metric_id):
                result.log.append(
                    f"CH {ch_rec.import_batch_id}, {ch_rec.metric_id}: {ch_rec.score}"
                )
                result.stats["ch extra"] += 1
                result.import_batches_to_delete.add(ch_rec.import_batch_id)
                ch_rec = next(in_ch, None)
        else:
            # this record is only in DB
            result.log.append(f"DB {db_ib_id}, {db_m_id}: {db_score}")
            result.stats["db extra"] += 1
            result.import_batches_to_resync.add(db_ib_id)
            db_rec = next(in_db, None)
    # we might have some records left in CH
    # if ch was exhausted, ch_rec should be None, if not, we have to add the rest
    all_in_ch = chain([ch_rec], in_ch) if ch_rec else in_ch
    for ch_rec in all_in_ch:
        result.log.append(f"CH {ch_rec.import_batch_id}, {ch_rec.metric_id}: {ch_rec.score}")
        result.stats["ch extra"] += 1
        result.import_batches_to_delete.add(ch_rec.import_batch_id)
    return result


@needs_clickhouse_sync
def compare_titles_with_clickhouse(import_batch_id: Optional[int] = None) -> ComparisonResult:
    """
    It seems that when we merge titles, it sometimes does not make the necessary changes in
    clickhouse. So here we try to find titles which are mentioned in clickhouse but not in db.
    We use the fact that titles after merging are removed, so we can just check if the title
    exists in the titles table - we do not need to involve the access_log table.
    :param import_batch_id: limit the search to one import batch if its id is specified
    :return:
    """
    result = ComparisonResult()
    fltr = {"import_batch_id": import_batch_id} if import_batch_id else {}
    in_ch = {
        rec.target_id
        for rec in ch_backend.get_records(
            AccessLogCube.query()
            .filter(target_id__not_in=[0], **fltr)
            .group_by("target_id")
            .order_by("target_id")
        )
    }
    logger.info("Titles in ch: %d", len(in_ch))
    i = 0
    # in order not to create second large set, we simply discard titles from the
    # set of all titles in the db. This is slightly slower, but saves some memory
    for title_id in Title.objects.values_list("id", flat=True).iterator():
        i += 1
        in_ch.discard(title_id)
    logger.info("Titles in db: %d", i)
    if in_ch:
        logger.warning("Found %d titles in clickhouse but not in db", len(in_ch))
        logger.warning("First 10 title ids: %s", list(in_ch)[:10])
        result.log.append(f"Found {len(in_ch)} titles in clickhouse but not in db")
        result.stats["extra titles"] += len(in_ch)
        ib_ids = {
            rec.import_batch_id
            for rec in ch_backend.get_records(
                AccessLogCube.query().filter(target_id__in=list(in_ch)).group_by("import_batch_id")
            )
        }
        # recheck the ids against the db
        result.import_batches_to_resync = set(
            ImportBatch.objects.filter(pk__in=ib_ids).values_list("pk", flat=True)
        )
        # the remaining import batches do not exist anymore, so we can delete them
        result.import_batches_to_delete = ib_ids - result.import_batches_to_resync
    return result


@needs_clickhouse_sync
def deal_with_comparison_results(results: ComparisonResult, delete_batch_size=1_000):
    iterator = iter(results.import_batches_to_resync)
    while ib_batch := ImportBatch.objects.filter(pk__in=list(islice(iterator, 100))):
        # batching IBs into batches seems to be a bit faster (like 20%) than processing them
        # one by one
        with atomic():
            for ib in ib_batch:
                logger.debug("Resyncing #%s", ib.pk)
                resync_import_batch_with_clickhouse(ib)
    iterator = iter(results.import_batches_to_delete)
    while batch := list(islice(iterator, delete_batch_size)):
        logger.debug("Deleting batch %s", batch)
        ch_backend.delete_records(AccessLogCube.query().filter(import_batch_id__in=list(batch)))


@needs_clickhouse_sync
def create_accesslog_zero_fill_view():
    """Ensure the AccessLogCube zero-fill materialized view exists.

    - Skips if ClickHouse sync is disabled in settings.
    - Checks for existence of the materialized view first and logs an
      appropriate message.
    - Creates the view if missing.

    Can be called both from Django app startup (AppConfig.ready) and from
    test fixtures after ClickHouse storage is initialized.
    """
    table_name = ch_backend.cube_to_table_name(AccessLogCube)

    create_query = f"""
    CREATE MATERIALIZED VIEW IF NOT EXISTS {ZERO_FILL_VIEW_NAME}
    REFRESH EVERY 30 MINUTE
    ENGINE = ReplacingMergeTree
    ORDER BY (date, platform_id, organization_id, report_type_id, metric_id)
    SETTINGS allow_nullable_key = 1
    POPULATE AS
    WITH
        -- derive full month range from data
        (SELECT toStartOfMonth(min(date)) FROM {table_name}) AS first_month,
        (SELECT toStartOfMonth(max(date)) FROM {table_name}) AS last_month_start,
        dateDiff('month', first_month, last_month_start) + 1 AS months_count,

        -- generate month starts across full range (oldest -> newest)
        months_data AS (
            SELECT arrayJoin(
                arrayMap(i -> addMonths(first_month, i), range(months_count))
            ) AS date
        ),

        -- distinct platform, organization, report_type, metric combinations
        combo_table AS (
            SELECT DISTINCT
                platform_id,
                organization_id,
                report_type_id,
                metric_id
            FROM {table_name}
        ),

        -- pre-aggregate sums per month + (platform, organization, report_type, metric)
        agg_table AS (
            SELECT
                toStartOfMonth(date) AS date,
                platform_id,
                organization_id,
                report_type_id,
                metric_id,
                SUM(value) AS total_value
            FROM {table_name}
            GROUP BY date, platform_id, organization_id, report_type_id, metric_id
        ),

        -- all month x (platform, organization, report_type, metric) pairs
        months_combos AS (
            SELECT
                m.date,
                d.platform_id,
                d.organization_id,
                d.report_type_id,
                d.metric_id
            FROM months_data AS m
            CROSS JOIN combo_table AS d
        )

    -- final join: will produce NULL total_value when the pair has no data
    SELECT
        md.date,
        md.platform_id,
        md.organization_id,
        md.report_type_id,
        md.metric_id,
        if(
        isNull(a.total_value)
        AND dictHas(
            'import_batch_rev',
            tuple(
            toString(md.report_type_id), /* todo make the keys not strings*/
            toString(md.organization_id),
            toString(md.platform_id),
            toDate(md.date)
            )
        ) = 1,
        0,
        a.total_value
        ) AS value

    FROM months_combos AS md
    LEFT JOIN agg_table AS a
        ON a.date = md.date
    AND a.platform_id = md.platform_id
    AND a.organization_id = md.organization_id
    AND a.report_type_id = md.report_type_id
    AND a.metric_id = md.metric_id
    SETTINGS join_use_nulls = 1;
    """

    try:
        with ch_backend.pool.get_client() as client:
            exists = bool(client.execute(f"EXISTS TABLE {ZERO_FILL_VIEW_NAME}")[0][0])
            if exists:
                logger.info("%s already present", ZERO_FILL_VIEW_NAME)
                return

            client.execute(create_query)
            logger.info("%s created", ZERO_FILL_VIEW_NAME)
    except Exception as e:
        logger.error("Could not create %s: %s", ZERO_FILL_VIEW_NAME, e, exc_info=True)
        raise


@needs_clickhouse_sync
def force_refresh_accesslog_zero_fill_view():
    with ch_backend.pool.get_client() as client:
        client.execute(f"SYSTEM REFRESH VIEW {ZERO_FILL_VIEW_NAME}")
        # wait for the view to be refreshed
        client.execute(f"SYSTEM WAIT VIEW {ZERO_FILL_VIEW_NAME}")


@needs_clickhouse_sync
def drop_accesslog_zero_fill_view():
    with ch_backend.pool.get_client() as client:
        client.execute(f"DROP VIEW IF EXISTS {ZERO_FILL_VIEW_NAME}")
