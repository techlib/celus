from typing import TYPE_CHECKING

from core.models import DataSource, User
from core.validators import ISNI_LENGTH, ROR_LENGTH, isni_validator, ror_validator
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, QuerySet, UniqueConstraint
from django.utils.translation import gettext as _
from mptt.fields import TreeForeignKey
from mptt.models import MPTTModel
from publications.logic.validation import normalize_author_id
from pycountry import countries, subdivisions

COUNTRIES = [(e.alpha_2, f"({e.alpha_2}) {_(e.name)}") for e in countries]

STATES = [(e.code, f"({e.country_code}) {_(e.name)}") for e in subdivisions if e.type == "State"]

if TYPE_CHECKING:
    from logs.models import InterestConfig, InterestProfile


class Organization(MPTTModel):
    ext_id = models.PositiveIntegerField(
        unique=True, help_text="object ID taken from EMRS", null=True, default=None, blank=True
    )
    parent = TreeForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )
    ico = models.PositiveIntegerField(
        help_text="Business registration number", null=True, blank=True
    )
    internal_id = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True,
        help_text="special ID used for internal purposes",
    )
    name = models.CharField(max_length=250)
    short_name = models.CharField(max_length=100)
    url = models.URLField(blank=True)
    fte = models.PositiveIntegerField(
        help_text="Last available FTE number for organization", default=0
    )
    address = models.JSONField(default=dict, blank=True)
    source = models.ForeignKey(
        "core.DataSource",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="defined_organizations",
    )
    users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="UserOrganization", related_name="organizations"
    )
    platforms = models.ManyToManyField("publications.Platform", through="logs.OrganizationPlatform")
    created = models.DateTimeField(auto_now_add=True)
    last_modified = models.DateTimeField(auto_now=True)
    raw_data_import_enabled = models.BooleanField(default=False)
    country = models.CharField(choices=COUNTRIES, max_length=6, blank=True, default="")
    state = models.CharField(choices=STATES, max_length=6, blank=True, default="")
    ror = models.CharField(
        max_length=ROR_LENGTH, validators=[ror_validator], blank=True, default=""
    )
    isni = models.CharField(
        max_length=ISNI_LENGTH, validators=[isni_validator], default="", blank=True
    )
    description = models.TextField(
        blank=True, default="", help_text="Text description of the organization"
    )

    class Meta:
        ordering = ("name",)
        unique_together = (("ico", "level"),)  # duplicated ico can only be between parent and child
        verbose_name = _("Organization")
        constraints = (
            models.UniqueConstraint(
                fields=("short_name",),
                condition=models.Q(source__isnull=True),
                name="organization_unique_global_shortname",
            ),
            models.UniqueConstraint(
                fields=("short_name", "source"),
                name="organization_unique_short_name_source",
                condition=models.Q(
                    ext_id__isnull=True
                ),  # external organizations might have empty short_name
            ),
        )

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.isni = normalize_author_id(self.isni.strip())
        self.ror = self.ror.strip()
        if self.country:
            if self.state not in [
                e.code for e in subdivisions if e.type == "State" and e.country_code == self.country
            ]:
                self.state = ""
        else:
            self.state = ""
        return super().save(*args, **kwargs)

    @property
    def is_raw_data_import_enabled(self) -> bool:
        if settings.ENABLE_RAW_DATA_IMPORT == "All":
            return True
        elif settings.ENABLE_RAW_DATA_IMPORT == "PerOrg":
            return self.raw_data_import_enabled
        return False

    @property
    def is_master_organization(self) -> bool:
        return self.internal_id in settings.MASTER_ORGANIZATIONS

    @property
    def datahub_enabled_since(self):
        return min(
            (
                export.created
                for export in self.access_log_exports.all()
                if export.enabled and export.integration_id is None
            ),
            default=None,
        )

    def get_interest_config(self) -> "InterestConfig":
        if hasattr(self, "interest_config"):
            return self.interest_config

        from logs.models import InterestConfig

        return InterestConfig.objects.default()

    def get_interest_profile(self) -> "InterestProfile":
        return self.get_interest_config().interest_profile

    def get_or_create_private_source(self):
        def_name = DataSource.create_default_short_name(None, self.name)
        return DataSource.objects.get_or_create(
            organization=self, type=DataSource.TYPE_ORGANIZATION, defaults={"short_name": def_name}
        )[0]

    def validate_unique(self, exclude=None):
        super().validate_unique(exclude)
        qs = Organization.objects.filter(source=self.source, short_name=self.short_name)
        if self.pk:
            qs = qs.exclude(pk=self.pk)

        if qs.exists():
            raise ValidationError(
                _("Organization with short name '%(short_name)s' already exists.")
                % {"short_name": self.short_name}
            )

        if altname := OrganizationAltName.objects.filter(
            Q(name__iexact=self.short_name)
            | Q(name__iexact=self.name_en)
            | Q(name__iexact=self.name_cs)
        ).last():
            raise ValidationError(
                _("An alias for organization {org} clashes with one of organization names.")
                % {"org": altname.organization}
            )

    def admins(self, include_superusers=False) -> QuerySet[User]:
        """
        Returns queryset of users that are admins of this organization. If include_superusers is
        True, it also includes superusers and master admins.
        :param include_superusers:
        :return:
        """
        q_direct_admins = Q(userorganization__organization=self, userorganization__is_admin=True)
        if include_superusers:
            return (
                User.objects.filter(q_direct_admins) | User.objects.filter_consortium_admins()
            ).distinct()
        return User.objects.filter(q_direct_admins).distinct()


class OrganizationAltName(models.Model):
    """
    Represents an alternative name for an organization. It is mostly useful for data import when
    trying to match organization with an ID in imported document
    """

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    name = models.CharField(max_length=250)
    source = models.ForeignKey("core.DataSource", on_delete=models.SET_NULL, null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    last_modified = models.DateTimeField(auto_now=True)

    class Meta:
        # the following make name and source unique together even if source is NULL which is not
        # the case when simply using unique_together
        # The idea here is that you can only have one name mapped to one Organization,
        # on the other hand, if different organizations create their own alt-names using
        # their organization source, it should be allowed because we will take this into account
        # when importing data.
        constraints = [
            UniqueConstraint(fields=["name", "source"], name="name_source_not_null"),
            UniqueConstraint(fields=["name"], condition=Q(source=None), name="name_source_null"),
        ]

        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def validate_unique(self, exclude=None):
        res = super().validate_unique(exclude)

        if (
            OrganizationAltName.objects.exclude(pk=self.pk)
            .filter(source=self.source, name=self.name)
            .exists()
        ):
            raise ValidationError({"name": f"name {self.name} is already used"})
        if (
            org := Organization.objects.filter(source=self.source)
            .filter(
                Q(short_name__iexact=self.name)
                | Q(name_en__iexact=self.name)
                | Q(name_cs__iexact=self.name)
            )
            .first()
        ):
            raise ValidationError({"name": f"name clashes with organization {org}"})

        return res


class UserOrganization(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    is_admin = models.BooleanField(default=False)
    can_impersonate = models.BooleanField(default=False)
    source = models.ForeignKey("core.DataSource", on_delete=models.SET_NULL, null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    last_modified = models.DateTimeField(auto_now=True)
    send_harvest_reports = models.BooleanField(
        help_text="If checked harvest report per oganization will be sent", default=False
    )

    class Meta:
        constraints = [
            UniqueConstraint(fields=["user", "organization"], name="unique_user_organization"),
            CheckConstraint(
                condition=~(models.Q(is_admin=False) & models.Q(can_impersonate=True)),
                name="user_org_non_admins_cant_impersonate",
            ),
        ]

    def __str__(self):
        return f"{self.organization} / {self.user}"

    def save(self, *args, **kwargs):
        self.can_impersonate = self.can_impersonate and self.is_admin
        return super().save(*args, **kwargs)
