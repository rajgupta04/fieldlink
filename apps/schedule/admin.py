"""Admin registrations for schedule models."""

from django.contrib import admin

from .models import Activity, Dependency, Project, WBSNode


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "project_type", "start_date", "end_date", "total_length_m")
    search_fields = ("name",)


@admin.register(WBSNode)
class WBSNodeAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "project", "parent")
    list_filter = ("project",)
    search_fields = ("code", "name")


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "wbs",
        "work_type",
        "unit",
        "planned_qty",
        "weight",
        "planned_start",
        "planned_finish",
        "start_chainage_m",
        "end_chainage_m",
    )
    list_filter = ("project", "work_type", "wbs")
    search_fields = ("code", "name")


@admin.register(Dependency)
class DependencyAdmin(admin.ModelAdmin):
    list_display = ("predecessor", "successor", "lag_days")
    list_filter = ("predecessor__project",)
    search_fields = ("predecessor__code", "successor__code")
