import logging
from collections import defaultdict

import celery
import reversion
from core.context_managers import close_db_connection, logged_task
from core.logic.error_reporting import email_if_fails
from core.models import User
from django.db import DatabaseError, transaction
from django.db.utils import InternalError
from organizations.models import Organization, UserOrganization
from scheduler.models import Scheduler

from sushi.logic.cleanup import delete_fetchattempts_and_related_importbatches
from sushi.logic.email import send_grouped_harvest_reports, send_harvest_reports
from sushi.logic.harvest_reports import make_harvest_reports
from sushi.models import (
    DeleteCredentials,
    SushiCredentials,
    SushiCredentialsImportFile,
    SushiCredentialsImportFileState,
    SushiFetchAttempt,
)

logger = logging.getLogger(__name__)


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def send_harvesting_report_task(user_id: int, organization_id: int):
    if user := User.objects.filter(pk=user_id, is_active=True).first():
        if organization := Organization.objects.filter(pk=organization_id).first():
            harvest_reports = make_harvest_reports([organization])
            send_harvest_reports(user, harvest_reports)


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def send_harvesting_reports_task():
    u2os = UserOrganization.objects.filter(
        is_admin=True, send_harvest_reports=True, user__is_active=True
    ).select_related("organization", "user")

    o2u_map = defaultdict(list)
    for u2o in u2os:
        o2u_map[u2o.organization_id].append(u2o.user)

    harvest_reports = {
        e.organization.pk: e
        for e in make_harvest_reports(Organization.objects.filter(pk__in=o2u_map.keys()))
    }

    for org_id, users in o2u_map.items():
        for user in users:
            harvest_report = harvest_reports[org_id]
            count = send_harvest_reports(user, [harvest_report])
            logger.info("%d harvest reports for %s were sent", count, user)


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def send_grouped_harvesting_report_task(user_id: int):
    if user := User.objects.filter(pk=user_id).first():
        harvest_reports = make_harvest_reports(user.admin_organizations())
        if not send_grouped_harvest_reports(user, harvest_reports):
            logger.warn(
                "Can't find any organization suitable to create a harvest report for user %s", user
            )


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def send_grouped_harvesting_reports_task():
    harvest_reports = make_harvest_reports(Organization.objects.all())

    for user in User.objects.filter(send_grouped_harvest_reports=True, is_active=True):
        orgs = {e.pk for e in user.admin_organizations()}
        harvest_reports_filtered = [e for e in harvest_reports if e.organization.pk in orgs]
        if send_grouped_harvest_reports(user, harvest_reports_filtered):
            logger.info("grouped harvest reports for %s was sent", user)


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def delete_credentials_task(credentials_id: int):
    try:
        with reversion.create_revision():
            with transaction.atomic():
                if credentials := SushiCredentials.objects.filter(pk=credentials_id).first():
                    if credentials.to_delete == DeleteCredentials.NO:
                        # credentials were not marked for deletion
                        # => something went wrong => aborting
                        logger.warning(
                            "Credentials '%d' are not marked to delete => aborting delete",
                            credentials.pk,
                        )
                        return

                    try:
                        if (
                            Scheduler.objects.filter(current_intention__credentials=credentials)
                            .select_for_update(nowait=True)
                            .exists()
                        ):
                            raise DatabaseError
                        # Lock all FetchAttempts as well to be sure that an attempt is not
                        # being currently (re)imported
                        SushiFetchAttempt.objects.filter(credentials=credentials).select_for_update(
                            nowait=True
                        )
                    except (Scheduler.DoesNotExist, DatabaseError):
                        # Credentials are currently processed => deletion postponed
                        # till it will be retriggered by scheduled task
                        logger.info(
                            "Deletion postponed. Credentials %s are being harvested", credentials
                        )
                        return

                    match credentials.to_delete:
                        case DeleteCredentials.WITH_DATA:
                            fetch_attempts_pks = list(
                                SushiFetchAttempt.objects.filter(
                                    credentials=credentials
                                ).values_list("pk", flat=True)
                            )
                            delete_fetchattempts_and_related_importbatches(fetch_attempts_pks)
                            credentials.delete()
                        case DeleteCredentials.WITHOUT_DATA:
                            credentials.delete()
                        case _:
                            raise AssertionError("unreachable")
                else:
                    logger.warning("Credentials %s were already deleted", credentials)

    except InternalError:
        # Check whether the credentials were not already deleted
        if SushiCredentials.objects.filter(pk=credentials_id).exists():
            logger.warning(
                "Transaction aborted. Credentials (id=%d) were already deleted.", credentials_id
            )
        else:
            logger.error(
                "Transaction aborted and credentials (id=%d) were not deleted.", credentials_id
            )
            raise


@celery.shared_task
@close_db_connection
@logged_task
@email_if_fails
def plan_to_delete_credentials_task():
    for credentials_id in SushiCredentials.objects.exclude(
        to_delete=DeleteCredentials.NO
    ).values_list("id", flat=True):
        delete_credentials_task.delay(credentials_id)


def _get_import_file_instance(
    import_file_id: int, expected_state: SushiCredentialsImportFileState
) -> SushiCredentialsImportFile:
    try:
        import_file = SushiCredentialsImportFile.objects.select_for_update(nowait=True).get(
            pk=import_file_id
        )
    except SushiCredentialsImportFile.DoesNotExist:
        logger.warning("SushiCredentialsImportFile %d not found", import_file_id)
        return
    except DatabaseError:
        logger.warning("SushiCredentialsImportFile %d is already being processed", import_file_id)
        return

    if import_file.state != expected_state:
        raise ValueError(f"Expected {expected_state} state, got {import_file.state}")

    return import_file


@celery.shared_task
@email_if_fails
def sushi_credentials_import_file_preflight_task(import_file_id: int):
    with transaction.atomic():
        import_file = _get_import_file_instance(
            import_file_id, SushiCredentialsImportFileState.PREPROCESSING
        )
        import_file.run_preflight()


@celery.shared_task
@email_if_fails
def sushi_credentials_import_file_import_task(import_file_id: int):
    with transaction.atomic():
        import_file = _get_import_file_instance(
            import_file_id, SushiCredentialsImportFileState.IMPORTING
        )
        import_file.run_import()
