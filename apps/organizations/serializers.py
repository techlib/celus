from django.conf import settings
from rest_framework.fields import BooleanField, CharField
from rest_framework.serializers import ModelSerializer, Serializer

from .models import Organization, OrganizationAltName


class OrganizationSerializer(ModelSerializer):
    is_admin = BooleanField(read_only=True)
    is_member = BooleanField(read_only=True)

    class Meta:
        model = Organization
        fields = (
            "pk",
            "ext_id",
            "short_name",
            "name",
            "description",
            "internal_id",
            "ico",
            "parent",
            "is_admin",
            "is_member",
            "is_raw_data_import_enabled",
        ) + tuple("name_" + lang[0] for lang in settings.LANGUAGES)


class OrganizationSimpleSerializer(ModelSerializer):
    name = CharField(max_length=100)

    class Meta:
        model = Organization
        fields = ("name", "url")


class OrganizationShortSerializer(ModelSerializer):
    class Meta:
        model = Organization
        fields = ("pk", "short_name", "name")


class OrganizationAltNameSerializer(ModelSerializer):
    class Meta:
        model = OrganizationAltName
        fields = ("pk", "name")


class HarvestReportSerializer(Serializer):
    enabled = BooleanField(required=True)


class GroupedHarvestReportSerializer(HarvestReportSerializer):
    pass


class OrganizationEditSerializer(ModelSerializer):
    class Meta:
        model = Organization
        fields = ("description",)


class OrganizationListSerializer(ModelSerializer):
    is_admin = BooleanField(read_only=True)
    is_member = BooleanField(read_only=True)
    send_harvest_reports = BooleanField(read_only=True)
    alt_names = OrganizationAltNameSerializer(
        source="organizationaltname_set", many=True, read_only=True
    )

    class Meta:
        model = Organization
        fields = (
            "pk",
            "ext_id",
            "short_name",
            "name",
            "description",
            "alt_names",
            "internal_id",
            "ico",
            "parent",
            "is_admin",
            "is_member",
            "is_raw_data_import_enabled",
            "send_harvest_reports",
        ) + tuple("name_" + lang[0] for lang in settings.LANGUAGES)
