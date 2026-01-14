import logging
import typing
from collections import Counter
from datetime import date, datetime, timedelta
from enum import Enum, auto

from celery import states
from celus_nigiri.error_codes import ErrorCode
from core.logic.dates import month_end, month_start, this_month
from core.models import CreatedUpdatedMixin, User
from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.db import DatabaseError, IntegrityError, models, transaction
from django.db.models import Exists, F, Max, Min, OuterRef, Q
from django.db.models.constraints import CheckConstraint, UniqueConstraint
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.functional import cached_property
from django_celery_results.models import TaskResult
from events.models import Event, EventCategory, EventImportance
from logs.exceptions import DataAlreadyPresent
from logs.logic.interest.computation import sync_interest_for_import_batch
from logs.models import AccessLog, ImportBatch
from logs.tasks import import_one_sushi_attempt_task
from organizations.models import Organization
from publications.models import Platform
from sushi.models import (
    AttemptStatus,
    CounterReportsToCredentials,
    CounterReportType,
    DeleteCredentials,
    SushiCredentials,
    SushiFetchAttempt,
)

logger = logging.getLogger(__name__)


SERVICE_NOT_AVAILABLE_MAX_RETRY_TIME = timedelta(days=1)
SERVICE_BUSY_MAX_RETRY_TIME = timedelta(days=1)

# If the time between end of the harvested month and the current date is less than this
# and the status is something that may be fixed by later attempts (e.g. no data, partial data)
# we will not accept the data as definitive (and retry if this is automatic harvest)
# If the time gap is longer than this, we will accept the data as definitive
# Note: currently only used for 3040, more will come later
FIXABLE_STATUS_GRACE_PERIOD = timedelta(days=45)

# Use when plannig retries using probability
LAST_RETRY_ATTEMPT_DELAY = timedelta(days=45)


class RunResponse(Enum):
    IDLE = auto()  # no FetchIntention to be processed
    COOLDOWN = auto()  # triggered too soon (make sense to replan in celery)
    BUSY = auto()  # is currently processing a request
    PROCESSED = auto()  # FetchIntention was processed
    BROKEN = auto()  # FetchIntention credentials are broken
    DELETING = auto()  # FetchIntention credentials are being deleted


class ProcessResponse(Enum):
    SUCCESS = auto()  # Downloading was triggered
    ALREADY_PROCESSED = auto()  # FetchIntention was already processed
    BROKEN = auto()  # Credentials of FetchIntention are marked as broken
    DUPLICATE = auto()  # FetchIntention was marked as duplicate
    DELETING = auto()  # Credentials of FetchIntention are being deleted


# TODO scheduler cleanup (too many invalid urls)
class Scheduler(models.Model):
    """Represents attempt scheduling based on remote URL"""

    DEFAULT_COOLDOWN_DELAY = 1  # in seconds
    # TOO_MANY_REQUESTS_DELAY is applied when 1020 error is encountered. We get those mostly
    # from platforms on SiQ and for AIP. SiQ wants 1 second back-off, AIP wants 5 minutes.
    # We use 10 seconds as a default value for now and will try to implement some by-platform
    # configuration in the future.
    DEFAULT_TOO_MANY_REQUESTS_DELAY = 10  # in seconds
    DEFAULT_SERVICE_NOT_AVAILABLE_DELAY = 60 * 60  # in seconds
    DEFAULT_SERVICE_BUSY_DELAY = 60  # in seconds

    JOB_TIME_LIMIT = 60 * 60  # in seconds

    url = models.URLField(unique=True)
    when_ready = models.DateTimeField(default=timezone.now)

    cooldown = models.PositiveSmallIntegerField(
        default=DEFAULT_COOLDOWN_DELAY,
        help_text="Required number of seconds before between queries "
        "(to be sure that the queries are not run in parallel)",
    )
    too_many_requests_delay = models.IntegerField(default=DEFAULT_TOO_MANY_REQUESTS_DELAY)
    service_not_available_delay = models.IntegerField(default=DEFAULT_SERVICE_NOT_AVAILABLE_DELAY)
    service_busy_delay = models.IntegerField(default=DEFAULT_SERVICE_BUSY_DELAY)

    current_intention = models.OneToOneField(
        "scheduler.FetchIntention",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="current_scheduler",
    )
    current_celery_task_id = models.UUIDField(null=True, blank=True)
    current_start = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.url

    def __repr__(self):
        return f'Scheduler #{self.pk} for "{self.url}"'

    @property
    def last_time(self) -> typing.Optional[datetime]:
        intetion = (
            self.intentions.filter(when_processed__isnull=False).order_by("when_processed").last()
        )
        if not intetion:
            return None
        return intetion.when_processed

    # TODO it would be nice to display some kind of scheduler statistics

    def run_next(self, celery_task_id: typing.Optional[str] = None) -> RunResponse:
        """
        This function can take a while so it should be run only in celery.
        And should not be run within transaction.
        """
        # Locking scheduler
        with transaction.atomic():
            try:
                # lock this instance by evaluating select_for_update query
                Scheduler.objects.select_for_update(nowait=True).get(
                    pk=self.pk, current_intention__isnull=True, current_celery_task_id__isnull=True
                )
            except (Scheduler.DoesNotExist, DatabaseError):
                # Locked - currently processing data
                return RunResponse.BUSY

            # Check whether scheduler is in cooldown period
            self.refresh_from_db()
            if self.last_time:
                last_plus_cooldown = self.last_time + timedelta(seconds=self.cooldown)
                if last_plus_cooldown > timezone.now():
                    self.when_ready = last_plus_cooldown
                    self.save()
                    return RunResponse.COOLDOWN

            with transaction.atomic():
                # Takes the first intention
                intention = (
                    FetchIntention.objects.select_for_update(skip_locked=True)
                    .filter(
                        models.Q(
                            scheduler__isnull=True,
                            duplicate_of__isnull=True,
                            credentials__url=self.url,
                            credentials__broken__isnull=True,
                            credentials__to_delete=DeleteCredentials.NO,
                            when_processed__isnull=True,
                            not_before__lte=timezone.now(),
                        )
                        & models.Q(
                            models.Exists(
                                CounterReportsToCredentials.objects.filter(
                                    counter_report=models.OuterRef("counter_report"),
                                    credentials=models.OuterRef("credentials"),
                                    broken__isnull=True,
                                )
                            )
                        )
                    )
                    .order_by("-priority", "-start_date", "not_before")
                    .first()
                )

                if not intention:
                    return RunResponse.IDLE

                # Check whether scheduler is ready or has sufficient priority
                if self.when_ready <= timezone.now() or intention.priority_now:
                    # Assign intention to scheduler which will cause that the scheduler
                    # would become "locked" (unable to process other fetch intentions)
                    intention.scheduler = self
                    intention.save()
                    self.current_intention = intention
                    self.current_celery_task_id = celery_task_id
                    self.current_start = timezone.now()
                    self.save()
                else:
                    return RunResponse.IDLE

        # processing fetch intention
        with transaction.atomic(savepoint=True):
            # lock scheduler while processing the intention
            Scheduler.objects.select_for_update().get(pk=self.pk)

            # It may take so time to process the intention
            # (download the data)
            process_response = intention.process()

            # There is a slight chance that this scheduler
            # was unlocked using cron job at this point
            self.refresh_from_db()
            if str(self.current_celery_task_id) != str(celery_task_id):
                # Discard results of this run,
                # another celery task might be already running to process the intention
                logger.warning(
                    "Unlocked Scheduler's FetchIntention was finished; Performing rollback"
                )
                transaction.set_rollback(True)
                return RunResponse.PROCESSED

            # Analyze the process result
            if process_response == ProcessResponse.BROKEN:
                # Credentials are broken
                res = RunResponse.BROKEN
            elif process_response == ProcessResponse.DELETING:
                # Credentials are being deleted
                res = RunResponse.DELETING
            else:
                # Update cooldown delay - but respect a higher delay if it was set in the handler
                new_ready = intention.when_processed + timedelta(seconds=self.cooldown)
                if new_ready > self.when_ready:
                    self.when_ready = new_ready
                    logger.warning("Updating when_ready from run_next: %s", self.when_ready)
                res = RunResponse.PROCESSED

            self.unassign_intention()

        return res

    def unassign_intention(self):
        self.current_intention = None
        self.current_celery_task_id = None
        self.current_start = None
        self.save()

    @classmethod
    def unlock_stuck_schedulers(cls):
        with transaction.atomic():

            def update_intention(scheduler: "Scheduler"):
                # Remove scheduler for unprocessed intention
                # so it can be rescheduled
                if (
                    scheduler.current_intention
                    and scheduler.current_intention.when_processed is None
                ):
                    scheduler.current_intention.scheduler = None
                    # put intention back in the intention queue
                    scheduler.current_intention.not_before = max(
                        timezone.now(), scheduler.current_intention.not_before
                    )
                    scheduler.current_intention.save()

            # unlock based on celery task id
            for scheduler in cls.objects.select_for_update(skip_locked=True).filter(
                Q(current_celery_task_id__isnull=False)
            ):
                if TaskResult.objects.filter(
                    task_id__iexact=str(scheduler.current_celery_task_id),
                    status__in=states.READY_STATES,
                ).exists():
                    update_intention(scheduler)
                    scheduler.unassign_intention()
                logger.info("Scheduler %s was unlocked (task finished)", scheduler)

            # unlocked based on time
            for scheduler in cls.objects.select_for_update(skip_locked=True).filter(
                Q(current_start__lt=timezone.now() - timedelta(seconds=cls.JOB_TIME_LIMIT))
            ):
                update_intention(scheduler)
                scheduler.unassign_intention()
                logger.info("Scheduler %s was unlocked (timeout)", scheduler)


class FetchIntentionQuerySet(models.QuerySet):
    def annotate_credentials_state(self) -> models.QuerySet:
        return self.annotate(
            broken_creds=F("credentials__broken"),
            broken_mapping=models.Exists(
                CounterReportsToCredentials.objects.filter(
                    counter_report=models.OuterRef("counter_report"),
                    credentials=models.OuterRef("credentials"),
                    broken__isnull=False,
                )
            ),
            missing_mapping=~models.Exists(
                CounterReportsToCredentials.objects.filter(
                    counter_report=models.OuterRef("counter_report"),
                    credentials=models.OuterRef("credentials"),
                )
            ),
        )

    def aggregate_stats(self) -> typing.Dict[str, int]:
        attrs = ("planned", "total", "attempt_count", "finished", "working")
        if all(hasattr(self, name) for name in attrs):
            return {name: getattr(self, name) for name in attrs}

        res = self.aggregate(
            total=Coalesce(models.Count("queue_id", distinct=True), 0),
            planned=self.unprocessed_count_query(),
            attempt_count=Coalesce(models.Count("attempt__pk"), 0),
            working=models.Count(
                "pk",
                distinct=True,
                filter=(
                    models.Q(current_scheduler__isnull=False)
                    | models.Q(attempt__status=AttemptStatus.IMPORTING)
                ),
            ),
        )
        res["finished"] = res["total"] - res["planned"]

        return res

    def schedulers_to_trigger(self) -> typing.List[Scheduler]:
        ret: typing.List[Scheduler] = []
        # get unique URLs from unprocessed intentions + extract their highest priority
        url_to_priority = {
            rec["credentials__url"]: rec["max_p"]
            for rec in FetchIntention.objects.filter(
                not_before__lt=timezone.now(),
                scheduler__isnull=True,
                duplicate_of__isnull=True,
                when_processed__isnull=True,
            )
            .values("credentials__url")
            .annotate(max_p=Max("priority"))
        }
        # get schedulers for the URLs
        url_to_scheduler = {
            sch.url: sch for sch in Scheduler.objects.filter(url__in=url_to_priority.keys())
        }
        to_add = []
        for url, priority in url_to_priority.items():
            if scheduler := url_to_scheduler.get(url):
                # the scheduler is already in the database
                if (
                    scheduler.current_celery_task_id is None
                    and scheduler.current_intention is None
                    and (
                        scheduler.when_ready < timezone.now()
                        or priority >= FetchIntention.PRIORITY_NOW
                    )
                ):
                    ret.append(scheduler)
            else:
                to_add.append(Scheduler(url=url))
        if to_add:
            ret += Scheduler.objects.bulk_create(to_add)
        return ret

    def latest_intentions(self) -> models.QuerySet:
        """Only latest intentions, retried intentions are skipped"""

        return self.filter(pk=F("queue__end__pk"))

    @classmethod
    def unprocessed_count_query(cls):
        return Coalesce(
            models.Count(
                "pk",
                distinct=True,
                filter=models.Q(when_processed__isnull=True) & models.Q(duplicate_of__isnull=True)
                | (
                    # contains data which were not imported yet
                    models.Q(attempt__status=AttemptStatus.IMPORTING)
                ),
            ),
            0,
        )


class FetchIntention(models.Model):
    PRIORITY_NOW = 100
    PRIORITY_NORMAL = 50

    duplicate_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="duplicates"
    )
    previous_intention = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.SET_NULL
    )
    not_before = models.DateTimeField(help_text="Don't plan before", default=timezone.now)
    priority = models.SmallIntegerField(default=PRIORITY_NORMAL)
    credentials = models.ForeignKey(SushiCredentials, on_delete=models.CASCADE)
    counter_report = models.ForeignKey(CounterReportType, on_delete=models.CASCADE)
    scheduler = models.ForeignKey(
        Scheduler, related_name="intentions", on_delete=models.CASCADE, null=True, blank=True
    )
    start_date = models.DateField()
    end_date = models.DateField()
    when_processed = models.DateTimeField(
        help_text="When fetch intention was processed", null=True, blank=True
    )
    canceled = models.BooleanField(default=False)
    attempt = models.OneToOneField(SushiFetchAttempt, null=True, on_delete=models.SET_NULL)
    harvest = models.ForeignKey(
        "scheduler.Harvest", on_delete=models.CASCADE, related_name="intentions"
    )
    queue = models.ForeignKey(
        "scheduler.FetchIntentionQueue",
        null=True,
        blank=True,
        help_text="Identifier of retry queue",
        on_delete=models.CASCADE,
    )
    # bookkeeping
    timestamp = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)

    # Retry counters
    data_not_ready_retry = models.SmallIntegerField(default=0)
    service_not_available_retry = models.SmallIntegerField(default=0)
    service_busy_retry = models.SmallIntegerField(default=0)

    objects = FetchIntentionQuerySet.as_manager()

    class Meta:
        constraints = (
            CheckConstraint(
                condition=models.Q(start_date__lt=models.F("end_date")), name="timeline"
            ),
            UniqueConstraint(
                fields=["queue_id"],
                name="only_one_unprocessed_within_queue",
                condition=models.Q(when_processed__isnull=True),
            ),
        )

    @property
    def fetching_data(self) -> bool:
        try:
            self.current_scheduler  # noqa: B018
            return True
        except Scheduler.DoesNotExist:
            return False

    @property
    def priority_now(self) -> bool:
        return self.priority >= FetchIntention.PRIORITY_NOW

    @property
    def is_processed(self):
        return self.when_processed is not None

    @property
    def broken_credentials(self) -> bool:
        if (
            hasattr(self, "broken_creds")
            and hasattr(self, "broken_mapping")
            and hasattr(self, "missing_mapping")
        ):
            return self.broken_creds or self.broken_mapping or self.missing_mapping

        return (
            self.credentials.broken
            or not CounterReportsToCredentials.objects.filter(
                broken__isnull=True,
                credentials=self.credentials,
                counter_report=self.counter_report,
            ).exists()  # skip broken or non existing counter report to credentials mapping
        )

    def get_handler(self) -> typing.Optional[typing.Callable[[], None]]:
        attempt = self.attempt

        if not attempt:
            # Can't call handler for intentions which were e.g. canceled
            # they are finished but without an attempt
            return None

        try:
            if attempt.error_code:
                error_code = int(attempt.error_code)
            else:
                # Empty data return without an error status code
                # we'll treat this situation in the same way as
                # we treat NO_DATA_FOR_DATE_ARGS (3030) status
                if attempt.status == AttemptStatus.NO_DATA:
                    attempt.log = attempt.log + (
                        "\nEmpty data without a corresponding SUSHI exception occured"
                        "-> assuming a 3030 exception."
                    )
                    attempt.save()
                    error_code = ErrorCode.NO_DATA_FOR_DATE_ARGS
                else:
                    error_code = ""

        except ValueError:
            logger.warning("Wrong error code '%s'", attempt.error_code)
            return None

        if error_code == ErrorCode.SERVICE_NOT_AVAILABLE:
            return self.handle_service_not_available
        elif error_code in [ErrorCode.SERVICE_BUSY, ErrorCode.PREPARING_DATA]:
            return self.handle_service_busy
        elif error_code == ErrorCode.DATA_NOT_READY_FOR_DATE_ARGS:  # 3031
            return self.handle_data_not_ready
        elif error_code == ErrorCode.NO_DATA_FOR_DATE_ARGS:  # 3030
            return self.handle_no_data
        elif error_code == ErrorCode.TOO_MANY_REQUESTS:
            return self.handle_too_many_requests
        elif error_code == ErrorCode.PARTIAL_DATA_RETURNED or attempt.partial_data:
            # if there is `NO_LONGER_AVAILABLE` exception, but also data, the attempt will
            # be marked as partial_data. We want to handle this case here as well.
            return self.handle_partial_data
        elif error_code == ErrorCode.NO_LONGER_AVAILABLE:
            return self.handle_no_longer_available

        if attempt.status == AttemptStatus.DOWNLOAD_FAILED:
            return self.handle_retry_failed

        return None

    def process(self) -> ProcessResponse:
        """Should be run only from celery

        :returns: None if processed, False if credentials are broken, True on success
        """
        if not self.scheduler:
            raise ValueError("Trying to process intetion without configured scheduler")

        if self.is_processed:
            return ProcessResponse.ALREADY_PROCESSED

        if self.broken_credentials:
            return ProcessResponse.BROKEN

        if self.credentials.deleting:
            return ProcessResponse.DELETING

        if self.duplicate_of:
            return ProcessResponse.DUPLICATE

        # fetch attempt
        attempt: SushiFetchAttempt = self.credentials.fetch_report(
            self.counter_report, self.start_date, self.end_date
        )
        attempt.triggered_by = self.harvest.last_updated_by
        attempt.save()

        self.attempt = attempt
        self.when_processed = timezone.now()
        self.save()

        handler = self.get_handler()
        if handler:
            handler()

        # plan data import
        if attempt.can_import_data:
            # Mark planned fetch intention with the same requirements as
            # duplicate_of
            FetchIntention.objects.filter(
                duplicate_of__isnull=True,
                when_processed__isnull=True,
                credentials=self.credentials,
                counter_report=self.counter_report,
                start_date=self.start_date,
                end_date=self.end_date,
            ).update(duplicate_of=self)

            # Plan data synchronization
            transaction.on_commit(lambda: import_one_sushi_attempt_task.delay(attempt.pk))

        return ProcessResponse.SUCCESS

    def cancel(self) -> bool:
        with transaction.atomic():
            # lock self so the intention is not processed in a meantime
            # and refresh it from db so we are sure that it is up-to-date
            FetchIntention.objects.select_for_update().get(pk=self.pk)
            if self.is_processed:
                return False
            self.canceled = True
            self.when_processed = timezone.now()  # this will mark intention as processed
            self.save()

        return True

    @staticmethod
    def next_probability(
        start_date: typing.Union[date, str],
        platform: Platform,
        last_attempt_time: typing.Optional[datetime],
    ) -> typing.Optional[datetime]:
        """
        :returns: datetime when next attempt should be made or None
        """
        # Make sure that start_date is a date
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d")

        # Convert date => datetime otherwise the arithmetrics won't work
        now = timezone.now()
        start_date = datetime.combine(start_date, datetime.min.time(), tzinfo=now.tzinfo)

        # Harvest will start next month
        harvest_start = start_date + relativedelta(months=1)

        if result := platform.calculate_next_arrival(harvest_start, last_attempt_time or now):
            return result
        else:
            # Try to create final attempt without arrival stats
            if now < harvest_start + LAST_RETRY_ATTEMPT_DELAY:
                return harvest_start + LAST_RETRY_ATTEMPT_DELAY

        # No attempt should be created
        return None

    @staticmethod
    def next_exponential(
        retry_number: int, initial_delay: int, max_delay: typing.Optional[int] = None
    ) -> typing.Tuple[datetime, bool]:
        """Calculates next_time as expoential
        :param retry_number: number of retries
        :param initial_delay: delay interval (in seconds)
        :param max_delay: max interval (in newer interval is biger max delay is returned instead)
        :returns: (new interval and max delay was reached indicator)
        """
        now = timezone.now()
        delta = timedelta(seconds=initial_delay * 2**retry_number)
        if max_delay:
            max_delta = timedelta(seconds=max_delay)
            if max_delta > delta:
                return now + delta, False
            else:
                return now + max_delta, True
        else:
            return now + delta, False

    def _create_retry(
        self,
        not_before: datetime,
        inc_data_not_ready_retry: bool = False,
        inc_service_not_available_retry: bool = False,
        inc_service_busy_retry: bool = False,
    ) -> typing.Optional["FetchIntention"]:
        if self.broken_credentials:
            logger.warning(
                "Credentials are broken. Can't create retry for FetchIntention %s", self.pk
            )
            return

        if self.credentials.deleting:
            logger.warning(
                "Credentials are being deleted. Can't create retry for FetchIntention %s", self.pk
            )
            return

        kwargs = {
            "data_not_ready_retry": self.data_not_ready_retry
            + (1 if inc_data_not_ready_retry else 0)  # always keep data_not_ready counter
        }
        if inc_service_busy_retry:
            kwargs["service_busy_retry"] = self.service_busy_retry + 1
        if inc_service_not_available_retry:
            kwargs["service_not_available_retry"] = self.service_not_available_retry + 1

        with transaction.atomic():
            if not self.queue:
                self.queue = FetchIntentionQueue.objects.create(id=self.pk, start=self, end=self)
                self.save()

            fi = FetchIntention.objects.create(
                not_before=not_before,
                priority=self.priority,
                credentials=self.credentials,
                counter_report=self.counter_report,
                start_date=self.start_date,
                end_date=self.end_date,
                harvest=self.harvest,
                queue=self.queue,
                previous_intention=self,
                **kwargs,
            )

            # set last in queue
            fi.queue.end = fi
            fi.queue.save()

        return fi

    def handle_service_not_available(self):
        next_time, max_reached = FetchIntention.next_exponential(
            self.service_not_available_retry,
            self.scheduler.service_not_available_delay,
            SERVICE_NOT_AVAILABLE_MAX_RETRY_TIME.total_seconds(),
        )

        # update scheduler
        self.scheduler.when_ready = next_time
        self.scheduler.save()

        # prepare retry
        if retry := self._create_retry(next_time, inc_service_not_available_retry=True):
            # giving up for the next retry
            if max_reached:
                retry.cancel()
                return

    def handle_service_busy(self):
        next_time, max_reached = FetchIntention.next_exponential(
            self.service_busy_retry,
            self.scheduler.service_busy_delay,
            SERVICE_BUSY_MAX_RETRY_TIME.total_seconds(),
        )

        # update scheduler
        self.scheduler.when_ready = next_time
        self.scheduler.save()

        # prepare retry
        if retry := self._create_retry(self.scheduler.when_ready, inc_service_busy_retry=True):
            # giving up for the next retry
            if max_reached:
                retry.cancel()
                return

    def handle_data_not_ready(self, final_import_batch=False):
        if not self.credentials.is_verified:
            # credentials not verified -> terminate
            return

        is_automatic = self.harvest.is_automatic

        # Check whether not to terminate
        if not is_automatic or self.data_not_ready_retry > len(
            settings.AUTO_HARVESTING_PROBABILITIES
        ):
            if final_import_batch:
                from logs.logic.data_import import create_import_batch_or_crash  # noqa - slow import

                # giving up - last retry will be we showing empty data
                # represented by empty import batch
                try:
                    self.attempt.import_batch = create_import_batch_or_crash(
                        report_type=self.counter_report.report_type,
                        organization=self.credentials.organization,
                        platform=self.credentials.platform,
                        month=self.start_date,
                    )
                except DataAlreadyPresent as e:
                    # skip if there is already existing import batch
                    # Note that this function should not raise an exception
                    # The transaction needs to be committed otherwise
                    # the same function is going to be re-triggered in celery
                    self.attempt.clashing_import_batch = e.import_batch
                else:
                    sync_interest_for_import_batch(self.attempt.import_batch)
                self.attempt.save()
            return

        # Prepare retry
        if next_time := FetchIntention.next_probability(
            self.start_date, self.credentials.platform, self.when_processed
        ):
            self._create_retry(next_time, inc_data_not_ready_retry=True)

    def handle_no_data(self):
        """Some vendors use no_data status as data_not_ready status"""
        self.handle_data_not_ready(final_import_batch=True)

    def handle_retry_failed(self):
        """Retry failed attempts"""

        # Skip when credentials were not verified or they are marked as broken
        # or credentials are being deleted
        if (
            not self.credentials.is_verified
            or self.credentials.deleting
            or self.attempt.broken_credentials
        ):
            return

        self.handle_data_not_ready(final_import_batch=False)

    def handle_too_many_requests(self):
        # just add a constant delay set in scheduler
        self.scheduler.when_ready = timezone.now() + timedelta(
            seconds=self.scheduler.too_many_requests_delay
        )
        self.scheduler.save()

        # prepare retry
        self._create_retry(self.scheduler.when_ready)

    def handle_partial_data(self):
        """
        Handle partial data status.

        We want to ingest the data even if they are partial, but we want to schedule a retry
        for automatic harvests which would potentially replace the partial data with complete data.
        """
        # check if there is already a successful import batch
        try:
            clashing_ib = (
                ImportBatch.objects.filter(
                    date=self.start_date,
                    report_type=self.counter_report.report_type,
                    platform_id=self.credentials.platform_id,
                    organization_id=self.credentials.organization_id,
                )
                .filter(Exists(AccessLog.objects.filter(import_batch_id=OuterRef("id"))))
                .get()
            )
        except ImportBatch.DoesNotExist:
            clashing_ib = None

        if clashing_ib:
            # we already have a successful import batch, we do not want to import
            self.attempt.status = AttemptStatus.NOT_USED
            if not SushiFetchAttempt.objects.filter(
                import_batch_id=clashing_ib.pk, partial_data=True
            ).exists():
                # the existing data are not partial, so we do not want to schedule another attempt
                self.attempt.save()
                return
            else:
                self.attempt.log += (
                    "Partial data returned:\n"
                    "CELUS did not overwrite the previously imported partial data "
                    "and will retry downloading the data later to see if full data appears."
                )

        else:
            self.attempt.log += (
                "Partial data returned:\n"
                "Data will be imported, but may be overwritten in the future by full data. "
                "Download will be retried later to see if full data appears."
            )
            self.attempt.status = AttemptStatus.IMPORTING
        self.attempt.save()

        # Only automatic downloads can produce retries
        # we do not care about the credentials verification status because they obviously work
        # otherwise we would not be able to get here
        if not self.harvest.is_automatic:
            return

        # After too many retries or for data that is too old to retry - we do not want to retry
        if self.attempt.time_gap > FIXABLE_STATUS_GRACE_PERIOD:
            return

        # prepare retry
        if next_time := FetchIntention.next_probability(
            self.start_date, self.credentials.platform, self.when_processed
        ):
            self._create_retry(next_time, inc_data_not_ready_retry=True)

    def handle_no_longer_available(self):
        """
        Handle status which indicates that data are no longer avialable
        """

        # Update last_harvestable_month of related credentials
        self.credentials.update_last_harvestable_month_by_attempt(self.attempt)

        # Cancel all same intentions with lower start_dates within the same harvest
        for e in self.harvest.intentions.filter(
            start_date__lt=self.start_date,
            counter_report=self.counter_report,
            credentials=self.credentials,
            when_processed__isnull=True,
            duplicate_of__isnull=True,
        ).select_for_update(skip_locked=True):
            e.cancel()

    @property
    def platform_name(self):
        return self.credentials.platform.name

    @property
    def organization_name(self):
        return self.credentials.organization.name

    @property
    def counter_report_code(self):
        return self.counter_report.code

    @property
    def counter_report_version(self):
        return self.counter_report.counter_version


class HarvestQuerySet(models.QuerySet):
    def wipe(self):
        """Erases Harvests and all its related data

        Note that by default SET_NULL is used when FetchIntention is deleted
        So no data are deleted here.
        """
        # Remove ImportBatches -> should remove all AccessLogs
        ib_stats = ImportBatch.objects.filter(
            sushifetchattempt__fetchintention__harvest__in=self
        ).delete()
        # Remove FetchAttempts
        fa_stats = SushiFetchAttempt.objects.filter(fetchintention__harvest__in=self).delete()
        harvests_stats = self.delete()
        return {
            "import_batches_deleted": ib_stats,
            "fetch_attemtps_deleted": fa_stats,
            "harvests_deleted": harvests_stats,
        }

    def annotate_stats(self):
        return self.annotate(
            planned=models.Count(
                "intentions__pk",
                distinct=True,
                filter=(
                    (
                        models.Q(intentions__when_processed__isnull=True)
                        & models.Q(intentions__duplicate_of__isnull=True)
                    )
                    | models.Q(intentions__attempt__status=AttemptStatus.IMPORTING)
                ),
            ),
            working=models.Count(
                "intentions__pk",
                distinct=True,
                filter=(
                    models.Q(intentions__current_scheduler__isnull=False)
                    | models.Q(intentions__attempt__status=AttemptStatus.IMPORTING)
                ),
            ),
            total=models.Count("intentions__queue_id", distinct=True),
            finished=F("total") - F("planned"),
            attempt_count=Coalesce(models.Count("intentions__attempt__pk", distinct=True), 0),
        )


class FetchIntentionQueue(models.Model):
    id = models.IntegerField(primary_key=True)
    start = models.ForeignKey(
        FetchIntention, on_delete=models.SET_NULL, related_name="qstart", null=True
    )
    end = models.ForeignKey(
        FetchIntention, on_delete=models.SET_NULL, related_name="qend", null=True
    )

    def __str__(self):
        return f"Queue #{self.pk}"


class Harvest(CreatedUpdatedMixin):
    objects = HarvestQuerySet.as_manager()
    stats_attrs = ("planned", "total", "attempt_count", "finished", "working")

    def __str__(self):
        return f"Harvest #{self.pk}"

    @property
    def stats_loaded(self):
        return all(hasattr(self, name) for name in self.stats_attrs)

    def stats_load(self):
        if not self.stats_loaded:
            # query for stats
            stats = self.intentions.aggregate_stats()
            for name, value in stats.items():
                # update instance based on aggregated output

                setattr(self, name, value)

    def stats(self) -> dict:
        """Returns how many intentions are finished.
        Note that it considers re-planned intentions as one

        :returns: stats dict
        """

        # Harvest obtained via annotated query
        # No need to perform extra query
        if not self.stats_loaded:
            self.stats_load()

        return {name: getattr(self, name) for name in self.stats_attrs}

    def organizations(self) -> typing.List[Organization]:
        if hasattr(self, "intentions_credentials"):
            organizations = list({i.credentials.organization for i in self.intentions_credentials})
            organizations.sort(key=lambda e: e.pk)
            return organizations

        return list(
            Organization.objects.filter(
                pk__in=self.intentions.all().values("credentials__organization_id")
            )
            .order_by()
            .distinct()
        )

    def platforms(self) -> typing.List[Platform]:
        if hasattr(self, "intentions_credentials"):
            platforms = list({i.credentials.platform for i in self.intentions_credentials})
            platforms.sort(key=lambda e: e.pk)
            return platforms

        return (
            Platform.objects.filter(pk__in=self.intentions.all().values("credentials__platform_id"))
            .order_by()
            .distinct()
        )

    @cached_property
    def max_not_before(self):
        return self.intentions.aggregate(max=Max("not_before"))["max"]

    @classmethod
    @transaction.atomic
    def plan_harvesting(
        cls,
        intentions: typing.List["FetchIntention"],
        harvest: typing.Optional["Harvest"] = None,
        priority: int = FetchIntention.PRIORITY_NORMAL,
        user: typing.Optional[User] = None,
    ) -> "Harvest":
        """Plans fetching of FetchIntentions

        :param intentions: unsaved FetchIntentions (for batch_create)
        :param harvest: id of harvest which is used to fetch groups of fetch intentions
        :param priority: priority of planned tasks
        :param user: user who triggered the fetching (or None if planned by e.g. cron)

        :returns: releated harvest
        """
        harvest = harvest or Harvest.objects.create()
        harvest.last_updated_by = user
        harvest.save()
        urls = set()

        for intention in intentions:
            urls.add(intention.credentials.url)
            intention.harvest = harvest
            intention.priority = priority

        FetchIntention.objects.bulk_create(intentions)
        # There is no signal if bulk_create is used
        # We need to set a proper queue here
        # There may be potentially tens or hundreds of intentions, so we want to
        # minimize number of queries
        fi_to_queue = []
        for fi in harvest.intentions.filter(queue__isnull=True):
            fi_to_queue.append((fi, FetchIntentionQueue(id=fi.pk, start=fi, end=fi)))
        FetchIntentionQueue.objects.bulk_create(rec[1] for rec in fi_to_queue)
        for fi, queue in fi_to_queue:
            fi.queue = queue
        FetchIntention.objects.bulk_update([rec[0] for rec in fi_to_queue], ["queue"])

        if priority >= FetchIntention.PRIORITY_NOW:
            from .tasks import trigger_scheduler  # noqa - slow import

            # We need to plan to trigger the schedulers
            # after this transaction is terminated
            def plan_schedulers():
                for url in urls:
                    trigger_scheduler.delay(url, True)

            transaction.on_commit(plan_schedulers)

        return harvest

    @property
    def latest_intentions(self):
        """Only latest intentions, retried intentions are skipped"""

        if hasattr(self, "prefetched_latest_intentions"):
            return self.prefetched_latest_intentions

        return self.intentions.latest_intentions().annotate_credentials_state()

    @property
    def is_automatic(self):
        return Automatic.objects.filter(harvest=self).exists()

    def create_event_if_finished(self):
        """
        Creates an event if the harvest is finished and it was a manual harvest.
        """
        if self.last_updated_by and self.stats().get("planned") == 0:
            # this is a manual harvest, let the user know that it has finished
            orgs = list(self.organizations())
            platforms = list(self.platforms())
            org_text = (
                f'organization "{orgs[0].name}"' if len(orgs) == 1 else f"{len(orgs)} organizations"
            )
            plat_text = (
                f'platform "{platforms[0].name}"'
                if len(platforms) == 1
                else f"{len(platforms)} platforms"
            )
            min_max_dates = self.intentions.aggregate(
                min_date=Min("start_date"), max_date=Max("end_date")
            )

            desc = (
                f"Manually created SUSHI harvest for {org_text} and {plat_text} "
                f"between {min_max_dates['min_date']} and {min_max_dates['max_date']} has finished"
            )

            Event.create_for_users(
                [self.last_updated_by],
                title="Manual harvest finished",
                description=desc,
                category=EventCategory.SUSHI,
                importance=EventImportance.NORMAL,
            )


class Automatic(models.Model):
    month = models.DateField()
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="automatic_harvest"
    )
    harvest = models.OneToOneField(Harvest, on_delete=models.CASCADE)

    class Meta:
        constraints = (
            CheckConstraint(condition=models.Q(month__day=1), name="fist_month_day"),
            UniqueConstraint(fields=["month", "organization"], name="unique_month_organization"),
        )

    @staticmethod
    def _cmp_intentions(
        new: typing.List[FetchIntention], existing: typing.List[FetchIntention]
    ) -> typing.Tuple[typing.List[FetchIntention], typing.List[FetchIntention]]:
        """
        Compares intentions from existing to those which are
        supposed to be created

        :returns: intentions which need to be added, deleted and stats
        """
        new_map = {
            (e.start_date, e.end_date, e.counter_report.pk, e.credentials.pk): e for e in new
        }
        existing_map = {
            (e.start_date, e.end_date, e.counter_report.pk, e.credentials.pk): e for e in existing
        }

        # remove those which were e.g. disabled (no in new list)
        to_delete: typing.List[FetchIntention] = []
        for ekey, intention in existing_map.items():
            if ekey not in new_map and not intention.when_processed:
                to_delete.append(intention)

        # add those which are not in list
        to_add: typing.List[FetchIntention] = []
        for nkey, intention in new_map.items():
            if nkey not in existing_map:
                to_add.append(intention)

        return (to_add, to_delete)

    @classmethod
    @transaction.atomic
    def update_for_month(cls, month: date) -> Counter:
        """Updates automatic updates for selected month"""
        counter = Counter({"added": 0, "deleted": 0})

        month = month_start(month)
        month_last = month_end(month)

        new_intentions: typing.List[FetchIntention] = []

        creds_to_trigger = {
            cr["pk"]: cr["verified"] and cr["to_delete"] == DeleteCredentials.NO
            for cr in SushiCredentials.objects.all()
            .annotate_verified()
            .values("pk", "verified", "to_delete")
        }

        for cr2c in (
            CounterReportsToCredentials.objects.filter(
                credentials__enabled=True, broken__isnull=True, credentials__broken__isnull=True
            )
            .order_by("credentials_id")
            .select_related("credentials", "credentials__organization", "counter_report")
        ):
            # only verified credentials can be automatically planned
            # to save queries per-credentials, we use preloaded verification status
            if not creds_to_trigger.get(cr2c.credentials_id, False):
                continue

            new_intentions.append(
                FetchIntention(
                    not_before=FetchIntention.next_probability(
                        month, cr2c.credentials.platform, None
                    ),
                    priority=FetchIntention.PRIORITY_NORMAL,
                    credentials=cr2c.credentials,
                    counter_report=cr2c.counter_report,
                    start_date=month,
                    end_date=month_last,
                )
            )

        # group by organization
        organization_to_intentions = {
            e.organization: []
            for e in Automatic.objects.filter(month=month).select_related(
                "organization"
            )  # prefill with already planned
        }

        for intention in new_intentions:
            org_intentions = organization_to_intentions.get(intention.credentials.organization, [])
            org_intentions.append(intention)
            organization_to_intentions[intention.credentials.organization] = org_intentions

        # compare and unschedule disabled
        for organization, intentions in organization_to_intentions.items():
            try:
                automatic = Automatic.objects.get(month=month, organization=organization)
            except Automatic.DoesNotExist:
                automatic = None
            if automatic:
                # delete missing
                existing_intentions = list(
                    FetchIntention.objects.filter(
                        start_date=month,
                        end_date=month_last,
                        credentials__organization=organization,
                        duplicate_of__isnull=True,  # we don't want to lock duplicates
                    )
                    .select_for_update()
                    .select_related("credentials", "counter_report")
                )
                to_add, to_delete = cls._cmp_intentions(intentions, existing_intentions)
                counter.update({"added": len(to_add), "deleted": len(to_delete)})
                # Delete extra intentions
                FetchIntention.objects.filter(pk__in=[e.pk for e in to_delete]).delete()
                # Extends harvest with new intentions
                Harvest.plan_harvesting(to_add, automatic.harvest)

            else:
                # plan right away
                harvest = Harvest.plan_harvesting(intentions)
                counter.update({"added": len(intentions)})
                Automatic.objects.create(month=month, organization=organization, harvest=harvest)

        return counter

    @classmethod
    @transaction.atomic
    def update_for_this_month(cls) -> Counter:
        """Updates automatic harvesting for current month"""
        return cls.update_for_month(this_month())

    @classmethod
    @transaction.atomic
    def update_for_last_month(cls) -> Counter:
        """
        Updates automatic harvesting for last month
        Note that it should be triggered within days or hours
        """
        return cls.update_for_month(month_start(this_month() - relativedelta(months=1)))

    @classmethod
    def get_or_create(cls, month: date, organization: Organization) -> "Automatic":
        """
        Gets or creates new Automatic object
        Note that this function should be run only within transaction
        """
        month = month.replace(day=1)  # normalize month

        try:
            return cls.objects.get(month=month, organization=organization)
        except cls.DoesNotExist:
            try:
                with transaction.atomic():
                    return cls.objects.create(
                        month=month, organization=organization, harvest=Harvest.objects.create()
                    )
            except IntegrityError:
                return cls.objects.get(month=month, organization=organization)

    @property
    def month_end(self):
        return month_end(self.month)
