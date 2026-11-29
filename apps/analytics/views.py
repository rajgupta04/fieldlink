"""Dashboard views, JSON analytics endpoints, and live simulation action."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.capture.models import ProgressEntry
from apps.schedule.models import Activity, Dependency, Project
from config.permissions import ROLE_PLANNER, ROLE_PROJECT_MANAGER, role_required

from .forecast import (
    ActivityForecastNode,
    compute_forecast_finish,
    compute_productivity,
    propagate_delays,
)
from .progress import (
    ActivityProgressInput,
    compute_activity_metrics,
    compute_project_summary,
    compute_s_curve,
)


def _get_as_of_date(request) -> date:
    raw = request.GET.get("as_of")
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    default_iso = getattr(settings, "DEMO_AS_OF_DATE", date.today().isoformat())
    return date.fromisoformat(default_iso)


def _get_project(request) -> Project | None:
    pid = request.GET.get("project") or request.POST.get("project")
    if pid:
        return Project.objects.filter(pk=pid).first()
    return Project.objects.first()


def _build_activity_rows(project: Project, as_of: date):
    activities = list(
        Activity.objects.filter(project=project)
        .select_related("wbs")
        .with_actual_qty()
        .order_by("planned_start", "code")
    )
    entries = list(
        ProgressEntry.objects.filter(
            project=project,
            link_status__in=[
                ProgressEntry.LinkStatus.AUTO,
                ProgressEntry.LinkStatus.CONFIRMED,
            ],
            activity__isnull=False,
            quantity__isnull=False,
        ).values_list("activity_id", "report_date", "quantity")
    )
    entries_by_act: dict[int, list[tuple[date, float]]] = {}
    for act_id, rdate, qty in entries:
        entries_by_act.setdefault(act_id, []).append((rdate, float(qty)))

    lookback = getattr(settings, "FORECAST_LOOKBACK_DAYS", 7)
    amber_pts = getattr(settings, "DELAY_AMBER_THRESHOLD_PTS", 10.0)
    red_pts = getattr(settings, "DELAY_RED_THRESHOLD_PTS", 20.0)

    inputs: list[ActivityProgressInput] = []
    rows = []
    forecast_nodes: list[ActivityForecastNode] = []

    for act in activities:
        actual_qty = float(act.actual_qty or Decimal("0"))
        planned_qty = float(act.planned_qty)
        inp = ActivityProgressInput(
            id=act.id,
            code=act.code,
            name=act.name,
            wbs_name=act.wbs.name,
            unit=act.unit,
            planned_qty=planned_qty,
            actual_qty=actual_qty,
            weight=float(act.weight),
            planned_start=act.planned_start,
            planned_finish=act.planned_finish,
        )
        inputs.append(inp)

        metrics = compute_activity_metrics(
            planned_qty=planned_qty,
            actual_qty=actual_qty,
            weight=float(act.weight),
            planned_start=act.planned_start,
            planned_finish=act.planned_finish,
            as_of_date=as_of,
            amber_threshold_pts=amber_pts,
            red_threshold_pts=red_pts,
        )
        prod = compute_productivity(entries_by_act.get(act.id, []), as_of, lookback_days=lookback)
        forecast = compute_forecast_finish(
            remaining_qty=metrics.remaining_qty,
            productivity_per_day=prod,
            as_of_date=as_of,
            planned_finish=act.planned_finish,
        )
        effective_finish = forecast.forecast_finish or act.planned_finish
        if effective_finish < act.planned_finish and metrics.remaining_qty > 0:
            effective_finish = act.planned_finish

        forecast_nodes.append(
            ActivityForecastNode(
                id=act.id,
                code=act.code,
                planned_start=act.planned_start,
                planned_finish=act.planned_finish,
                forecast_finish=effective_finish,
            )
        )
        rows.append(
            {
                "activity": act,
                "actual_qty": actual_qty,
                "metrics": metrics,
                "forecast": forecast,
            }
        )

    deps = list(
        Dependency.objects.filter(predecessor__project=project).values_list(
            "predecessor_id", "successor_id", "lag_days"
        )
    )
    propagated = propagate_delays(forecast_nodes, deps)
    for r in rows:
        r["propagated"] = propagated.get(r["activity"].id)

    summary = compute_project_summary(
        inputs,
        as_of,
        amber_threshold_pts=amber_pts,
        red_threshold_pts=red_pts,
    )
    return rows, inputs, summary, entries


def dashboard(request):
    """Main control-tower dashboard with KPIs, S-curve, Gantt, and delay alerts."""
    project = _get_project(request)
    projects = Project.objects.all()
    if not project:
        return render(
            request,
            "analytics/dashboard.html",
            {"project": None, "projects": projects},
        )

    as_of = _get_as_of_date(request)
    rows, _inputs, summary, _entries = _build_activity_rows(project, as_of)

    severity_order = {"red": 0, "amber": 1, "green": 2}
    delayed_rows = sorted(
        [r for r in rows if r["metrics"].flag in ("red", "amber")],
        key=lambda r: (severity_order[r["metrics"].flag], -r["metrics"].variance_pts),
    )

    pending_count = ProgressEntry.objects.filter(
        project=project, link_status=ProgressEntry.LinkStatus.PENDING
    ).count()
    total_entries = ProgressEntry.objects.filter(project=project).count()

    return render(
        request,
        "analytics/dashboard.html",
        {
            "project": project,
            "projects": projects,
            "as_of_date": as_of,
            "summary": summary,
            "delayed_rows": delayed_rows,
            "rows": rows,
            "pending_count": pending_count,
            "total_entries": total_entries,
        },
    )


def s_curve_json(request):
    """Return planned vs. actual cumulative S-curve JSON series."""
    project = _get_project(request)
    if not project:
        return JsonResponse({"labels": [], "planned": [], "actual": []})

    as_of = _get_as_of_date(request)
    _rows, inputs, _summary, entries = _build_activity_rows(project, as_of)
    entry_points = [(rdate, act_id, float(qty)) for act_id, rdate, qty in entries]
    series = compute_s_curve(
        inputs,
        entry_points,
        project.start_date,
        project.end_date,
        as_of,
    )
    return JsonResponse(series)


def gantt_json(request):
    """Return frappe-gantt formatted tasks with baseline dates, progress %, and delay class."""
    project = _get_project(request)
    if not project:
        return JsonResponse({"tasks": []})

    as_of = _get_as_of_date(request)
    rows, _inputs, _summary, _entries = _build_activity_rows(project, as_of)

    deps_by_succ: dict[int, list[str]] = {}
    for pred_code, succ_id in Dependency.objects.filter(
        predecessor__project=project
    ).values_list("predecessor__code", "successor_id"):
        deps_by_succ.setdefault(succ_id, []).append(pred_code)

    tasks = []
    for r in rows:
        act = r["activity"]
        m = r["metrics"]
        is_active = (act.planned_start <= as_of <= act.planned_finish) or m.flag in (
            "amber",
            "red",
        )
        tasks.append(
            {
                "id": act.code,
                "activity_id": act.id,
                "wbs_code": act.wbs.code,
                "is_active": is_active,
                "name": f"{act.code} · {act.name}",
                "start": act.planned_start.isoformat(),
                "end": act.planned_finish.isoformat(),
                "progress": round(m.actual_pct, 1),
                "planned_pct": round(m.planned_pct, 1),
                "variance_pts": m.variance_pts,
                "flag": m.flag,
                "dependencies": ",".join(deps_by_succ.get(act.id, [])),
                "custom_class": f"gantt-{m.flag}",
            }
        )

    return JsonResponse({"tasks": tasks, "as_of": as_of.isoformat()})


def delays_endpoint(request):
    """Return delay alerts (HTML partial for HTMX polling, or JSON)."""
    project = _get_project(request)
    if not project:
        if request.headers.get("HX-Request"):
            return render(request, "analytics/partials/delay_alerts.html", {"delayed_rows": []})
        return JsonResponse({"alerts": []})

    as_of = _get_as_of_date(request)
    rows, _inputs, summary, _entries = _build_activity_rows(project, as_of)
    severity_order = {"red": 0, "amber": 1, "green": 2}
    delayed_rows = sorted(
        [r for r in rows if r["metrics"].flag in ("red", "amber")],
        key=lambda r: (severity_order[r["metrics"].flag], -r["metrics"].variance_pts),
    )

    if request.headers.get("HX-Request"):
        return render(
            request,
            "analytics/partials/delay_alerts.html",
            {
                "project": project,
                "delayed_rows": delayed_rows,
                "as_of_date": as_of,
                "summary": summary,
            },
        )

    alerts = [
        {
            "activity_id": r["activity"].id,
            "code": r["activity"].code,
            "name": r["activity"].name,
            "wbs": r["activity"].wbs.name,
            "flag": r["metrics"].flag,
            "planned_pct": r["metrics"].planned_pct,
            "actual_pct": r["metrics"].actual_pct,
            "variance_pts": r["metrics"].variance_pts,
            "forecast_finish": (
                r["forecast"].forecast_finish.isoformat()
                if r["forecast"].forecast_finish
                else None
            ),
            "forecast_delay_days": r["forecast"].forecast_delay_days,
            "propagated_slip_days": (
                r["propagated"].slip_days if r["propagated"] else 0
            ),
        }
        for r in delayed_rows
    ]
    return JsonResponse({"alerts": alerts})


def activity_detail_json(request, activity_id: int):
    """Return detailed activity progress, forecast, and linked entries."""
    act = get_object_or_404(Activity.objects.select_related("wbs", "project"), pk=activity_id)
    as_of = _get_as_of_date(request)

    entries = list(
        ProgressEntry.objects.filter(
            activity=act,
            link_status__in=[
                ProgressEntry.LinkStatus.AUTO,
                ProgressEntry.LinkStatus.CONFIRMED,
            ],
        ).order_by("-report_date", "-created_at")
    )
    actual_qty = sum(float(e.quantity or 0) for e in entries)
    metrics = compute_activity_metrics(
        planned_qty=float(act.planned_qty),
        actual_qty=actual_qty,
        weight=float(act.weight),
        planned_start=act.planned_start,
        planned_finish=act.planned_finish,
        as_of_date=as_of,
        amber_threshold_pts=getattr(settings, "DELAY_AMBER_THRESHOLD_PTS", 10.0),
        red_threshold_pts=getattr(settings, "DELAY_RED_THRESHOLD_PTS", 20.0),
    )
    prod = compute_productivity(
        [(e.report_date, float(e.quantity or 0)) for e in entries],
        as_of,
        lookback_days=getattr(settings, "FORECAST_LOOKBACK_DAYS", 7),
    )
    forecast = compute_forecast_finish(
        remaining_qty=metrics.remaining_qty,
        productivity_per_day=prod,
        as_of_date=as_of,
        planned_finish=act.planned_finish,
    )

    data = {
        "id": act.id,
        "code": act.code,
        "name": act.name,
        "wbs": act.wbs.name,
        "work_type": act.get_work_type_display(),
        "chainage": act.chainage_label,
        "unit": act.unit,
        "planned_qty": float(act.planned_qty),
        "actual_qty": round(actual_qty, 2),
        "planned_start": act.planned_start.isoformat(),
        "planned_finish": act.planned_finish.isoformat(),
        "actual_pct": metrics.actual_pct,
        "planned_pct": metrics.planned_pct,
        "variance_pts": metrics.variance_pts,
        "spi": metrics.spi,
        "flag": metrics.flag,
        "productivity_per_day": forecast.productivity_per_day,
        "forecast_finish": (
            forecast.forecast_finish.isoformat() if forecast.forecast_finish else None
        ),
        "forecast_delay_days": forecast.forecast_delay_days,
        "entries": [
            {
                "id": e.id,
                "report_date": e.report_date.isoformat(),
                "raw_text": e.raw_text,
                "quantity": float(e.quantity) if e.quantity is not None else None,
                "unit": e.unit,
                "link_status": e.link_status,
                "link_confidence": e.link_confidence,
                "photo_url": e.photo.url if e.photo else None,
            }
            for e in entries
        ],
    }

    if request.headers.get("HX-Request"):
        return render(request, "analytics/partials/activity_detail_panel.html", {"detail": data})
    return JsonResponse(data)


@role_required(ROLE_PLANNER, ROLE_PROJECT_MANAGER)
@require_POST
def simulate_day_view(request):
    """Inject a batch of synthetic daily site updates for live demo."""
    User = get_user_model()
    if not User.objects.filter(username="site_engineer").exists():
        User.objects.create(username="site_engineer", first_name="Site", last_name="Engineer")
    call_command("simulate_day")
    messages.success(
        request,
        "Simulated a fresh day of site updates (auto-linked + queued items added).",
    )
    return redirect("analytics:dashboard")
