import logging
import threading
from collections import Counter
from functools import wraps

import celery
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from logs.cubes import ch_backend

logger = logging.getLogger(__name__)


def needs_clickhouse_sync(fn):
    @wraps(fn)
    def ret(*args, **kwargs):
        if settings.CLICKHOUSE_SYNC_ACTIVE:
            return fn(*args, **kwargs)
        logger.warning(
            'Function "%s" requires clickhouse but clickhouse is not active', fn.__name__
        )
        return None

    return ret


def needs_clickhouse_query(fn):
    @wraps(fn)
    def ret(*args, **kwargs):
        if settings.CLICKHOUSE_QUERY_ACTIVE:
            return fn(*args, **kwargs)
        logger.warning(
            'Function "%s" requires clickhouse but clickhouse is not active', fn.__name__
        )
        return None

    return ret


def close_db_connection(fn):
    """
    Decorator for Celery tasks that ensures the database connection is closed after
    each task finishes. This is required when using connection pooling, to return
    the connection to the pool rather than holding it open indefinitely.
    """

    @wraps(fn)
    def decorated(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            # we want to close the connection only if we are inside of a Celery task,
            # if the function was called directly, closing the connection would make the
            # connection unavailable in the caller
            # This is especially important for tests where we sometimes call task
            # functions directly for a synchronous test run
            if (
                celery.current_task
                and celery.current_task.request
                and celery.current_task.request.id
            ):
                logger.debug(
                    "Closing database connection for task %s", celery.current_task.request.id
                )
                connection.close()
            else:
                logger.warning(
                    "Probably running directly and not inside of Celery task context, "
                    "not closing connection"
                )

    return decorated


def logged_task(fn):
    """
    Decorator for Celery tasks that logs the number of queries and stores it in the cache to be
    picked up later by the logger
    """

    @wraps(fn)
    def decorated(*args, **kwargs):
        counter = Counter()

        def wrapper(execute, sql, params, many, context):
            nonlocal counter
            counter[threading.get_ident()] += 1
            return execute(sql, params, many, context)

        tid = threading.get_ident()
        start_ch_qc = (
            ch_backend._query_counts.get(tid, {}).get("AccessLogCube", 0)
            if settings.CLICKHOUSE_QUERY_ACTIVE
            else 0
        )
        with connection.execute_wrapper(wrapper):
            # here we run the actual task
            out = fn(*args, **kwargs)

            # and log the number of queries that were executed
            task_id = celery.current_task.request.id
            cache.set(f"celery_task_query_count_{task_id}", counter[tid], 60 * 60)

        end_ch_qc = (
            ch_backend._query_counts.get(tid, {}).get("AccessLogCube", 0)
            if settings.CLICKHOUSE_QUERY_ACTIVE
            else 0
        )
        cache.set(f"celery_task_ch_query_count_{task_id}", end_ch_qc - start_ch_qc, 60 * 60)
        logger.debug(
            "Executed %d django queries and %d clickhouse queries in %s",
            counter[tid],
            end_ch_qc - start_ch_qc,
            fn.__name__,
        )
        return out

    return decorated
