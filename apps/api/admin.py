from django.contrib import admin
from rest_framework_api_key.admin import APIKeyModelAdmin
from rest_framework_api_key.models import APIKey

from .models import OrganizationAPIKey

# unregister the default APIKey model, so that it isn't shown together with our custom model
try:
    admin.site.unregister(APIKey)
except admin.sites.NotRegistered:
    pass


@admin.register(OrganizationAPIKey)
class OrganizationAPIKeyAdmin(APIKeyModelAdmin):
    list_display = [*APIKeyModelAdmin.list_display, "organization", "integration"]
    search_fields = [
        *APIKeyModelAdmin.search_fields,
        "organization__name",
        "integration__short_name",
    ]
    list_filter = [*APIKeyModelAdmin.list_filter, "integration"]
