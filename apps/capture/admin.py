"""Admin registration for ProgressEntry."""

from django.contrib import admin

from .models import ProgressEntry


@admin.register(ProgressEntry)
class ProgressEntryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "report_date",
        "project",
        "link_status",
        "activity",
        "quantity",
        "unit",
        "link_confidence",
        "extraction_method",
    )
    list_filter = ("project", "link_status", "extraction_method", "report_date")
    search_fields = ("raw_text", "activity__code", "activity__name")
    readonly_fields = ("extracted", "created_at")
