from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar, overload

import celery

from core.context_managers import close_db_connection, logged_task
from core.logic.error_reporting import email_if_fails

# to enable using the decorator as @celus_task or @celus_task(bind=True, ...)
# we need to have two overloads for the decorator
# one for the case when the decorator is used as @celus_task (function is the first argument)
# and one for the case when the decorator is used as @celus_task(bind=True, ...)
# (function is not the first argument, but is passed to the returned decorator)

P = ParamSpec("P")
R = TypeVar("R")


@overload
def celus_task(
    __fn: Callable[P, R],
    *,
    close_db: bool = True,
    logged: bool = True,
    email_on_fail: bool = True,
    **celery_task_kwargs: Any,
) -> celery.local.PromiseProxy: ...


@overload
def celus_task(
    __fn: None = None,
    *,
    close_db: bool = True,
    logged: bool = True,
    email_on_fail: bool = True,
    **celery_task_kwargs: Any,
) -> Callable[[Callable[P, R]], celery.local.PromiseProxy]: ...


def celus_task(
    __fn: Callable[P, R] | None = None,
    *,
    close_db: bool = True,
    logged: bool = True,
    email_on_fail: bool = True,
    **celery_task_kwargs: Any,
):
    """
    One-stop decorator for Celery tasks used across CELUS.

    It composes the common stack (from inner to outer):
    - `email_if_fails`
    - `logged_task`
    - `close_db_connection`
    - `celery.shared_task(...)`

    It supports being used both as `@celus_task` and `@celus_task(bind=True, ...)`.
    """

    def decorate(fn: Callable[P, R]):
        wrapped: Callable[..., Any] = fn
        if email_on_fail:
            wrapped = email_if_fails(wrapped)
        if logged:
            wrapped = logged_task(wrapped)
        if close_db:
            wrapped = close_db_connection(wrapped)
        return celery.shared_task(**celery_task_kwargs)(wrapped)

    if __fn is not None:
        return decorate(__fn)
    return decorate
