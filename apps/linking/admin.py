"""Admin registration for LinkCandidate."""

from django.contrib import admin

from .models import LinkCandidate


@admin.register(LinkCandidate)
class LinkCandidateAdmin(admin.ModelAdmin):
    list_display = ("id", "entry", "activity", "rank", "score")
    list_filter = ("rank",)
    search_fields = ("entry__raw_text", "activity__code")
