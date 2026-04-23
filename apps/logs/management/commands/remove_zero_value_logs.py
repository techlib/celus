import logging
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.transaction import atomic
from reversion.revisions import transaction

from logs.cubes import AccessLogCube, ch_backend
from logs.models import AccessLog, ImportBatch

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Remove logs with zero usage"

    def add_arguments(self, parser):
        parser.add_argument("--do-it", dest="doit", action="store_true")
        parser.add_argument("-s", "--stats", dest="stats", action="store_true")

    @atomic
    def handle(self, *args, **options):
        if not options["doit"]:
            count = AccessLog.objects.filter(value=0).count()
            logger.info("Found %d logs with zero usage", count)

        if options["stats"]:
            import_batch_ids = (
                AccessLog.objects.filter(value=0, report_type__materialization_spec__isnull=True)
                .values_list("import_batch_id", flat=True)
                .distinct()
            )
            fa_stats = Counter()
            rt_stats = Counter()
            platform_stats = Counter()
            for import_batch in ImportBatch.objects.filter(pk__in=import_batch_ids).select_related(
                "sushifetchattempt", "report_type"
            ):
                if hasattr(import_batch, "sushifetchattempt"):
                    fa_stats["has_fetch_attempt"] += 1
                else:
                    fa_stats["no_fetch_attempt"] += 1
                rt_stats[import_batch.report_type.short_name] += 1
                platform_stats[import_batch.platform.name] += 1
            logger.info("Fetch attempt IB-level stats: %s", fa_stats)
            logger.info("Report type IB-level stats: %s", rt_stats)
            logger.info("Platform IB-level stats: %s", platform_stats)

        # prepare list of import batches with zero records
        import_batch_ids = list(
            AccessLog.objects.filter(value=0, report_type__materialization_spec__isnull=True)
            .values_list("import_batch_id", flat=True)
            .distinct()
        )
        # delete the data
        count, _detail = AccessLog.objects.filter(value=0).delete(i_know_what_i_am_doing=True)
        # update record count for import batches
        ib_count = 0
        for batch in ImportBatch.objects.filter(pk__in=import_batch_ids).only(
            "id", "record_count", "report_type_id"
        ):
            al_count = AccessLog.objects.filter(
                import_batch_id=batch.id, report_type_id=batch.report_type_id
            ).count()
            batch.record_count = al_count
            batch.save(update_fields=["record_count"])
            ib_count += 1
        logger.info("Updated record count for %d import batches", ib_count)

        def oncommit():
            if settings.CLICKHOUSE_SYNC_ACTIVE:
                with ch_backend.pool.get_client() as client:
                    client.execute(
                        f"DELETE FROM {ch_backend.cube_to_table_name(AccessLogCube)} "
                        "WHERE value = 0"
                    )
                    logger.info("Deleted logs with zero usage from Clickhouse")

        transaction.on_commit(oncommit)
        logger.info("Committed deletion of %d logs with zero usage", count)

        if not options["doit"]:
            raise CommandError("Preventing DB commit, use --do-it to really do it ;)")
