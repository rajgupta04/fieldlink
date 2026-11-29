"""Views for capturing field updates and managing the linking review queue."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.linking.service import confirm_entry_link, process_progress_entry
from apps.schedule.models import Activity, Project

from .forms import ProgressEntryForm
from .models import ProgressEntry


def _get_submitter(request):
    if request.user.is_authenticated:
        return request.user
    User = get_user_model()
    user, _ = User.objects.get_or_create(
        username="site_engineer",
        defaults={"first_name": "Site", "last_name": "Engineer"},
    )
    return user


@require_http_methods(["GET", "POST"])
def entry_create(request):
    """Capture a new field update and run the extraction + linking pipeline."""
    initial = {}
    first_project = Project.objects.first()
    if first_project:
        initial["project"] = first_project

    if request.method == "POST":
        form = ProgressEntryForm(request.POST, request.FILES, initial=initial)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.submitted_by = _get_submitter(request)
            entry.save()
            process_progress_entry(entry)

            if entry.link_status == ProgressEntry.LinkStatus.AUTO and entry.activity:
                messages.success(
                    request,
                    f"Auto-linked to {entry.activity.code} ({entry.activity.name}) "
                    f"with confidence {entry.link_confidence:.0%}.",
                )
            else:
                messages.warning(
                    request,
                    "Confidence below auto-link threshold — queued for human review.",
                )
            if request.headers.get("HX-Request"):
                entry.refresh_from_db()
                return render(
                    request,
                    "capture/partials/entry_submission_result.html",
                    {
                        "entry": entry,
                        "candidates": entry.candidates.select_related("activity").all()[:3],
                        "all_activities": Activity.objects.filter(project=entry.project),
                    },
                )
            return redirect("capture:entry_list")
    else:
        form = ProgressEntryForm(initial=initial)

    recent_entries = (
        ProgressEntry.objects.select_related("activity", "project")
        .prefetch_related("candidates__activity")[:8]
    )
    return render(
        request,
        "capture/entry_form.html",
        {"form": form, "recent_entries": recent_entries},
    )


def entry_list(request):
    """List captured entries with HTMX status filtering and review queue."""
    status = request.GET.get("status", "").strip()
    entries_qs = (
        ProgressEntry.objects.select_related("activity", "project", "submitted_by")
        .prefetch_related("candidates__activity")
        .order_by("-report_date", "-created_at")
    )
    if status:
        entries_qs = entries_qs.filter(link_status=status)

    entries = list(entries_qs)
    project_ids = {e.project_id for e in entries}
    activities_by_project: dict[int, list[Activity]] = {}
    for pid in project_ids:
        activities_by_project[pid] = list(
            Activity.objects.filter(project_id=pid).order_by("code")
        )

    for e in entries:
        e.project_activities = activities_by_project.get(e.project_id, [])

    context = {
        "entries": entries,
        "selected_status": status,
        "status_choices": ProgressEntry.LinkStatus.choices,
        "pending_count": ProgressEntry.objects.filter(
            link_status=ProgressEntry.LinkStatus.PENDING
        ).count(),
    }
    if request.headers.get("HX-Request"):
        return render(request, "capture/partials/entry_rows.html", context)
    return render(request, "capture/entry_list.html", context)


@require_POST
def entry_link(request, entry_id: int):
    """Confirm, reassign, or reject a ProgressEntry link via HTMX or form POST."""
    entry = get_object_or_404(ProgressEntry, pk=entry_id)
    action = request.POST.get("action", "confirm")

    if action == "reject":
        entry.activity = None
        entry.link_status = ProgressEntry.LinkStatus.REJECTED
        entry.save(update_fields=["activity", "link_status"])
    else:
        activity_id = request.POST.get("activity_id")
        activity = get_object_or_404(Activity, pk=activity_id, project=entry.project)
        raw_qty = (request.POST.get("quantity") or "").strip()
        qty = None
        if raw_qty:
            try:
                qty = Decimal(raw_qty)
            except InvalidOperation:
                qty = entry.quantity
        unit = (request.POST.get("unit") or "").strip() or None
        confirm_entry_link(entry, activity, quantity=qty, unit=unit)

    entry.refresh_from_db()
    entry.project_activities = list(
        Activity.objects.filter(project_id=entry.project_id).order_by("code")
    )
    if request.headers.get("HX-Request"):
        return render(request, "capture/partials/entry_card.html", {"entry": entry})
    messages.success(request, f"Updated entry #{entry.id} ({entry.get_link_status_display()}).")
    return redirect("capture:entry_list")
