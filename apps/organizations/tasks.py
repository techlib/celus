from core.task_decorators import celus_task

from organizations.logic.sync import erms_sync_organizations


@celus_task
def erms_sync_organizations_task():
    erms_sync_organizations()
