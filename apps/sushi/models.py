import io
import json
import logging
import os
import traceback
from copy import deepcopy
from datetime import date, timedelta
from functools import reduce
from hashlib import blake2b
from pathlib import Path
from tempfile import TemporaryFile
from time import time
from typing import IO, TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple, Union
from zipfile import BadZipFile

from openpyxl.worksheet.worksheet import Worksheet
from rest_framework.exceptions import ValidationError

if TYPE_CHECKING:
    from celus_nibbler import Poop

    from .logic.data_import import Perform


from urllib.parse import urlencode

import reversion
from celus_nigiri.client import (
    CounterVersion,
    Sushi4Client,
    Sushi5Client,
    Sushi51Client,
    SushiClientBase,
    SushiError,
)
from celus_nigiri.client import SushiException as SushiExceptionNigiri
from celus_nigiri.counter5 import Counter5ReportBase, CounterError, TransportError
from celus_nigiri.error_codes import ErrorCode
from core.logic import url
from core.logic.dates import month_end, month_start, parse_date, this_month
from core.models import (
    UL_CONS_ADMIN,
    UL_CONS_STAFF,
    UL_ORG_ADMIN,
    CreatedUpdatedMixin,
    SourceFileMixin,
    User,
)
from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.core.files.base import ContentFile, File
from django.core.validators import URLValidator
from django.db import models, transaction
from django.db.models import (
    Case,
    Count,
    Exists,
    ExpressionWrapper,
    F,
    IntegerChoices,
    Max,
    OuterRef,
    Q,
    Subquery,
    TextChoices,
    Value,
    When,
)
from django.db.models.constraints import CheckConstraint, UniqueConstraint
from django.db.models.lookups import Exact
from django.db.transaction import atomic
from django.utils.functional import cached_property
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from events.models import Event, EventCategory, EventImportance
from logs.exceptions import DataAlreadyPresent
from logs.models import AccessLog, ImportBatch
from organizations.models import Organization
from publications.logic import knowledgebase
from publications.logic import knowledgebase as kb
from publications.models import Platform
from rest_framework.exceptions import PermissionDenied

logger = logging.getLogger(__name__)


class CounterVersionChoices(IntegerChoices):
    C4 = 4, "COUNTER 4"
    C5 = 5, "COUNTER 5"
    C51 = 51, "COUNTER 5.1"

    @classmethod
    def is_c5x(cls, number: int) -> bool:
        """Does the version belong to Counter 5.X?"""
        return number in cls.c5x()

    @classmethod
    def c5x(cls) -> List["CounterVersionChoices"]:
        """All counter 5.X classes"""
        return [cls.C5, cls.C51]

    @property
    def short(self) -> "CounterVersionChoices":
        if self.C51 == self:
            return "5.1"
        else:
            return str(self.value)

    @property
    def nigiri(self) -> CounterVersion:
        if self == self.C51:
            return CounterVersion.C51
        elif self == self.C5:
            return CounterVersion.C51
        else:
            raise NotImplementedError()


class DeleteCredentials(TextChoices):
    NO = "NO", "No"
    WITH_DATA = "WITH_DATA", "With Data"
    WITHOUT_DATA = "WITHOUT_DATA", "Without Data"


COUNTER_REPORTS = (
    # counter version, ReportType.short_name, CounterReportType.code, name
    (4, "JR1", "JR1", "COUNTER 4 - Journal Report 1"),
    (4, "JR1a", "JR1a", "COUNTER 4 - Journal Report 1a"),
    (4, "JR1GOA", "JR1GOA", "COUNTER 4 - Journal Report 1 Gold Open Access"),
    (4, "JR2", "JR2", "COUNTER 4 - Journal Report 2"),
    (4, "BR1", "BR1", "COUNTER 4 - Book Report 1"),
    (4, "BR2", "BR2", "COUNTER 4 - Book Report 2"),
    (4, "BR3", "BR3", "COUNTER 4 - Book Report 3"),
    (4, "DB1", "DB1", "COUNTER 4 - Database Report 1"),
    (4, "DB2", "DB2", "COUNTER 4 - Database Report 2"),
    (4, "PR1", "PR1", "COUNTER 4 - Platform Report 1"),
    (4, "MR1", "MR1", "COUNTER 4 - Multimedia Report 1"),
    # version 5
    (5, "TR", "TR", "COUNTER 5 - Title Master Report"),
    (5, "PR", "PR", "COUNTER 5 - Platform Master Report"),
    (5, "DR", "DR", "COUNTER 5 - Database Master Report"),
    (5, "IR_M1", "IR_M1", "COUNTER 5 - Multimedia Item Requests"),
    # verison 5.1
    (51, "TR51", "TR", "COUNTER 5.1 - Title Report"),
    (51, "PR51", "PR", "COUNTER 5.1 - Platform Report"),
    (51, "DR51", "DR", "COUNTER 5.1 - Database Report"),
    (51, "IR51", "IR", "COUNTER 5.1 - Item Report"),
    (51, "IR51_M1", "IR_M1", "COUNTER 5.1 - Multimedia Item Requests"),
)

COUNTER_REPORTS_REQUIRING_WHITELISTING = [(51, "IR")]


class BrokenCredentialsMixin(models.Model):
    BROKEN_HTTP = "http"
    BROKEN_SUSHI = "sushi"

    BROKEN_CHOICES = ((BROKEN_HTTP, "HTTP"), (BROKEN_SUSHI, "SUSHI"))

    first_broken_attempt = models.OneToOneField(
        "SushiFetchAttempt",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="Which was the first broken attempt",
    )
    broken = models.CharField(  # noqa: DJ001
        max_length=20,
        choices=BROKEN_CHOICES,
        null=True,
        blank=True,
        help_text="Indication that credentials are broken",
    )

    class Meta:
        abstract = True

    def set_broken(self, attempt: "SushiFetchAttempt", broken_type: str):
        if self.first_broken_attempt is None:
            self.first_broken_attempt = attempt
        self.broken = broken_type
        self.save()

    def unset_broken(self):
        self.broken = None
        self.first_broken_attempt = None
        self.save()

    def is_broken(self):
        return self.broken is not None


class CounterReportType(models.Model):
    # Convert COUNTER_REPORTS to code choices while keeping the order
    CODE_CHOICES = list(dict.fromkeys((e[2], e[2]) for e in COUNTER_REPORTS))

    code = models.CharField(max_length=10, choices=CODE_CHOICES)
    name = models.CharField(max_length=128, blank=True)
    counter_version = models.PositiveSmallIntegerField(choices=CounterVersionChoices.choices)
    report_type = models.OneToOneField("logs.ReportType", on_delete=models.CASCADE)
    requires_whitelisting = models.BooleanField(
        default=False,
        help_text="If True, the report requires whitelisting on platform level via knowledgebase "
        "so that it can be assigned to credentials",
    )
    active = models.BooleanField(
        default=True,
        help_text="When turned off, this type of report will not be automatically downloaded",
    )

    class Meta:
        unique_together = (("code", "counter_version"),)
        verbose_name_plural = "COUNTER report types"
        verbose_name = "COUNTER report type"
        ordering = ["-counter_version", "code"]

    def __str__(self):
        return f"{self.code} ({self.counter_version}) - {self.name}"

    @classmethod
    def get_mapping(cls) -> Dict[Tuple[str, CounterVersionChoices], "CounterReportType"]:
        return {(e.code, e.counter_version): e for e in CounterReportType.objects.all()}

    def get_nibbler_parser(self, json_format: bool = False):
        name = "Json" if json_format else "Tabular"
        return f"static\\.counter{self.counter_version}\\.{self.code}\\.{name}"

    def get_counter_exporter_class(self):
        from logs.logic import export_counter  # noqa - slow import

        if self.counter_version == 5:
            if self.code == "TR":
                return export_counter.TRCounter5Export
            elif self.code == "DR":
                return export_counter.DRCounter5Export
            elif self.code == "PR":
                return export_counter.PRCounter5Export
            elif self.code == "IR_M1":
                return export_counter.IR_M1Counter5Export
            elif self.code == "IR":
                return export_counter.IRCounter5Export
        elif self.counter_version == 51:
            if self.code == "TR":
                return export_counter.TRCounter51Export
            elif self.code == "DR":
                return export_counter.DRCounter51Export
            elif self.code == "PR":
                return export_counter.PRCounter51Export
            elif self.code == "IR":
                return export_counter.IRCounter51Export
            elif self.code == "IR_M1":
                return export_counter.IR_M1Counter51Export

        return None

    def get_counter_version_display(self):
        return CounterVersionChoices(self.counter_version).short


class SushiCredentialsQuerySet(models.QuerySet):
    def annotate_any_broken(self):
        """
        Annotates whether credentials are broken or any of its counter reports is broken
        """
        return self.annotate(
            counter_report_broken_count=Count(
                "counterreportstocredentials",
                filter=Q(counterreportstocredentials__broken__isnull=False),
            ),
            any_broken=Q(broken__isnull=False)
            | Exists(
                CounterReportsToCredentials.objects.filter(
                    credentials_id=OuterRef("pk"), broken__isnull=False
                )
            ),
        )

    def annotate_verified(self):
        """
        Annotates that credentials are verified
        this means that credentials needs to have
        download attempt (NO_DATA or SUCCESS) with current hash
        or forced_verified_hash which matches current version_hash

        Note that this function is expansive when there is a large number of attempts
        """
        return self.annotate(
            verified_attempt=Exists(
                SushiFetchAttempt.objects.filter(
                    credentials_id=OuterRef("pk"),
                    status__in=[AttemptStatus.NO_DATA, AttemptStatus.SUCCESS],
                    credentials_version_hash=OuterRef("version_hash"),
                )
            ),
            verified_forced=Exact(F("forced_verified_hash"), F("version_hash")),
        ).annotate(
            verified=ExpressionWrapper(
                Q(verified_attempt=True) | Q(verified_forced=True),
                output_field=models.BooleanField(),
            )
        )

    def working(self):
        """Were these credentials working? Do we have any data?"""
        return self.annotate(
            has_access_log=Exists(
                AccessLog.objects.filter(
                    import_batch__sushifetchattempt__credentials_id=OuterRef("pk")
                )
            )
        ).filter(has_access_log=True)

    def not_fake(self):
        """List credentials which are not from fake URLs"""
        # Constructs condition - Q() | Q(url__icontains=url1) | Q(url__icontains=url2) ...
        cond = reduce(
            lambda x, y: x | Q(url__icontains=y.rstrip("/")), settings.FAKE_SUSHI_URLS, Q()
        )
        return self.exclude(cond)

    def annotate_same_counts(self):
        """Annotates how many organization with same credentials are used"""
        if settings.CONSORTIAL_INSTALLATION:
            global_kwargs = {
                "same_global": Subquery(
                    SushiCredentials.objects.filter(version_hash=OuterRef("version_hash"))
                    .values("version_hash")
                    .annotate(count=Count("pk"))
                    .values_list("count")[:1]
                )
            }
        else:
            # We don't want to leak info regarding credentails
            # in non-consortial installs
            global_kwargs = {"same_global": Value(0)}

        return self.annotate(
            same_in_org=Subquery(
                SushiCredentials.objects.filter(
                    version_hash=OuterRef("version_hash"),
                    organization_id=OuterRef("organization_id"),
                )
                .values("version_hash")
                .annotate(count=Count("pk"))
                .values_list("count")[:1]
            ),
            **global_kwargs,
        )

    def annotate_can_update(self):
        """Annotates whether the credentials a updatable to a newer version
        E.g. C5 -> C51 in case that matching C51 credentials don't exist
        """
        return self.annotate(
            max_version=SushiCredentials.objects.filter(
                platform_id=OuterRef("platform_id"), organization_id=OuterRef("organization_id")
            )
            .values("platform", "organization")
            .annotate(max=Max("counter_version"))
            .values_list("max")[:1]
        ).annotate(
            can_update=Case(
                When(counter_version__lt=CounterVersionChoices.C5, then=Value(False)),
                When(max_version=CounterVersionChoices.C51, then=Value(False)),
                default=Value(True),
                output_field=models.BooleanField(),
            )
        )

    def annotate_has_51_provider(self):
        """
        This adds `has_51_provider` to the queryset, which is True if the platform has a provider
        with counter_version 5.1
        """
        return self.annotate(
            has_51_provider=Exists(
                Platform.objects.filter(
                    knowledgebase__providers__contains=[{"counter_version": 51}],
                    id=OuterRef("platform_id"),
                )
            )
        )

    def update_report_types_based_on_platform(self) -> int:
        to_delete = set()
        to_add = set()
        count = 0
        for creds in (
            self.filter(use_counter_reports_from_platform=True)
            .select_related("platform")
            .prefetch_related("counter_reports", "platform__counter_reports")
        ):
            crps = {
                (creds, e)
                for e in creds.platform.counter_reports.filter(
                    counter_version=creds.counter_version
                )
            }
            crcs = {(creds, e) for e in creds.counter_reports.all()}

            if crps != crcs:
                count += 1

            to_delete |= crcs - crps
            to_add |= crps - crcs

        if to_delete:
            CounterReportsToCredentials.objects.filter(
                reduce(lambda x, y: x | Q(credentials=y[0], counter_report=y[1]), to_delete, Q())
            ).delete()
        if to_add:
            CounterReportsToCredentials.objects.bulk_create(
                [
                    CounterReportsToCredentials(credentials=cred, counter_report=crt)
                    for (cred, crt) in to_add
                ]
            )

        return count

    def remove_non_whitelisted_reports(self) -> int:
        """
        Remove counter report types that require whitelisting but are not whitelisted
        for the platform from **any** credentials (regardless if the reports are managed
        by the platform or not).
        """
        to_remove = set()

        for crt in CounterReportType.objects.filter(requires_whitelisting=True):
            for cr2crt in CounterReportsToCredentials.objects.filter(
                counter_report=crt
            ).select_related("credentials__platform"):
                kb_crts = kb.get_counter_reports(cr2crt.credentials.platform.knowledgebase)
                if kb_crt := kb_crts.get((cr2crt.credentials.counter_version, crt.code)):
                    if not kb_crt.get("whitelisted"):
                        to_remove.add(cr2crt.pk)
                else:
                    to_remove.add(cr2crt.pk)

        if to_remove:
            CounterReportsToCredentials.objects.filter(pk__in=to_remove).delete()

        return len(to_remove)


@reversion.register()
class SushiCredentials(BrokenCredentialsMixin, CreatedUpdatedMixin):
    UNLOCKED = 0
    LOCK_LEVEL_CHOICES = (
        (UNLOCKED, "Unlocked"),
        (UL_ORG_ADMIN, "Organization admin"),
        (UL_CONS_STAFF, "Consortium staff"),
        (UL_CONS_ADMIN, "Superuser"),
    )
    BLAKE_HASH_SIZE = 16
    NUMBER_OF_MONTHS_REPLANNED = 2
    VERSION_HASH_KEYS = [
        "url",
        "counter_version",
        "requestor_id",
        "customer_id",
        "http_username",
        "http_password",
        "api_key",
        "extra_params",
    ]

    title = models.CharField(max_length=120, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    url = models.URLField()
    auto_update_url = models.BooleanField(default=True)
    forced_verified_hash = models.CharField(
        max_length=BLAKE_HASH_SIZE * 2,
        help_text="Force verified=True for given hash - useful to preserve verification"
        " when URL is automatically updated",
        blank=True,
        db_index=True,
    )
    counter_version = models.PositiveSmallIntegerField(choices=CounterVersionChoices.choices)
    requestor_id = models.CharField(max_length=128, blank=True)
    customer_id = models.CharField(max_length=128)
    http_username = models.CharField(max_length=128, blank=True)
    http_password = models.CharField(max_length=128, blank=True)
    api_key = models.CharField(max_length=400, blank=True)
    extra_params = models.JSONField(default=dict, blank=True)
    enabled = models.BooleanField(default=True)
    counter_reports = models.ManyToManyField(
        CounterReportType,
        through="CounterReportsToCredentials",
        through_fields=("credentials", "counter_report"),
        related_name="sushicredentials_set",
    )
    use_counter_reports_from_platform = models.BooleanField(default=True)
    outside_consortium = models.BooleanField(
        default=False,
        help_text="True if these credentials belong to access bought outside of the consortium - "
        "necessary for proper cost calculation",
    )
    # meta info
    lock_level = models.PositiveSmallIntegerField(
        choices=LOCK_LEVEL_CHOICES,
        default=UL_ORG_ADMIN,
        help_text="Only user with the same or higher level can unlock it and/or edit it",
    )
    version_hash = models.CharField(
        max_length=BLAKE_HASH_SIZE * 2, help_text="Current hash of model attributes", db_index=True
    )

    last_harvestable_month = models.DateField(
        help_text="When we know that data before this date are not available", null=True
    )
    last_harvestable_month_attempt = models.ForeignKey(
        "sushi.SushiFetchAttempt",
        on_delete=models.SET_NULL,
        null=True,
        related_name="modified_harvestable_month_credentials",
        blank=True,
    )
    last_harvestable_month_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="modified_harvestable_month_credentials",
    )
    to_delete = models.CharField(choices=DeleteCredentials.choices, default=DeleteCredentials.NO)

    objects = SushiCredentialsQuerySet.as_manager()

    class Meta:
        constraints = (
            CheckConstraint(
                condition=~(
                    models.Q(last_harvestable_month_attempt__isnull=False)
                    & models.Q(last_harvestable_month_user__isnull=False)
                ),
                name="last_harvestable_month_by_attempt_vs_user",
            ),
            UniqueConstraint(
                fields=["organization", "platform", "counter_version"],
                condition=Q(to_delete=DeleteCredentials.NO),
                name="unique_with_no_delete",
            ),
        )
        verbose_name_plural = "Sushi credentials"

    def __str__(self):
        return f"{self.organization} - {self.platform}, {self.get_counter_version_display()}"

    def save(self, *args, **kwargs):
        """
        We override the parent save method to make sure `version_hash` is recomputed on each save
        """
        self.url = url.normalize_url(self.url)
        # Convert http to https as we want to keep credentials secured
        self.url = self.url.replace("http://", "https://", 1)
        computed_hash = self.compute_version_hash()
        with atomic():
            if self.version_hash != computed_hash:
                self.version_hash = computed_hash
                # remove broken flag
                self.broken = None
                self.first_broken_attempt = None

                if self._is_pk_set():
                    # remove broken from all reports to credentials, but only for saved instances
                    CounterReportsToCredentials.objects.filter(credentials=self).update(
                        first_broken_attempt=None, broken=None
                    )

            super().save(*args, **kwargs)

            # try to search for orphaned fetch attempts and link them
            # note that now self should have id properly set
            if self.to_delete == DeleteCredentials.NO:
                SushiFetchAttempt.objects.filter(
                    credentials__isnull=True,
                    import_batch__organization=self.organization,
                    import_batch__platform=self.platform,
                    counter_report__counter_version=self.counter_version,
                ).update(credentials_id=self.pk)

    @property
    def deleting(self):
        return self.to_delete != DeleteCredentials.NO

    def update_last_harvestable_month_by_attempt(self, attempt: "SushiFetchAttempt") -> bool:
        """Update last_harvestable_month by attempt which reports that it no longer contains data
        (3032)"""
        if not self.last_harvestable_month or self.last_harvestable_month <= attempt.start_date:
            self.last_harvestable_month_user = None
            self.last_harvestable_month_attempt = attempt
            self.last_harvestable_month = month_start(attempt.start_date) + relativedelta(months=1)
            # Update just SushiCredentials instance without triggering signal
            # (no FetchIntention updates)
            SushiCredentials.objects.bulk_update(
                [self],
                fields=[
                    "last_harvestable_month",
                    "last_harvestable_month_attempt",
                    "last_harvestable_month_user",
                ],
            )
            return True
        return False

    def update_last_harvestable_month_by_user(self, user: User, date: Optional[date]) -> bool:
        """Update last_harvestable_month by user"""
        if self.last_harvestable_month != date or self.last_harvestable_month_user != user:
            self.last_harvestable_month_attempt = None
            self.last_harvestable_month_user = user
            self.last_harvestable_month = date
            self.save()
            return True
        return False

    @property
    def counter_version_repr(self):
        return CounterVersionChoices(self.counter_version).short

    def clone_to_c51(self, report_type_mapping=None) -> Optional["SushiCredentials"]:
        """
        Clones the credentials to a new C5.1 version. Works by reseting the `pk` of `self` to None,
        thus creating a new instance.

        The associated report types are cloned to the new instance if they are not managed by
        the platform or if the platform has no C5.1 report types.
        Otherwise, the report types are taken from the platform's C5.1 report set.
        """
        if not report_type_mapping:
            report_type_mapping = CounterReportType.get_mapping()

        if self.counter_version not in [CounterVersionChoices.C5]:
            return None

        self.pk = None
        self.counter_version = CounterVersionChoices.C51
        if self.title:
            self.title += " (C5.1)"

        # In case that there is url in knowledgebase for C5.1 use it
        # Otherwise use url from original credentials
        if knowledgebase_url := self.knowledgebase_url:
            self.url = knowledgebase_url
        elif self.url.rstrip("/").endswith("/r5"):
            # If the C5 URL ends with /r5, replace it with /r51 - this is a common pattern
            self.url = self.url.rstrip("/") + "1"

        self.save()  # save to get a new pk, required for adding report types

        if self.use_counter_reports_from_platform and (
            c51_rts := self.platform.get_counter_reports(CounterVersionChoices.C51)
        ):
            # If report types are managed by platform, we must inherit the platform's set
            # for the *new* counter version (C5.1), not reuse the old set from C5.
            self.counter_reports.set(c51_rts)
        else:
            # Otherwise copy the report types from C5 to C5.1
            report_type_codes = [e.code for e in self.counter_reports.all()]
            self.counter_reports.set(
                {
                    report_type_mapping[(code, CounterVersionChoices.C51)]
                    for code in report_type_codes
                    if (code, CounterVersionChoices.C51) in report_type_mapping
                }
            )
            if self.use_counter_reports_from_platform:
                # platform has no C5.1 report types, we set them explicitly
                #  so we need to set this flag to False
                self.use_counter_reports_from_platform = False
                self.save()

        return self

    def get_counter_version_display(self):
        return CounterVersionChoices(self.counter_version).short

    def force_current_version_verified(self):
        """
        Forces current credentials to act as they were verified,
        even though there is no successful attempt
        """
        self.url = url.normalize_url(self.url)
        self.forced_verified_hash = self.compute_version_hash()
        if self.pk:
            # Don't use save method to preserve broken state
            SushiCredentials.objects.filter(pk=self.pk).update(
                forced_verified_hash=self.forced_verified_hash,
                version_hash=self.forced_verified_hash,
                url=self.url,
            )

    def perform_auto_update(self, new_url: str) -> bool:
        from scheduler.models import Automatic, FetchIntention, Harvest  # noqa - slow import

        new_url = url.normalize_url(new_url)
        if new_url == self.url:
            return False

        verified = self.is_verified
        self.url = new_url

        if verified:
            # When credentials were verified we need to keep the verification
            # `force_current_version_verified` also saves the object to the db
            self.force_current_version_verified()

            if self.enabled:
                # Try to plan a harvest for last NUMBER_OF_MONTHS_REPLANNED

                # Remove broken status
                self.unset_broken()
                for cr2c in self.counterreportstocredentials_set.filter(broken__isnull=False):
                    cr2c.unset_broken()

                # Get related months
                current_month = this_month()
                months = [
                    current_month - relativedelta(months=i + 1)
                    for i in range(self.NUMBER_OF_MONTHS_REPLANNED)
                ]

                # Find out which months contain data
                present = {
                    (e.date, e.report_type.counterreporttype.pk)
                    for e in ImportBatch.objects.filter(
                        date__in=months,
                        organization=self.organization,
                        platform=self.platform,
                        report_type__counterreporttype__isnull=False,
                    ).select_related("report_type", "report_type__counterreporttype")
                }

                # Plan the harvests
                for month in months:
                    month_e = month_end(month)
                    automatic = Automatic.get_or_create(month, self.organization)
                    intentions = []
                    for cr2c in self.counterreportstocredentials_set.all():
                        if (month, cr2c.counter_report_id) not in present:
                            intentions.append(
                                FetchIntention(
                                    priority=FetchIntention.PRIORITY_NORMAL,
                                    credentials=self,
                                    counter_report=cr2c.counter_report,
                                    start_date=month,
                                    end_date=month_e,
                                )
                            )

                    if intentions:
                        Harvest.plan_harvesting(intentions, automatic.harvest)

        # Save will update the hashes
        self.save()

        return True

    def change_lock(self, user: User, level: int):
        """
        Set the lock_level on this object
        """
        owner_level = user.organization_relationship(self.organization_id)
        if self.lock_level > self.UNLOCKED and owner_level < self.lock_level:
            raise PermissionDenied(
                f"User {user} does not have high enough privileges to lock {self}"
            )
        if owner_level < level:
            raise PermissionDenied(
                f"User {user} does not have high enough privileges to lock {self} to level {level}"
            )
        with reversion.create_revision():
            self.lock_level = level
            self.save()
            reversion.set_comment("Lock changed")

    def can_edit(self, user: User):
        owner_level = user.organization_relationship(self.organization_id)
        return owner_level >= self.lock_level

    @cached_property
    def is_verified(self):
        return (
            self.version_hash == self.forced_verified_hash
            or self.current_successful_attempts.exists()
        )

    @property
    def knowledgebase_url(self) -> Optional[str]:
        return knowledgebase.get_url(self.platform.knowledgebase or {}, self.counter_version)

    @property
    def current_successful_attempts(self):
        return self.attempts.filter(
            status__in=[AttemptStatus.NO_DATA, AttemptStatus.SUCCESS],
            credentials_version_hash=self.version_hash,
        )

    def create_sushi_client(self) -> SushiClientBase:
        attrs = {
            "url": self.url,
            "requestor_id": self.requestor_id,
            "customer_id": self.customer_id,
        }
        extra = deepcopy(self.extra_params) or {}

        # if `HARVESTER_USER_AGENT` is not set, nigiri will use a default value
        # otherwise use provided value
        if self.counter_version != 4 and settings.HARVESTER_USER_AGENT:
            attrs["user_agent"] = settings.HARVESTER_USER_AGENT

        if self.api_key:
            extra["api_key"] = self.api_key
        if self.http_password and self.http_username and self.counter_version == 4:
            attrs["auth"] = (self.http_username, self.http_password)
        if self.counter_version == 4:
            return Sushi4Client(extra_params=extra, **attrs)
        elif self.counter_version == 51:
            return Sushi51Client(extra_params=extra, **attrs)
        else:
            return Sushi5Client(extra_params=extra, **attrs)

    @property
    def url_lock_name(self):
        """
        Creates a name for lock which should be used to ensure only one attempt to fetch data
        from a specific URL at a time.
        """
        url_hash = blake2b(self.url.encode("utf-8"), digest_size=16).hexdigest()
        return f"url-lock-{url_hash}"

    def version_dict(self) -> Dict:
        """
        Returns a dictionary will all the attributes of this object that may be subject to
        change between versions and which influence success with querying the remote
        server.
        It is used to store credentials version information with SushiFetchAttempts and as a
        source for hashing for `credentials_version_hash`.
        :return:
        """
        return {key: getattr(self, key) for key in self.VERSION_HASH_KEYS}

    @classmethod
    def hash_version_dict(cls, data):
        """
        Return a has of a dictionary. Must take care of possible differences in ordering of keys
        :param data:
        :return:
        """
        dump = json.dumps(data, ensure_ascii=False, sort_keys=True)
        return blake2b(dump.encode("utf-8"), digest_size=cls.BLAKE_HASH_SIZE).hexdigest()

    def compute_version_hash(self):
        """
        A hash of the variable things of current credentials  - may be used to detect changes
        in credentials.
        :return:
        """
        return self.hash_version_dict(self.version_dict())

    def fetch_report(
        self,
        counter_report: CounterReportType,
        start_date: Union[str, date],
        end_date: Union[str, date],
    ) -> "SushiFetchAttempt":
        """
        :param counter_report:
        :param start_date:
        :param end_date:
        :return:
        """

        if isinstance(start_date, str):
            start_date = parse_date(start_date)

        if isinstance(end_date, str):
            end_date = parse_date(end_date)

        client = self.create_sushi_client()
        output_file = TemporaryFile("w+b")
        fetch_m = (
            self._fetch_report_v4 if isinstance(client, Sushi4Client) else self._fetch_report_v5
        )
        fetch_attempt: SushiFetchAttempt = fetch_m(
            client, counter_report, start_date, end_date, output_file
        )
        # add version info to the attempt and store it
        fetch_attempt.credentials_version_hash = self.version_hash
        fetch_attempt.processing_info["credentials_version"] = self.version_dict()
        fetch_attempt.save()

        fetch_attempt.update_broken()
        fetch_attempt.mark_processed()

        from scheduler.logic.automatic import update_verified_for_automatic_scheduling  # noqa - slow import

        # credentials may become verified
        update_verified_for_automatic_scheduling(fetch_attempt)

        return fetch_attempt

    def _fetch_report_v4(
        self, client: Sushi4Client, counter_report, start_date, end_date, file_data: IO[bytes]
    ) -> "SushiFetchAttempt":
        attempt = SushiFetchAttempt(
            credentials=self,
            counter_report=counter_report,
            start_date=start_date,
            end_date=end_date,
        )
        params = self.extra_params or {}
        params["sushi_dump"] = True
        filename = "foo.tsv"  # we just need the extension
        report = None

        try:
            from celus_pycounter.exceptions import SushiException  # noqa - slow import

            report = client.get_report_data(
                counter_report.code,
                start_date,
                end_date,
                output_content=file_data,
                params=params,
                strict=True,
            )
        except SushiException as e:
            logger.warning("pycounter Error: %s", e)
            try:
                errors: [SushiError] = client.extract_errors_from_data(file_data)
                if errors:
                    error_code = errors[0].code
                    if error_code == "non-sushi":
                        # this is an exception in pycounter itself, not an exception extracted
                        # from SUSHI response
                        # lets add the exception to the errors as it cannot be collected by
                        # `client.extract_errors_from_data`
                        attempt.status = AttemptStatus.PARSING_FAILED
                        errors.insert(
                            0,
                            SushiError(
                                code="non-sushi", text=str(e), full_log=str(e), severity="Exception"
                            ),
                        )
                    else:
                        attempt.error_code = int(error_code)
                        # Check whether it contains partial data
                        if any(
                            str(e.code)
                            in (
                                str(ErrorCode.PARTIAL_DATA_RETURNED.value),
                                str(ErrorCode.NO_LONGER_AVAILABLE.value),
                            )
                            for e in errors
                        ):
                            attempt.partial_data = True

                if attempt.status == AttemptStatus.INITIAL:
                    # the status has not been set yet
                    # Mark that status is no data when there is no data error
                    # Otherwise mark as failed download
                    if any(
                        str(e.code)
                        in (
                            str(ErrorCode.PARTIAL_DATA_RETURNED.value),
                            str(ErrorCode.NO_DATA_FOR_DATE_ARGS.value),
                            str(ErrorCode.DATA_NOT_READY_FOR_DATE_ARGS.value),
                        )
                        for e in errors
                    ):
                        attempt.status = AttemptStatus.NO_DATA
                    else:
                        attempt.status = AttemptStatus.DOWNLOAD_FAILED

                attempt.log = "\n".join(error.full_log for error in errors)
                filename = "foo.xml"  # we just need the extension
            except Exception as e:
                # if this happens, it means we were not able to handle the data correctly
                # and something failed in our own code - we want a traceback and error report
                # in the logger
                attempt.status = AttemptStatus.PARSING_FAILED
                logger.error("Incorrect sushi format: %s", e)
                attempt.error_code = "wrong-sushi"
                attempt.log = f"Exception: {e}\nTraceback: {traceback.format_exc()}"
                filename = "foo.xml"  # we just need the extension

        except Exception as e:
            attempt.status = AttemptStatus.PARSING_FAILED
            logger.error("Error: %s", e)
            attempt.error_code = "non-sushi"
            attempt.log = f"Exception: {e}\nTraceback: {traceback.format_exc()}"
            filename = "foo.xml"  # we just need the extension
        else:
            if len(report.pubs) > 0:
                attempt.status = AttemptStatus.IMPORTING
            else:
                attempt.status = AttemptStatus.NO_DATA

        if report:
            # Write tsv report into output (otherwise original file will remain there)
            data = client.report_to_string(report).encode()
            file_data.seek(0)
            file_data.truncate()
            file_data.write(data)

        # Set file of the new attempt
        file_data.seek(0)
        attempt.data_file = File(file_data)

        attempt.checksum, attempt.file_size = SourceFileMixin.checksum_fileobj(attempt.data_file)
        attempt.data_file.name = filename

        # Make sure that file is written to disk
        attempt.data_file.flush()
        try:
            os.fsync(attempt.data_file.fileno())
        except io.UnsupportedOperation:
            # we don't care if it fails here
            pass

        return attempt

    def _build_params(self, client, counter_report):
        if self.counter_version == 5:
            report_class = CounterVersion.C5.get_report_class(counter_report.code)
        elif self.counter_version == 51:
            report_class = CounterVersion.C51.get_report_class(counter_report.code)

        else:
            raise NotImplementedError()

        params = deepcopy(report_class.extra_params)
        extra = self.extra_params or {}
        params.update(extra)
        return params

    def _v5_get_report_data(
        self, client, counter_report, start_date, end_date, file_data
    ) -> Counter5ReportBase:
        params = self._build_params(client, counter_report)
        kwargs = {"output_content": file_data, "params": params, "strict": True}
        report = client.get_report_data(counter_report.code, start_date, end_date, **kwargs)
        return report

    def _fetch_report_v5(
        self, client: Sushi5Client, counter_report, start_date, end_date, file_data: IO[bytes]
    ) -> "SushiFetchAttempt":
        """
        Returns an usaved SushiFetchAttempt object
        """
        url = client.make_download_url(counter_report.code)
        params = self._build_params(client, counter_report)
        params = client.make_download_params(params, start_date, end_date)
        used_url = url + "?" + urlencode(params)

        attempt = SushiFetchAttempt(
            credentials=self,
            counter_report=counter_report,
            start_date=start_date,
            end_date=end_date,
            used_url=used_url,
        )
        try:
            import requests

            report = self._v5_get_report_data(
                client, counter_report, start_date, end_date, file_data
            )
        except requests.exceptions.ConnectionError as e:
            logger.warning("Connection error: %s", e)
            attempt.error_code = "connection"
            attempt.log = f"Exception: {e}\nTraceback: {traceback.format_exc()}"
            attempt.status = AttemptStatus.DOWNLOAD_FAILED
        except (SushiExceptionNigiri, Exception) as e:
            logger.log(
                logging.WARNING if isinstance(e, SushiExceptionNigiri) else logging.ERROR,
                "Error: %s",
                e,
            )
            attempt.error_code = "non-sushi"
            attempt.log = f"Exception: {e}\nTraceback: {traceback.format_exc()}"
            attempt.status = AttemptStatus.PARSING_FAILED
        else:
            # no exception, but we need to deal with SUSHI errors, etc.
            attempt.http_status_code = report.http_status_code
            attempt.extract_header_data(report.header)
            self._v5_extract_status_and_errors(report, attempt)

            # we need to update used_url here
            # because a fallback for calling sushi API with shorter date format might been triggered
            # start_date=2022-02-01 -> start_date=2022-02 and we want to store the url which was
            # actually used
            if url := getattr(report, "url", None):  # only C5 and C51 reports should contain url
                attempt.used_url = url

        # now generic stuff independent of success or failure
        file_data.seek(0)  # make sure that file is rewound to the start
        attempt.checksum, attempt.file_size = SourceFileMixin.checksum_fileobj(file_data)
        attempt.data_file = File(file_data)
        attempt.data_file.name = "foo.json"  # we just need the extension

        # Make sure that file is written to disk
        attempt.data_file.flush()
        try:
            os.fsync(attempt.data_file.fileno())
        except io.UnsupportedOperation:
            # we don't care if it fails here
            pass

        return attempt

    @classmethod
    def _stringify_error(cls, error: Union[CounterError, TransportError]) -> str:
        base = str(error)
        if data := getattr(error, "data", None):
            base += f" ({data})"
        return base

    @classmethod
    def _extract_error_code(cls, code: Any) -> str:
        match code:
            case None:
                return ""
            case int():
                return str(code)[:12]
            case str():
                return code[:12]
            case bytes():
                # make sure decoding does not raise an exception
                return code.decode("utf-8", errors="replace")[:12]
            case _:
                logger.warning("Unknown type for error code: %s, using 'unknown'", type(code))
                return "unknown"

    @classmethod
    def _v5_extract_status_and_errors(
        cls, report: Counter5ReportBase, attempt: "SushiFetchAttempt"
    ) -> "SushiFetchAttempt":
        """
        Modifies `attempt` in place to fill in status, error_code, log and partial_data.
        Returns the attempt back for convenience.
        """
        # check for explicitly declared partial data
        partial_data_code = str(ErrorCode.PARTIAL_DATA_RETURNED.value)
        if w := next((w for w in report.warnings if str(w.code) == partial_data_code), None):
            attempt.error_code = cls._extract_error_code(w.code)
            attempt.partial_data = True
        # if data is present, some more error codes would mean `partial_data`
        # note: this only makes sense if more than one month is requested, which should not
        # happen in CELUS. But we have tests for it and nobody knows what data we will get
        # so it is better to be prepared
        if report.record_found:
            possible_partial_codes = (
                str(ErrorCode.DATA_NOT_READY_FOR_DATE_ARGS.value),
                str(ErrorCode.NO_LONGER_AVAILABLE.value),
            )
            if w := next(
                (w for w in report.warnings if str(w.code) in possible_partial_codes), None
            ):
                attempt.error_code = cls._extract_error_code(w.code)
                attempt.partial_data = True

        # append to log
        for code, errors in (
            ("Errors", report.errors),
            ("Warnings", report.warnings),
            ("Infos", report.infos),
        ):
            if errors:
                attempt.log += (
                    f"{code}: " + "; ".join(cls._stringify_error(e) for e in errors) + "\n" * 2
                )

        if report.errors or (report.warnings and not report.record_found):
            # we have either an error or a warning without any data
            if report.errors:
                logger.warning("Found errors: %s", report.errors)
                error_obj = report.errors[0]
            elif report.warnings:
                error_obj = report.warnings[0]
            else:
                raise ValueError("This should not happen")  # just a sanity check

            if isinstance(error_obj, TransportError):
                # transport error means something bad and no valid json in response
                attempt.status = AttemptStatus.DOWNLOAD_FAILED
                attempt.error_code = "non-sushi"
            else:
                attempt.error_code = (
                    cls._extract_error_code(error_obj.code) if hasattr(error_obj, "code") else ""
                )
                # Mark that status is no data when there is no data error
                # Otherwise mark as failed download
                if str(attempt.error_code) in (
                    str(ErrorCode.NO_DATA_FOR_DATE_ARGS.value),
                    str(ErrorCode.DATA_NOT_READY_FOR_DATE_ARGS.value),
                ):
                    attempt.status = AttemptStatus.NO_DATA
                else:
                    attempt.status = AttemptStatus.DOWNLOAD_FAILED
        else:
            # no errors, if warnings then with data
            if report.record_found:
                attempt.status = AttemptStatus.IMPORTING
            else:
                attempt.status = AttemptStatus.NO_DATA
        return attempt

    def broken_report_types(self):
        return CounterReportsToCredentials.objects.filter(
            credentials=self, broken__isnull=False
        ).annotate(code=F("counter_report__code"))


# the following must stay here as it is used in a migration
# it is however not used anymore
def where_to_store(instance: "SushiFetchAttempt", filename):
    root, ext = os.path.splitext(filename)
    ts = now().strftime("%Y%m%d-%H%M%S.%f")
    organization = instance.credentials.organization
    return (
        f"counter/{organization.internal_id or organization.pk}/"
        f"{instance.credentials.platform.short_name}/"
        f"{instance.credentials.counter_version}_{instance.counter_report.code}_{ts}{ext}"
    )


class AttemptStatus(models.TextChoices):
    # -> DOWNLOADING
    INITIAL = "initial", _("Initial")
    # -> PARSING_FAILED, DOWNLOAD_FAILED, NO_DATA, NOT_USED, IMPORTING
    DOWNLOADING = "downloading", _("Downloading")
    # -> SUCCESS, IMPORT_FAILED, NO_DATA
    IMPORTING = "importing", _("Importing")

    # Terminators
    # -> IMPORTING
    SUCCESS = "success", _("Success")
    # -> IMPORTING
    NO_DATA = "no_data", _("No data")
    # -> IMPORTING
    IMPORT_FAILED = "import_failed", _("Import failed")
    PARSING_FAILED = "parsing_failed", _("Parsing failed")
    DOWNLOAD_FAILED = "download_failed", _("Download failed")
    NOT_USED = "not_used", _("Not used")

    @classmethod
    def terminated(cls):
        return {
            cls.SUCCESS,
            cls.NO_DATA,
            cls.NOT_USED,
            cls.IMPORT_FAILED,
            cls.PARSING_FAILED,
            cls.DOWNLOAD_FAILED,
        }

    @classmethod
    def running(cls):
        return set(cls) - cls.terminated()

    @classmethod
    def errors(cls):
        return {cls.IMPORT_FAILED, cls.PARSING_FAILED, cls.DOWNLOAD_FAILED}

    @classmethod
    def warnings(cls):
        return {cls.NO_DATA, cls.NOT_USED}

    @classmethod
    def successes(cls):
        return {cls.SUCCESS}

    @classmethod
    def reimportable(cls):
        return {cls.SUCCESS, cls.NO_DATA, cls.IMPORT_FAILED, cls.PARSING_FAILED}


class SushiFetchAttempt(SourceFileMixin, models.Model):
    status = models.CharField(
        max_length=20, choices=AttemptStatus.choices, default=AttemptStatus.INITIAL
    )

    credentials = models.ForeignKey(
        SushiCredentials, null=True, on_delete=models.SET_NULL, related_name="attempts"
    )
    counter_report = models.ForeignKey(CounterReportType, on_delete=models.CASCADE)
    timestamp = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField()
    log = models.TextField(blank=True)
    error_code = models.CharField(max_length=12, blank=True)
    http_status_code = models.PositiveSmallIntegerField(null=True)
    partial_data = models.BooleanField(default=False, help_text="Data may not be complete")
    when_processed = models.DateTimeField(null=True, blank=True)
    import_batch = models.OneToOneField(ImportBatch, null=True, on_delete=models.SET_NULL)
    clashing_import_batch = models.ForeignKey(
        ImportBatch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="If the attempt cannot be imported because of a clashing import batch, "
        "this field will contain the clashing import batch",
        related_name="clashing_attempts",
    )
    credentials_version_hash = models.CharField(
        max_length=2 * SushiCredentials.BLAKE_HASH_SIZE,
        help_text="Hash computed from the credentials at the time this attempt was made",
        db_index=True,
    )
    processing_info = models.JSONField(default=dict, help_text="Internal info")
    triggered_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        help_text="User who triggered the attempt or null if attempt was triggered by e.g. cron",
    )
    extracted_data = models.JSONField(
        default=dict, help_text="Information extracted from the SUSHI data header"
    )
    used_url = models.TextField(
        help_text="Url used for sushi harvesting",
        blank=True,
        default="",
        validators=[URLValidator()],
    )

    EXTRACTED_DATA_KEYS = ("Created_By", "Institution_Name", "Institution_ID")

    def __str__(self):
        return f"{self.status}: {self.credentials}, {self.counter_report}"

    def save(self, *args, **kwargs):
        if not self.credentials_version_hash and self.credentials:
            self.credentials_version_hash = self.credentials.version_hash
        super().save(*args, **kwargs)

    @property
    def can_import_data(self):
        return self.check_importable(False)

    def check_importable(self, raise_error=True) -> bool:
        if self.status == AttemptStatus.SUCCESS:
            if raise_error:
                raise ValueError(f"Data already imported (attempt={self.pk})")
            return False

        elif self.status == AttemptStatus.DOWNLOAD_FAILED:
            if raise_error:
                raise ValueError(f"Trying to import data when download failed (attempt={self.pk})")
            return False

        elif self.status == AttemptStatus.NO_DATA:
            if raise_error:
                raise ValueError(f"Attempt contains no data (attempt={self.pk})")
            return False

        elif self.status == AttemptStatus.IMPORT_FAILED:
            if raise_error:
                raise ValueError(f"Import of data already crashed (attempt={self.pk})")
            return False

        elif self.status != AttemptStatus.IMPORTING:
            if raise_error:
                raise ValueError(f"Could not import data (attempt={self.pk})")
            return False

        if self.import_batch:
            # Can't import when there is and existing import batch
            logger.warning(
                "Attempt #%d is in IMPORTING state and it already contains an ImportBatch #%d",
                self.pk,
                self.import_batch.pk,
            )

            if raise_error:
                raise ValueError(
                    f"Attempt already contains data (attempt={self.pk},ib={self.import_batch.pk})"
                )
            return False

        return True

    @property
    def time_gap(self):
        """
        The amount of time between the end of the harvested month and the time of the attempt.
        """
        if self.end_date and self.timestamp:
            return self.timestamp.date() - self.end_date
        return None

    def mark_processed(self):
        if self.status in AttemptStatus.terminated() and not self.when_processed:
            self.when_processed = now()
            self.save()

    @property
    def ok(self):
        return self.status not in AttemptStatus.errors()

    @staticmethod
    def file_is_json_s(data_file) -> bool:
        """
        Returns True if the file seems to be a JSON file.
        """
        char = data_file.read(1)
        while char and char.isspace():
            char = data_file.read(1)
        data_file.seek(0)
        if char and not isinstance(char, bytes):
            char = char.encode("utf-8", errors="ignore")
        return char in b"[{"

    def file_is_json(self) -> Optional[bool]:
        """
        Returns True if the `data_file` seems to be a JSON file.
        """
        if not self.data_file:
            return None
        return SushiFetchAttempt.file_is_json_s(self.data_file)

    def conflicting(self, fully_enclosing: bool = False) -> Iterable["SushiFetchAttempt"]:
        """
        Returns a queryset with `SushiFetchAttempts` for the same credentials, report_type and
        times as this one
        :fully_enclosing: should the conflicting attempts fully enclose self?
        :return: queryset of SushiFetchAttempts
        """
        max_start_date = self.start_date if fully_enclosing else self.end_date
        min_end_date = self.end_date if fully_enclosing else self.start_date
        return SushiFetchAttempt.objects.filter(
            credentials=self.credentials,
            counter_report=self.counter_report,
            start_date__lte=max_start_date,
            end_date__gte=min_end_date,
        ).exclude(pk=self.pk)

    def mark_crashed(self, exception):
        if self.log:
            self.log += "\n"
        self.log += str(exception)
        self.status = AttemptStatus.IMPORT_FAILED
        self.processing_info["import_crash_traceback"] = traceback.format_exc()
        if isinstance(exception, DataAlreadyPresent):
            self.clashing_import_batch = exception.import_batch
        self.save()

    @atomic
    def reimport(self) -> Optional[dict]:
        """
        Changes the sushi attempt to undo changes of it being processed. This includes:
        * deleting any data related to the import_batch
        * deleting the import_batch itself
        * and mark attempt as if it didn't crashed
        * update attempt state so it can be imported
        """
        if self.status not in AttemptStatus.reimportable():
            return None

        stats = {}

        if self.import_batch:
            stats = self.import_batch.delete()  # deletes the access logs as well
            # reload the import_batch field and possibly the clashing_import_batch
            # if we attempted to do a .save() later and those fields would not be cleaned
            # we would get an IntegrityError because we will be referencing a deleted object
            self.refresh_from_db()
        self.status = AttemptStatus.IMPORTING
        self.log = ""
        self.extracted_data = {}
        if "import_crash_traceback" in self.processing_info:
            del self.processing_info["import_crash_traceback"]
        self.save()
        return stats

    @atomic
    def update_broken(self):
        if self.credentials.version_hash != self.credentials_version_hash:
            # credentials changed -> result of this fetch attempt is irrelevant
            return

        if self.status == AttemptStatus.DOWNLOAD_FAILED:
            if not self.update_broken_credentials():
                # entire sushi credentials were not marked as broken
                # lets check whether is can't be marked as broken per report type
                if self.update_broken_report_type():
                    Event.create_for_users(
                        self.credentials.organization.admins(include_superusers=True),
                        title=f"The {self.counter_report.code} report was marked as broken",
                        description=f"The COUNTER {self.credentials.counter_version} report "
                        f"{self.counter_report.code} for credentials for "
                        f"{self.credentials.organization} / {self.credentials.platform} was marked "
                        f"as broken as a result of a harvesting error.",
                        importance=EventImportance.HIGH,
                        category=EventCategory.SUSHI,
                        platform=self.credentials.platform,
                    )
            else:
                Event.create_for_users(
                    self.credentials.organization.admins(include_superusers=True),
                    title="SUSHI credentials were marked as broken",
                    description=f"COUNTER {self.credentials.counter_version} credentials for "
                    f"{self.credentials.organization} / {self.credentials.platform} were marked "
                    f"as broken as a result of a harvesting error.",
                    importance=EventImportance.HIGH,
                    category=EventCategory.SUSHI,
                    platform=self.credentials.platform,
                )

    def any_success_lately(self, days: int = 15) -> bool:
        return self.credentials.current_successful_attempts.filter(
            when_processed__gte=now() - timedelta(days=days)
        ).exists()

    def update_broken_credentials(self) -> bool:
        """updates broken status of credentials

        return True if the credetials become broken, False otherwise
        """
        # Check http status code
        if self.http_status_code in (401, 403):
            self.credentials.set_broken(self, SushiCredentials.BROKEN_HTTP)
            return True

        if self.http_status_code in (500, 400):
            if not self.any_success_lately():
                # some error occurs with 400 http status, but it should not break
                # the entire credentials and are handled when update_broken_report_type
                # is triggered
                if str(self.error_code) not in (
                    str(ErrorCode.INVALID_REPORT_FILTER.value),
                    str(ErrorCode.REPORT_NOT_SUPPORTED.value),
                ):
                    self.credentials.set_broken(self, SushiCredentials.BROKEN_HTTP)
                    return True

        # Check for sushi error
        if str(self.error_code) in (
            str(ErrorCode.NOT_AUTHORIZED.value),
            str(ErrorCode.NOT_AUTHORIZED_INSTITUTION.value),
            str(ErrorCode.INVALID_API_KEY.value),
            str(ErrorCode.INSUFFICIENT_DATA.value),
        ):
            self.credentials.set_broken(self, SushiCredentials.BROKEN_SUSHI)
            return True

        return False

    def update_broken_report_type(self) -> bool:
        def mark_broken(broken_type: str) -> bool:
            # try to get the report
            try:
                cr2c = CounterReportsToCredentials.objects.get(
                    credentials=self.credentials, counter_report=self.counter_report
                )
                cr2c.set_broken(self, broken_type)
                return True
            except CounterReportsToCredentials.DoesNotExist:
                # Counter report was removed from credentials
                return False

        if self.http_status_code in (404,):
            return mark_broken(SushiCredentials.BROKEN_HTTP)

        if str(self.error_code) in (
            str(ErrorCode.REPORT_NOT_SUPPORTED.value),
            str(ErrorCode.REPORT_VERSION_NOT_SUPPORTED.value),
            str(ErrorCode.INVALID_REPORT_FILTER.value),
        ):
            return mark_broken(SushiCredentials.BROKEN_SUSHI)
        return False

    def extract_header_data(self, header: dict) -> bool:
        """
        Takes supported header data from `header` and loads them into `extracted_data`.
        Does not save the instance!
        Returns true if something was extracted, false otherwise
        """
        ext_data = {key: header.get(key) for key in self.EXTRACTED_DATA_KEYS if key in header}
        if ext_data:
            self.extracted_data = ext_data
            return True
        return False

    def get_nibbler_poop(self, platform: Optional[Platform] = None) -> "Poop":
        from nibbler.logic.processing import counter_format_poops, output_to_poops  # noqa - slow import

        platform = platform or self.credentials.platform
        nibbler_parser = self.counter_report.get_nibbler_parser(json_format=self.file_is_json())

        path = Path(settings.MEDIA_ROOT) / self.data_file.name
        logger.debug("Processing file: %s; time: %.3f", self.data_file.name, time())
        poops = counter_format_poops(path, platform, nibbler_parser)
        # Check the output note that poops.extras should countain counter header
        poop = output_to_poops(poops)[0]
        logger.debug("Records parsed; time: %.3f", time())
        return poop

    def any_import_batch_lately(self, days: int = 3 * 30):
        return SushiFetchAttempt.objects.filter(
            credentials=self.credentials,
            credentials__version_hash=F("credentials_version_hash"),
            when_processed__gte=now() - timedelta(days=days),
            import_batch__isnull=False,
        ).exists()

    @property
    def broken_credentials(self):
        """Credentials of this attempt are currently broken"""
        return (
            self.credentials.is_broken()
            or CounterReportsToCredentials.objects.filter(
                credentials=self.credentials,
                counter_report=self.counter_report,
                broken__isnull=False,
            ).exists()
        )


class CounterReportsToCredentials(BrokenCredentialsMixin):
    credentials = models.ForeignKey(SushiCredentials, on_delete=models.CASCADE)
    counter_report = models.ForeignKey(CounterReportType, on_delete=models.CASCADE)

    class Meta:
        constraints = (
            UniqueConstraint(fields=["credentials", "counter_report"], name="unique_creds_to_cr"),
        )
        verbose_name_plural = "Counter reports to credentials"


class CounterReportPlatform(CreatedUpdatedMixin, models.Model):
    """This class represents counter reports assigned directly to platform"""

    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    counter_report = models.ForeignKey(CounterReportType, on_delete=models.CASCADE)

    class Meta:
        constraints = (UniqueConstraint(fields=["counter_report", "platform"], name="unique_crtp"),)
        verbose_name_plural = "Counter reports to platforms"


# models for importing sushi credentials from files follow


class SushiCredentialsImportFileState(models.TextChoices):
    NEW = "new", "New"
    PREPROCESSING = "preprocessing", "Preprocessing"
    PREFLIGHT = "preflight", "Preflight done"
    PREFLIGHT_FAILED = "preflight_failed", "Preflight failed"
    IMPORTING = "importing", "Importing"
    IMPORTED = "imported", "Imported"
    IMPORT_FAILED = "import_failed", "Import failed"


class SushiCredentialsImportUpdateBehavior(models.TextChoices):
    UPDATE_NONE = "update_none", "Do not update existing credentials"
    UPDATE_NOT_VERIFIED = "update_not_verified", "Update unverified credentials"
    UPDATE_ALL = "update_all", "Update all credentials"

    def to_perform(self) -> "Perform":
        from sushi.logic.data_import import Perform  # noqa - avoid circular import

        match self:
            case SushiCredentialsImportUpdateBehavior.UPDATE_NONE:
                return Perform.UPDATE_NONE
            case SushiCredentialsImportUpdateBehavior.UPDATE_NOT_VERIFIED:
                return Perform.UPDATE_NOT_VERIFIED
            case SushiCredentialsImportUpdateBehavior.UPDATE_ALL:
                return Perform.UPDATE_ALL

        raise ValueError(f"Invalid update behavior: {self}")


# Sheet names expected in credentials import XLSX (sheet name → counter version).
CREDENTIAL_SHEET_NAMES_TO_VERSION: Dict[str, int] = {
    "Credentials-COUNTER5": 5,
    "Credentials-COUNTER5.1": 51,
}


class NoCredentialSheetFoundError(ValueError):
    """Raised when an import file has no sheet with an expected credential sheet name."""

    def __init__(self, expected_names: Iterable[str]):
        self.expected_names = sorted(expected_names)
        super().__init__(
            f"No credential sheet found. Expected one of: {', '.join(self.expected_names)}"
        )


class SushiCredentialsImportFile(CreatedUpdatedMixin, SourceFileMixin, models.Model):
    where_to_store = "sushi/import_files"

    # Labels used in the annotated xlsx output
    STATS_LABEL: Dict[str, str] = {
        "added": "Created",
        "diff_updated": "Updated",
        "skipped": "Skipped (no change)",
        "diff_skipped": "Skipped (diff not applied)",
        "error": "Error",
        "empty_customer_id": "Skipped (empty customer id)",
        "duplicates_skipped": "Skipped (duplicate)",
        "report_type_assigned": "Report type assigned",
        "report_type_not_found": "Report type not found",
        "report_type_not_whitelisted": "Report type not whitelisted",
        "report_type_not_assigned": "No report types assigned",
    }
    ANNOTATED_HEADERS = ["import status", "import notes", "credential id", "verified", "broken"]
    STATUS_COLORS = {
        "added": "C6EFCE",
        "diff_updated": "FFEB9C",
        "skipped": "DDDDDD",
        "diff_skipped": "FFC7CE",
        "error": "FFC7CE",
        "empty_customer_id": "DDDDDD",
        "duplicates_skipped": "FFC7CE",
    }

    name = models.CharField(
        max_length=200, blank=True, help_text="Optional short label for this import."
    )
    description = models.TextField(blank=True, help_text="Optional notes about this import.")
    state = models.CharField(
        max_length=32,
        choices=SushiCredentialsImportFileState.choices,
        default=SushiCredentialsImportFileState.NEW,
    )
    organization = models.ForeignKey(
        Organization,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        help_text="If set, all rows are imported for this organization (single-org mode).",
    )
    update_behavior = models.CharField(
        max_length=32,
        choices=SushiCredentialsImportUpdateBehavior.choices,
        default=SushiCredentialsImportUpdateBehavior.UPDATE_NONE,
    )
    preflight_data = models.JSONField(default=dict, blank=True)
    preflight_stats = models.JSONField(default=dict, blank=True)
    import_data = models.JSONField(default=dict, blank=True)
    import_stats = models.JSONField(default=dict, blank=True)
    sushi_credentials = models.ManyToManyField(
        SushiCredentials, through="SushiCredentialsToImportFile"
    )
    annotated_file_preflight = models.FileField(
        upload_to=f"{where_to_store}/annotated_files/", blank=True, null=True
    )
    annotated_file_import = models.FileField(
        upload_to=f"{where_to_store}/annotated_files/", blank=True, null=True
    )

    class Meta:
        verbose_name_plural = "Sushi credentials import files"

    def __str__(self):
        return f"#{self.pk} - {self.name or self.data_file.name}"

    @property
    def update_behavior_object(self) -> SushiCredentialsImportUpdateBehavior:
        return SushiCredentialsImportUpdateBehavior(self.update_behavior)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_sheets_to_process(file_content: bytes) -> List[Worksheet]:
        from openpyxl import load_workbook  # noqa - slow import

        try:
            wb = load_workbook(filename=io.BytesIO(file_content), read_only=True)
        except BadZipFile as e:
            logger.exception("Error loading workbook - not a valid XLSX file")
            raise ValidationError({"data_file": "Not a valid XLSX file"}) from e
        except Exception as e:
            logger.exception("Error loading workbook")
            raise ValidationError({"data_file": f"Error loading workbook: {e}"}) from e
        return [ws for ws in wb.worksheets if ws.title in CREDENTIAL_SHEET_NAMES_TO_VERSION]

    def _read_xlsx_sheets(self) -> List[Tuple[str, List[Dict]]]:
        """
        Open data_file and return [(sheet_name, [row_dicts])].
        Only sheets named in CREDENTIAL_SHEET_NAMES_TO_VERSION are returned.
        Raises NoCredentialSheetFoundError if no such sheet exists.
        """
        position = self.data_file.tell()
        self.data_file.seek(0)
        file_content = self.data_file.read()
        self.data_file.seek(position)

        if not (sheets_to_process := self._get_sheets_to_process(file_content)):
            raise NoCredentialSheetFoundError(CREDENTIAL_SHEET_NAMES_TO_VERSION)

        result = self._sheets_to_result(sheets_to_process)
        return result

    def _sheets_to_result(self, sheets_to_process: List[Worksheet]) -> List[Tuple[str, List[Dict]]]:
        """Convert list of worksheets to [(sheet_name, [row_dicts])]."""
        result = []
        for ws in sheets_to_process:
            headers = [cell.value for cell in ws[1] if cell.value]
            rows = list(ws.iter_rows(min_row=2, values_only=True))
            records = [dict((k, v) for k, v in zip(headers, row, strict=True) if k) for row in rows]
            result.append((ws.title, records))
        return result

    @staticmethod
    def validate_has_credential_sheet(file_content: bytes) -> None:
        """
        Raise NoCredentialSheetFoundError if the workbook has no sheet in
        CREDENTIAL_SHEET_NAMES_TO_VERSION. Used to validate uploads before saving.
        """
        if not SushiCredentialsImportFile._get_sheets_to_process(file_content):
            raise NoCredentialSheetFoundError(CREDENTIAL_SHEET_NAMES_TO_VERSION)

    def _build_annotated_workbook(
        self, row_results: List[Dict], *, include_credential_health: bool = False
    ) -> bytes:
        """
        Copy data_file xlsx, append annotation columns to credential sheets,
        and return the resulting workbook as bytes.
        """
        from openpyxl import load_workbook  # noqa - slow import
        from openpyxl.styles import PatternFill  # noqa - slow import

        original_position = self.data_file.tell()
        self.data_file.seek(0)
        wb = load_workbook(filename=io.BytesIO(self.data_file.read()))
        self.data_file.seek(original_position)

        result_by_tab_row = {(r["tab"], r["row"]): r for r in row_results}

        health_by_cred_id: Dict[int, Dict] = {}
        if include_credential_health:
            linked_cred_ids = list(
                SushiCredentialsToImportFile.objects.filter(
                    import_file=self, sushi_credentials__isnull=False
                ).values_list("sushi_credentials_id", flat=True)
            )
            for cred in SushiCredentials.objects.filter(pk__in=linked_cred_ids).annotate_verified():
                health_by_cred_id[cred.pk] = {
                    "verified": getattr(cred, "verified", False),
                    "broken": cred.broken or "",
                }

        for ws in wb.worksheets:
            if ws.title not in CREDENTIAL_SHEET_NAMES_TO_VERSION:
                continue

            max_col = ws.max_column
            for col_offset, header in enumerate(self.ANNOTATED_HEADERS, start=1):
                ws.cell(row=1, column=max_col + col_offset, value=header)

            for row_idx in range(2, ws.max_row + 1):
                result = result_by_tab_row.get((ws.title, row_idx))
                if result is None:
                    continue

                status = result.get("status", "")
                notes = result.get("notes", "")
                credential_id = result.get("credential_id")

                col = max_col + 1
                ws.cell(row=row_idx, column=col, value=self.STATS_LABEL.get(status, status))
                ws.cell(row=row_idx, column=col + 1, value=notes)
                ws.cell(row=row_idx, column=col + 2, value=credential_id)

                if include_credential_health and credential_id:
                    health = health_by_cred_id.get(credential_id, {})
                    verified = health.get("verified")
                    verified_cell = ws.cell(
                        row=row_idx, column=col + 3, value="Yes" if verified else "No"
                    )
                    verified_cell.fill = PatternFill(
                        fill_type="solid", fgColor="C6EFCE" if verified else "FFC7CE"
                    )
                    ws.cell(row=row_idx, column=col + 4, value=health.get("broken") or "")
                else:
                    ws.cell(row=row_idx, column=col + 3, value="")
                    ws.cell(row=row_idx, column=col + 4, value="")

                if color := self.STATUS_COLORS.get(status):
                    fill = PatternFill(fill_type="solid", fgColor=color)
                    ws.cell(row=row_idx, column=col).fill = fill

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # Public workflow methods
    # ------------------------------------------------------------------

    def run_preflight(self) -> None:
        """
        Dry-run (rolled-back) import pass that records per-row outcomes in
        preflight_data / preflight_stats and generates annotated_file_preflight.
        Sets state to PREFLIGHT; on unexpected error sets PREFLIGHT_FAILED.
        Does NOT commit any credential changes to the database.
        """
        from sushi.logic.data_import import import_sushi_credentials_new  # noqa - circular

        try:
            row_results: list[dict] = []

            def collect_row(result: dict) -> None:
                row_results.append(result)

            perform = self.update_behavior_object.to_perform()

            try:
                with transaction.atomic():
                    sheets = self._read_xlsx_sheets()
                    combined_stats: dict = {}
                    for tab_name, records in sheets:
                        counter_version = CREDENTIAL_SHEET_NAMES_TO_VERSION[tab_name]
                        stats = import_sushi_credentials_new(
                            records,
                            single_org=self.organization,
                            update_credentials=perform,
                            counter_version=counter_version,
                            row_result_callback=collect_row,
                            tab_name=tab_name,
                        )
                        for k, v in stats.items():
                            combined_stats[k] = combined_stats.get(k, 0) + v
                    raise transaction.TransactionManagementError("preflight rollback")
            except transaction.TransactionManagementError:
                pass  # Expected – we always roll back preflight

            self.preflight_data = {"rows": row_results}
            self.preflight_stats = combined_stats

            xlsx_bytes = self._build_annotated_workbook(
                row_results, include_credential_health=False
            )
            fname = f"preflight_{self.pk}.xlsx"
            self.annotated_file_preflight.save(fname, ContentFile(xlsx_bytes), save=False)

            self.state = SushiCredentialsImportFileState.PREFLIGHT
            self.save(
                update_fields=[
                    "preflight_data",
                    "preflight_stats",
                    "annotated_file_preflight",
                    "state",
                ]
            )

        except Exception:
            logger.exception("Preflight failed for import file %s", self.pk)
            self.state = SushiCredentialsImportFileState.PREFLIGHT_FAILED
            self.save(update_fields=["state"])
            raise

    def run_import(self) -> None:
        """
        Run the real import: create/update credentials, link them via
        SushiCredentialsToImportFile, store results, generate annotated file.
        Sets state to IMPORTED; on unexpected error sets IMPORT_FAILED.
        """
        from sushi.logic.data_import import import_sushi_credentials_new  # noqa - circular

        valid_states = (
            SushiCredentialsImportFileState.PREFLIGHT,
            SushiCredentialsImportFileState.IMPORTING,
        )
        if self.state not in valid_states:
            raise ValueError(
                f"Cannot import from state '{self.state}'. "
                f"Expected '{SushiCredentialsImportFileState.PREFLIGHT}'."
            )

        try:
            row_results: list[dict] = []

            def collect_row(result: dict) -> None:
                row_results.append(result)

            perform = self.update_behavior_object.to_perform()

            with transaction.atomic():
                sheets = self._read_xlsx_sheets()
                combined_stats: dict = {}
                for tab_name, records in sheets:
                    counter_version = CREDENTIAL_SHEET_NAMES_TO_VERSION[tab_name]
                    stats = import_sushi_credentials_new(
                        records,
                        single_org=self.organization,
                        update_credentials=perform,
                        counter_version=counter_version,
                        row_result_callback=collect_row,
                        tab_name=tab_name,
                    )
                    for k, v in stats.items():
                        combined_stats[k] = combined_stats.get(k, 0) + v

                to_create = [
                    SushiCredentialsToImportFile(
                        import_file=self,
                        tab=item.get("tab", ""),
                        row=item["row"],
                        sushi_credentials_id=item.get("credential_id"),
                        was_created=bool(item.get("was_created")),
                    )
                    for item in row_results
                ]
                SushiCredentialsToImportFile.objects.bulk_create(
                    to_create,
                    update_conflicts=True,
                    update_fields=["sushi_credentials_id", "was_created"],
                    unique_fields=["import_file", "tab", "row"],
                )

            self.import_data = {"rows": row_results}
            self.import_stats = combined_stats

            xlsx_bytes = self._build_annotated_workbook(row_results, include_credential_health=True)
            fname = f"import_{self.pk}.xlsx"
            self.annotated_file_import.save(fname, ContentFile(xlsx_bytes), save=False)

            self.state = SushiCredentialsImportFileState.IMPORTED
            self.save(
                update_fields=["import_data", "import_stats", "annotated_file_import", "state"]
            )

        except Exception:
            logger.exception("Import failed for import file %s", self.pk)
            self.state = SushiCredentialsImportFileState.IMPORT_FAILED
            self.save(update_fields=["state"])
            raise

    def generate_annotated_file(self) -> "Optional[bytes]":
        """
        Regenerate annotated_file_import with current credential health data.
        Uses existing import_data for row results; saves and returns the xlsx bytes.
        Returns None if the import has not been run yet.
        """
        if not self.import_data:
            return None

        row_results = self.import_data.get("rows", [])
        xlsx_bytes = self._build_annotated_workbook(row_results, include_credential_health=True)
        fname = f"import_{self.pk}.xlsx"
        self.annotated_file_import.save(fname, ContentFile(xlsx_bytes), save=True)
        return xlsx_bytes


class SushiCredentialsToImportFile(CreatedUpdatedMixin, models.Model):
    import_file = models.ForeignKey(SushiCredentialsImportFile, on_delete=models.CASCADE)
    tab = models.CharField(max_length=255)
    row = models.PositiveIntegerField()
    sushi_credentials = models.ForeignKey(SushiCredentials, null=True, on_delete=models.SET_NULL)
    was_created = models.BooleanField(
        default=False,
        help_text="True if the credential was created by this import (vs. pre-existing match).",
    )

    class Meta:
        constraints = (
            UniqueConstraint(
                fields=["import_file", "tab", "row"], name="unique_import_file_tab_row"
            ),
        )
        verbose_name_plural = "Sushi credentials to import files"

    def __str__(self):
        return f"{self.tab} / {self.row} / {self.sushi_credentials or 'Unassigned'}"
