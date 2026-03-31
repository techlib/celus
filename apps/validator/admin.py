from django.contrib import admin

from .models import ValidatorAPIKey


@admin.register(ValidatorAPIKey)
class ValidatorAPIKeyAdmin(admin.ModelAdmin):
    list_display = ["user", "created", "last_modified"]
    search_fields = ["user__email", "user__username"]
    readonly_fields = ["created", "last_modified"]
