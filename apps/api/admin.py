from django.contrib import admin
from rest_framework_api_key.admin import APIKeyModelAdmin

from api.models import OrganizationAPIKey


@admin.register(OrganizationAPIKey)
class OrganizationAPIKeyAdmin(APIKeyModelAdmin):
    list_display = [*APIKeyModelAdmin.list_display, "organization", "integration"]
    search_fields = [
        *APIKeyModelAdmin.search_fields,
        "organization__name",
        "integration__short_name",
    ]
    list_filter = [*APIKeyModelAdmin.list_filter, "integration"]
