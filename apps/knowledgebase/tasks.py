import logging

import celery
from core.context_managers import close_db_connection, logged_task
from core.logic.error_reporting import email_if_fails
from core.models import DataSource
from core.tasks import async_mail_admins
from django.conf import settings
from django.db import transaction

from .logic import router_sync
from .models import (
    ImportAttempt,
    ParserDefinitionImportAttempt,
    PlatformImportAttempt,
    ReportTypeImportAttempt,
)

logger = logging.getLogger(__name__)


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_platforms_with_knowledgebase_task():
    sources = list(DataSource.objects.filter(type=DataSource.TYPE_KNOWLEDGEBASE))
    for source in sources:
        attempt = PlatformImportAttempt.objects.create(
            kind=PlatformImportAttempt.KIND_PLATFORM, source=source
        )
        attempt.perform()

        if attempt.error:
            async_mail_admins.delay(
                f"Failed to sync platforms with {attempt.source}", f"{attempt.error}"
            )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def update_platforms(attempt_id: int):
    attempt = PlatformImportAttempt.objects.get(pk=attempt_id)

    if attempt.kind != ImportAttempt.KIND_PLATFORM:
        raise ValueError(f"Wrong kind {attempt.kind} expected {ImportAttempt.KIND_PLATFORM}")

    attempt.perform()

    if attempt.error:
        async_mail_admins.delay(
            f"Failed to sync platforms with {attempt.source}", f"{attempt.error}"
        )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_report_types_with_knowledgebase_task():
    sources = list(DataSource.objects.filter(type=DataSource.TYPE_KNOWLEDGEBASE))
    for source in sources:
        attempt = ReportTypeImportAttempt.objects.create(
            kind=ReportTypeImportAttempt.KIND_REPORT_TYPE, source=source
        )
        attempt.perform()

        if attempt.error:
            async_mail_admins.delay(
                f"Failed to sync report types with {attempt.source}", f"{attempt.error}"
            )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def update_report_types(attempt_id: int):
    attempt = ReportTypeImportAttempt.objects.get(pk=attempt_id)

    if attempt.kind != ImportAttempt.KIND_REPORT_TYPE:
        raise ValueError(f"Wrong kind {attempt.kind} expected {ImportAttempt.KIND_REPORT_TYPE}")

    attempt.perform()

    if attempt.error:
        async_mail_admins.delay(
            f"Failed to sync report types with {attempt.source}", f"{attempt.error}"
        )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def update_parser_definitions(attempt_id: int):
    attempt = ParserDefinitionImportAttempt.objects.get(pk=attempt_id)

    if attempt.kind != ImportAttempt.KIND_PARSER_DEFINITION:
        raise ValueError(
            f"Wrong kind {attempt.kind} expected {ImportAttempt.KIND_PARSER_DEFINITION}"
        )

    attempt.perform()

    if attempt.error:
        async_mail_admins.delay(
            f"Failed to sync parser definitions with {attempt.source}", f"{attempt.error}"
        )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_parser_definitions_with_knowledgebase_task():
    sources = list(DataSource.objects.filter(type=DataSource.TYPE_KNOWLEDGEBASE))
    for source in sources:
        attempt = ParserDefinitionImportAttempt.objects.create(
            kind=ParserDefinitionImportAttempt.KIND_PARSER_DEFINITION, source=source
        )
        attempt.perform()

        if attempt.error:
            async_mail_admins.delay(
                f"Failed to sync parser definitions with {attempt.source}", f"{attempt.error}"
            )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_all_with_knowledgebase_task():
    with transaction.atomic():
        sync_platforms_with_knowledgebase_task()
        sync_report_types_with_knowledgebase_task()
        sync_parser_definitions_with_knowledgebase_task()


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_key_prefixes_with_knowledgebase_task(data_source_id: int, attempt_number: int):
    with transaction.atomic():
        data_source = DataSource.objects.select_for_update().get(pk=data_source_id)
        attempt_number += 1
        if res := router_sync.sync_key_prefix(data_source):
            # Warn on skipped
            if skipped := res.get("skipped", None):
                logger.warning("Some prefixes were owned by other server(s) - %s", skipped)
                async_mail_admins.delay(
                    "Multiple celus servers are sharing router prefixes",
                    f"Shared prefixes: {skipped}",
                )
        else:
            if attempt_number > settings.SYNC_ROUTERS_ERROR_LIMIT:
                logger.error("Syncing routes failed %d times: terminating", attempt_number)
                async_mail_admins.delay(
                    "Failed to sync router prefixes",
                    f"{attempt_number} unsucessful attempts were made.\n\n"
                    "Please check the sync manually.",
                )
            else:
                logger.warning("Syncing routes failed %d times: planning retry", attempt_number)
                sync_key_prefixes_with_knowledgebase_task.apply_async(
                    args=(data_source_id, attempt_number), countdown=5 * 60
                )  # retry in 5 mins


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def sync_key_prefixes_with_all_knowledgebases_task():
    with transaction.atomic():
        for data_source in DataSource.objects.filter(
            type=DataSource.TYPE_KNOWLEDGEBASE
        ).select_for_update(skip_locked=True):
            sync_key_prefixes_with_knowledgebase_task.delay(data_source.pk, 0)
