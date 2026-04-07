import datetime
import logging
import secrets
import traceback
from enum import StrEnum
from io import StringIO
from typing import TYPE_CHECKING, Optional

from core.models import CreatedUpdatedMixin
from django.conf import settings
from django.core.cache import cache
from django.db import models, transaction
from django.db.models import Exists, Max, OuterRef, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from logs.logic.export_analytical.exports.generic import AnalyticalExportBackend
from logs.logic.export_analytical.exports.hcube import sanitize_identifier
from logs.models import ImportBatch, ReportType
from sushi.models import CounterReportType, CounterVersionChoices
from tags.models import AccessibleBy, OrganizationTag, PlatformTag, Tag, TitleTag

from ch_export.cubes import (
    OrganizationTagCube,
    PlatformTagCube,
    TitleTagCube,
    create_ch_merged_table,
)
from ch_export.helpers import SmarterStringIO

if TYPE_CHECKING:
    from logs.logic.export_analytical.exports.hcube import HCubeExport

logger = logging.getLogger(__name__)


class MergableRTS(StrEnum):
    TR = "TR"
    DR = "DR"
    PR = "PR"
    IR_M1 = "IR_M1"

    @classmethod
    def view_fields(self, rt1, rt2):
        def fields(rt):
            aeb = AnalyticalExportBackend(report_type=rt)
            return [sanitize_identifier(e) for e in aeb.cols.values()]

        fields1 = fields(rt1)
        fields2 = set(fields(rt2))
        return [e for e in fields1 if e in fields2]

    @classmethod
    def mergable_reports(cls) -> list[tuple[CounterReportType, CounterReportType]]:
        """Returns reports which can be merged.

        returns: list of tuples [(primary, secondary)] - [(TR-51, TR-5), ...]
        """
        res = []
        prev = None
        for crt in CounterReportType.objects.filter(
            counter_version__in=CounterVersionChoices.c5x()
        ).order_by("code", "counter_version"):
            if prev and prev.code == crt.code and crt.code in cls:
                res.append((crt, prev))
            prev = crt
        return res


class AccessLogExport(CreatedUpdatedMixin, models.Model):
    # one org can have more credentials for different integrations
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="access_log_exports",
        help_text="When empty, it represents export for the whole consortium",
    )
    integration = models.ForeignKey(
        "core.Integration",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="access_log_exports",
    )
    enabled = models.BooleanField(default=True)
    ch_database = models.CharField(max_length=128, blank=True)
    ch_password = models.CharField(max_length=128, blank=True)

    class Meta:
        # only one export is allowed for each organization and integration
        constraints = [
            models.UniqueConstraint(
                # we coalesce null to 0, so that we can use it in the unique constraint
                Coalesce("organization", models.Value(0)),
                Coalesce("integration", models.Value(0)),
                name="unique_export_per_org_integration",
            )
        ]

    def __str__(self):
        note = f"organization = {self.organization}" if self.organization else "whole consortium"
        return f"AccessLogExport ({note})"

    def save(self, *args, **kwargs):
        from ch_export.cubes import (  # noqa - slow import
            create_ch_export_database,
            create_ch_export_user,
        )

        if not self.ch_database:
            self.ch_database = self.db_name()
            create_ch_export_database(self.ch_database)
        if not self.ch_password:
            self.ch_password = secrets.token_urlsafe(settings.CLICKHOUSE_EXPORT_PASSWORD_LENGTH)
            create_ch_export_user(self.ch_database, self.ch_database, self.ch_password)
        super().save(*args, **kwargs)

    def latest_batch(self):
        return self.accesslogexportbatch_set.order_by("-created").first()

    def db_name(self):
        from ch_export.cubes import ch_export_database_prefix  # noqa - slow import

        celus_name = ch_export_database_prefix()
        if self.organization:
            name = f"{celus_name}_{self.organization.pk}"
        else:
            name = celus_name + "_all"
        if self.integration:
            name += f"_{self.integration.short_name}"
        return name

    def ch_backend(self):
        from ch_export.cubes import create_ch_export_backend  # noqa - slow import

        return create_ch_export_backend(self.ch_database)

    def _ensure_ch_database_and_user_exists(self):
        from ch_export.cubes import (  # noqa - slow import
            create_ch_export_database,
            create_ch_export_user,
        )

        create_ch_export_database(self.ch_database)
        create_ch_export_user(self.ch_database, self.ch_database, self.ch_password)

    def create_batch(self, start_tasks: bool = True) -> "AccessLogExportBatch":
        """
        if start_tasks is true, it will also create and start the tasks for the batch.
        """
        from ch_export.cubes import drop_obsolete_report_type_tables  # noqa - slow import

        self._ensure_ch_database_and_user_exists()
        batch = AccessLogExportBatch.objects.create(export=self)

        active_report_types = self.report_types()
        active_tables = {sanitize_identifier(rt.short_name) for rt in active_report_types}
        dropped_tables = drop_obsolete_report_type_tables(self.ch_database, active_tables)
        if dropped_tables:
            logger.info("Dropped obsolete report type tables: %s", dropped_tables)

        if start_tasks:
            from ch_export.tasks import export_to_ch_task  # local import to avoid circular import

            for report_type in active_report_types:
                task = AccessLogExportTask.objects.create(batch=batch, report_type=report_type)
                celery_task = export_to_ch_task.apply_async((task.id,), countdown=2)
                task.task_id = celery_task.id
                task.save()
        return batch

    def report_types(self):
        """
        Return all report types which are not martedialized and have data.
        We find those by looking for import batches with non-zero record count
        and include interest report type as well.
        COUNTER 5.x RTs are always exported - regardless if they have data or not
        this makes sure basic COUNTER reports always exist and may be used in views
        """
        white_listed_rt_ids = list(
            CounterReportType.objects.filter(
                counter_version__in=CounterVersionChoices.c5x()
            ).values_list("report_type_id", flat=True)
        )
        # only include import batches with non-zero record count
        ib_qs = ImportBatch.objects.filter(record_count__gt=0)
        if self.organization:
            ib_qs = ib_qs.filter(organization=self.organization)

        condition = Exists(ib_qs.filter(report_type=OuterRef("pk")))
        condition |= Q(pk__in=white_listed_rt_ids)

        # interest reporttype does not have import batches associated with it,
        # so we need to include it explicitly
        if interest_rt := ReportType.objects.get_interest_rt_no_create():
            condition |= Q(pk=interest_rt.pk)

        return ReportType.objects.exclude_materialized().filter(condition)

    @property
    def has_running_tasks(self) -> bool:
        """
        Check if any batch has tasks that are currently running (not finished).
        Uses the latest_batch status to determine this.
        """
        if latest_batch := self.latest_batch():
            return latest_batch.get_status() == "running"
        return False

    def can_start_export(self, user):
        """
        Check if the export can be started by the given user.
        Superusers can start if no task is running.
        Normal admins can start if no task is running and cooldown period has passed.
        """
        if self.has_running_tasks:
            return False

        if user.is_superuser:
            return True

        # Check cooldown period
        if not (last_batch := self.latest_batch()):
            return True  # No previous export, can start
        return (timezone.now() - last_batch.created) >= datetime.timedelta(
            hours=settings.CLICKHOUSE_EXPORT_MANUAL_COOLDOWN_HOURS
        )

    def get_next_export_available_at(self, user) -> datetime.datetime | None:
        """
        Get the datetime when the next export will be available for the given user.
        Returns None if export can be started now, or if it's a superuser with running tasks.
        """
        if self.can_start_export(user):
            return None

        if user.is_superuser and self.has_running_tasks:
            # Can't predict when task finishes
            return None

        # Normal admin: calculate based on cooldown
        if not (last_batch := self.latest_batch()):
            return None

        cooldown_hours = settings.CLICKHOUSE_EXPORT_MANUAL_COOLDOWN_HOURS
        return last_batch.created + datetime.timedelta(hours=cooldown_hours)


class AccessLogExportBatch(models.Model):
    export = models.ForeignKey(AccessLogExport, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        verbose_name_plural = "Access log export batches"

    def __str__(self):
        return f"Batch {self.created}"

    def get_status(self):
        if not self.tasks.exists():
            return "empty"

        if self.tasks.exclude(error="").exists():
            return "failed"
        elif self.tasks.filter(finished__isnull=True).exists():
            return "running"
        else:
            return "completed"

    def visibility_tag_qs(self):
        filters = Q(can_see=AccessibleBy.EVERYBODY)
        if self.export.organization:
            filters |= Q(can_see=AccessibleBy.ORG_ADMINS, owner_org=self.export.organization)
            filters |= Q(can_see=AccessibleBy.ORG_USERS, owner_org=self.export.organization)
        else:
            filters |= Q(can_see=AccessibleBy.CONS_ADMINS)
        return Tag.objects.prefetch_related("tag_class").filter(filters)

    def refresh_export_tags(self, backend=None, organization=None):
        """
        Rebuild title/organization/platform tag helper tables for this batch's export.

        Args:
            backend: Optional backend to use (defaults to export.ch_backend())
            organization: Optional organization for visibility (defaults to export.organization)
        """
        if backend is None:
            backend = self.export.ch_backend()
        if organization is None:
            organization = self.export.organization

        timestamp = timezone.now()

        tag_qs = self.visibility_tag_qs()

        # Title tags
        backend.initialize_storage(TitleTagCube)
        backend.sync_storage(TitleTagCube, drop=True)
        backend.delete_records(TitleTagCube.query())

        title_count = 0
        buf = []
        for title_id, tag_id, tag_name, tag_class_id, tag_class_name, tag_class_internal in (
            TitleTag.objects.filter(tag__in=tag_qs)
            .select_related("tag", "tag__tag_class")
            .values_list(
                "target_id",
                "tag_id",
                "tag__name",
                "tag__tag_class_id",
                "tag__tag_class__name",
                "tag__tag_class__internal",
            )
            .iterator()
        ):
            buf.append(
                dict(
                    title_id=title_id,
                    tag_id=tag_id,
                    tag__name=tag_name,
                    tag_class_id=tag_class_id,
                    tag_class__name=tag_class_name,
                    internal=tag_class_internal,
                    last_update=timestamp,
                )
            )
            title_count += 1

            if len(buf) >= 10000:
                backend.store_records(TitleTagCube, buf, dict_records=True, skip_cleanup=True)
                buf = []

        if buf:  # Flush the remainder
            backend.store_records(TitleTagCube, buf, dict_records=True, skip_cleanup=True)

        # Organization tags - only for consortium exports
        org_count = 0
        if organization is None:  # only for consortium exports
            backend.initialize_storage(OrganizationTagCube)
            backend.sync_storage(OrganizationTagCube, drop=True)
            backend.delete_records(OrganizationTagCube.query())

            buf = []
            for org_id, tag_id, tag_name, tag_class_id, tag_class_name, tag_class_internal in (
                OrganizationTag.objects.filter(tag__in=tag_qs)
                .select_related("tag", "tag__tag_class")
                .values_list(
                    "target_id",
                    "tag_id",
                    "tag__name",
                    "tag__tag_class_id",
                    "tag__tag_class__name",
                    "tag__tag_class__internal",
                )
                .iterator()
            ):
                buf.append(
                    dict(
                        organization_id=org_id,
                        tag_id=tag_id,
                        tag__name=tag_name,
                        tag_class_id=tag_class_id,
                        tag_class__name=tag_class_name,
                        internal=tag_class_internal,
                        last_update=timestamp,
                    )
                )
                org_count += 1

                if len(buf) >= 10000:
                    backend.store_records(
                        OrganizationTagCube, buf, dict_records=True, skip_cleanup=True
                    )
                    buf = []

            if buf:  # Flush the remainder
                backend.store_records(
                    OrganizationTagCube, buf, dict_records=True, skip_cleanup=True
                )

        # Platform tags
        platform_count = 0
        backend.initialize_storage(PlatformTagCube)
        backend.sync_storage(PlatformTagCube, drop=True)
        backend.delete_records(PlatformTagCube.query())

        buf = []
        for platform_id, tag_id, tag_name, tag_class_id, tag_class_name, tag_class_internal in (
            PlatformTag.objects.filter(tag__in=tag_qs)
            .select_related("tag", "tag__tag_class")
            .values_list(
                "target_id",
                "tag_id",
                "tag__name",
                "tag__tag_class_id",
                "tag__tag_class__name",
                "tag__tag_class__internal",
            )
            .iterator()
        ):
            buf.append(
                dict(
                    platform_id=platform_id,
                    tag_id=tag_id,
                    tag__name=tag_name,
                    tag_class_id=tag_class_id,
                    tag_class__name=tag_class_name,
                    internal=tag_class_internal,
                    last_update=timestamp,
                )
            )
            platform_count += 1

            if len(buf) >= 10000:
                backend.store_records(PlatformTagCube, buf, dict_records=True, skip_cleanup=True)
                buf = []

        if buf:  # Flush the remainder
            backend.store_records(PlatformTagCube, buf, dict_records=True, skip_cleanup=True)

        return {"title_rows": title_count, "org_rows": org_count, "platform_rows": platform_count}


class AccessLogExportTask(models.Model):
    batch = models.ForeignKey(AccessLogExportBatch, on_delete=models.CASCADE, related_name="tasks")
    report_type = models.ForeignKey("logs.ReportType", on_delete=models.CASCADE)
    task_id = models.CharField(max_length=128, blank=True)

    created = models.DateTimeField(auto_now_add=True)
    started = models.DateTimeField(null=True, blank=True)
    finished = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)
    stats = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            # task_id is unique if it is not empty
            models.UniqueConstraint(
                fields=["task_id"], condition=~models.Q(task_id=""), name="unique_task_id"
            )
        ]

    def export_to_ch(self):
        from logs.logic.export_analytical.exports.hcube import sanitize_identifier  # noqa - slow import

        with transaction.atomic():
            AccessLogExportTask.objects.filter(pk=self.pk).select_for_update().get()  # lock self
            self.refresh_from_db()
            if self.started is not None:
                return  # already started
            self.started = timezone.now()
            self.save()
        stream = SmarterStringIO()
        try:
            exp = self.create_exporter(stream)
            exp.export(progress_monitor=self._progress)
            self.stats = exp.stats
        except Exception:
            self.error = traceback.format_exc() + "\n\n= Log follows:\n" + stream.getvalue()
            self.save()
            raise
        finally:
            self.finished = timezone.now()
            self.save()
            # If all tasks in the batch finished, create merged views
            # and trigger tag refresh
            if not self.batch.tasks.filter(finished__isnull=True).exists():
                from .tasks import refresh_export_tags_task

                refresh_export_tags_task.apply_async((self.batch.pk,), countdown=2)

                for primary, secondary in MergableRTS.mergable_reports():
                    code = primary.code
                    primary_table = sanitize_identifier(primary.report_type.short_name)
                    secondary_table = sanitize_identifier(secondary.report_type.short_name)
                    create_ch_merged_table(
                        self.batch.export.ch_database,
                        code,
                        primary_table,
                        secondary_table,
                        MergableRTS.view_fields(primary.report_type, secondary.report_type),
                    )

    def create_exporter(self, stderr_stream: Optional[StringIO] = None) -> "HCubeExport":
        from logs.logic.export_analytical import HCubeExport  # noqa - slow import
        from logs.logic.export_analytical.exports.hcube import sanitize_identifier  # noqa - slow import

        last_synced = (
            AccessLogExportTask.objects.filter(
                report_type=self.report_type, batch__export=self.batch.export
            )
            .filter(error="", finished__isnull=False)
            .aggregate(last_finished=Max("finished"))["last_finished"]
        )

        return HCubeExport(
            table=sanitize_identifier(self.report_type.short_name),
            report_type=self.report_type,
            organization=self.batch.export.organization,
            cube_backend=self.batch.export.ch_backend(),
            stderr=stderr_stream,
            last_synced=last_synced,
        )

    @property
    def cache_key(self):
        return f"ch_export_task_{self.pk}"

    @property
    def progress_current(self) -> Optional[int]:
        return cache.get(self.cache_key + "_current")

    @property
    def progress_total(self) -> Optional[int]:
        return cache.get(self.cache_key + "_total")

    @property
    def eta(self) -> Optional[datetime.timedelta]:
        current = self.progress_current
        total = self.progress_total
        if not total or not current or not self.started:
            return None
        time_since_start = timezone.now() - self.started
        time_per_row = time_since_start / current
        remaining = (total - current) * time_per_row
        return remaining

    def _progress(self, progress: int, total: int):
        cache.set(self.cache_key + "_total", total)
        cache.set(self.cache_key + "_current", progress)
