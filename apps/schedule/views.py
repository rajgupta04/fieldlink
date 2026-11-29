"""Views for browsing projects, filtering activities, and importing schedules."""

from __future__ import annotations

from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.analytics.progress import compute_activity_metrics
from config.permissions import ROLE_PLANNER, ROLE_PROJECT_MANAGER, role_required

from .importers import ScheduleImportError, import_msproject_xml, import_schedule_csv
from .models import Activity, Project, WBSNode


@login_required
def project_list(request):
    """List all projects with quick counts."""
    projects = Project.objects.prefetch_related("activities", "wbs").all()
    return render(request, "schedule/project_list.html", {"projects": projects})


@login_required
def activity_list(request, project_id: int):
    """Display project activities with optional section (WBS) and work_type filters."""
    project = get_object_or_404(Project, pk=project_id)
    wbs_id = request.GET.get("wbs", "").strip()
    work_type = request.GET.get("work_type", "").strip()

    activities_qs = (
        Activity.objects.filter(project=project)
        .select_related("wbs")
        .with_actual_qty()
        .order_by("planned_start", "code")
    )
    if wbs_id:
        activities_qs = activities_qs.filter(wbs_id=wbs_id)
    if work_type:
        activities_qs = activities_qs.filter(work_type=work_type)

    as_of = date.fromisoformat(getattr(settings, "DEMO_AS_OF_DATE", date.today().isoformat()))
    rows = []
    for act in activities_qs:
        metrics = compute_activity_metrics(
            planned_qty=float(act.planned_qty),
            actual_qty=float(act.actual_qty),
            weight=float(act.weight),
            planned_start=act.planned_start,
            planned_finish=act.planned_finish,
            as_of_date=as_of,
            amber_threshold_pts=settings.DELAY_AMBER_THRESHOLD_PTS,
            red_threshold_pts=settings.DELAY_RED_THRESHOLD_PTS,
        )
        rows.append({"activity": act, "metrics": metrics})

    context = {
        "project": project,
        "rows": rows,
        "wbs_nodes": WBSNode.objects.filter(project=project).order_by("code"),
        "work_types": Activity.WorkType.choices,
        "selected_wbs": wbs_id,
        "selected_work_type": work_type,
        "as_of_date": as_of,
    }
    if request.headers.get("HX-Request"):
        return render(request, "schedule/partials/activity_table.html", context)
    return render(request, "schedule/activity_list.html", context)


@role_required(ROLE_PLANNER, ROLE_PROJECT_MANAGER)
@require_http_methods(["GET", "POST"])
def import_schedule_view(request, project_id: int):
    """Upload a CSV (plus optional dependencies CSV) or MS Project XML schedule."""
    project = get_object_or_404(Project, pk=project_id)
    if request.method == "POST":
        schedule_file = request.FILES.get("schedule_file")
        deps_file = request.FILES.get("deps_file")
        replace_existing = request.POST.get("replace_existing") == "on"

        if not schedule_file:
            messages.error(request, "Please select a schedule CSV or MS Project XML file.")
            return redirect("schedule:import", project_id=project.id)

        try:
            if schedule_file.name.lower().endswith(".xml"):
                res = import_msproject_xml(project, schedule_file)
            else:
                res = import_schedule_csv(
                    project,
                    schedule_file,
                    deps_file=deps_file,
                    replace_existing=replace_existing,
                )
            messages.success(
                request,
                f"Import complete: {res.activities_created} created, "
                f"{res.activities_updated} updated, {res.dependencies_created} dependencies added.",
            )
            return redirect("schedule:activity_list", project_id=project.id)
        except ScheduleImportError as exc:
            messages.error(request, f"Import failed: {exc}")

    return render(request, "schedule/import_form.html", {"project": project})
