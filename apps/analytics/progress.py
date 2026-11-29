"""Pure-Python progress, variance, SPI, delay-flag, and S-curve calculations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class ActivityProgressInput:
    id: int
    code: str
    name: str
    wbs_name: str
    unit: str
    planned_qty: float
    actual_qty: float
    weight: float
    planned_start: date
    planned_finish: date


@dataclass(frozen=True)
class ActivityProgress:
    actual_pct: float
    planned_pct: float
    variance_pts: float
    spi: float | None
    flag: str
    remaining_qty: float


@dataclass(frozen=True)
class ProjectProgressSummary:
    actual_pct: float
    planned_pct: float
    variance_pts: float
    spi: float | None
    flag: str
    green_count: int
    amber_count: int
    red_count: int


def compute_activity_actual_pct(actual_qty: float, planned_qty: float) -> float:
    """Compute activity actual completion fraction clamped to [0.0, 1.0]."""
    if planned_qty <= 0:
        return 0.0
    return round(min(max(actual_qty, 0.0) / planned_qty, 1.0), 4)


def compute_activity_planned_pct(
    planned_start: date,
    planned_finish: date,
    as_of_date: date,
) -> float:
    """Linear baseline planned completion fraction clamped to [0.0, 1.0]."""
    if as_of_date < planned_start:
        return 0.0
    if as_of_date >= planned_finish:
        return 1.0
    total_days = (planned_finish - planned_start).days
    if total_days <= 0:
        return 1.0
    elapsed = (as_of_date - planned_start).days
    return round(min(max(elapsed / total_days, 0.0), 1.0), 4)


def compute_delay_flag(
    variance_pts: float,
    amber_threshold_pts: float = 10.0,
    red_threshold_pts: float = 20.0,
) -> str:
    """Classify schedule variance (planned% - actual% in percentage points)."""
    if variance_pts > red_threshold_pts:
        return "red"
    if variance_pts > amber_threshold_pts:
        return "amber"
    return "green"


def compute_activity_metrics(
    *,
    planned_qty: float,
    actual_qty: float,
    weight: float,
    planned_start: date,
    planned_finish: date,
    as_of_date: date,
    amber_threshold_pts: float = 10.0,
    red_threshold_pts: float = 20.0,
) -> ActivityProgress:
    """Compute full progress metrics for a single activity as of a given date."""
    del weight  # weight is applied at project aggregation level
    actual_pct = compute_activity_actual_pct(actual_qty, planned_qty)
    planned_pct = compute_activity_planned_pct(planned_start, planned_finish, as_of_date)
    variance_pts = round((planned_pct - actual_pct) * 100.0, 2)
    spi = round(actual_pct / planned_pct, 3) if planned_pct > 0 else None
    flag = compute_delay_flag(variance_pts, amber_threshold_pts, red_threshold_pts)
    remaining_qty = round(max(0.0, planned_qty - actual_qty), 2)
    return ActivityProgress(
        actual_pct=round(actual_pct * 100.0, 2),
        planned_pct=round(planned_pct * 100.0, 2),
        variance_pts=variance_pts,
        spi=spi,
        flag=flag,
        remaining_qty=remaining_qty,
    )


def compute_project_summary(
    activities: list[ActivityProgressInput],
    as_of_date: date,
    *,
    amber_threshold_pts: float = 10.0,
    red_threshold_pts: float = 20.0,
) -> ProjectProgressSummary:
    """Compute weighted project planned %, actual %, SPI, and alert counts."""
    total_weight = sum(max(0.0, a.weight) for a in activities)
    if total_weight <= 0:
        return ProjectProgressSummary(
            actual_pct=0.0,
            planned_pct=0.0,
            variance_pts=0.0,
            spi=None,
            flag="green",
            green_count=0,
            amber_count=0,
            red_count=0,
        )

    weighted_actual = 0.0
    weighted_planned = 0.0
    counts = {"green": 0, "amber": 0, "red": 0}

    for act in activities:
        m = compute_activity_metrics(
            planned_qty=act.planned_qty,
            actual_qty=act.actual_qty,
            weight=act.weight,
            planned_start=act.planned_start,
            planned_finish=act.planned_finish,
            as_of_date=as_of_date,
            amber_threshold_pts=amber_threshold_pts,
            red_threshold_pts=red_threshold_pts,
        )
        weighted_actual += act.weight * (m.actual_pct / 100.0)
        weighted_planned += act.weight * (m.planned_pct / 100.0)
        counts[m.flag] += 1

    proj_actual = round(100.0 * weighted_actual / total_weight, 2)
    proj_planned = round(100.0 * weighted_planned / total_weight, 2)
    variance = round(proj_planned - proj_actual, 2)
    spi = round(proj_actual / proj_planned, 3) if proj_planned > 0 else None
    flag = compute_delay_flag(variance, amber_threshold_pts, red_threshold_pts)

    return ProjectProgressSummary(
        actual_pct=proj_actual,
        planned_pct=proj_planned,
        variance_pts=variance,
        spi=spi,
        flag=flag,
        green_count=counts["green"],
        amber_count=counts["amber"],
        red_count=counts["red"],
    )


def compute_s_curve(
    activities: list[ActivityProgressInput],
    entry_points: list[tuple[date, int, float]],
    project_start: date,
    project_end: date,
    as_of_date: date,
) -> dict[str, list]:
    """Compute daily cumulative planned % and actual % (up to as_of_date)."""
    total_weight = sum(max(0.0, a.weight) for a in activities)
    if project_end < project_start or total_weight <= 0:
        return {"labels": [], "planned": [], "actual": []}

    # Index dated entry quantities per activity_id
    entries_by_act: dict[int, list[tuple[date, float]]] = {}
    for entry_date, act_id, qty in entry_points:
        entries_by_act.setdefault(act_id, []).append((entry_date, qty))

    labels: list[str] = []
    planned_series: list[float] = []
    actual_series: list[float | None] = []

    current = project_start
    while current <= project_end:
        labels.append(current.isoformat())
        w_planned = 0.0
        w_actual = 0.0

        for act in activities:
            p_frac = compute_activity_planned_pct(act.planned_start, act.planned_finish, current)
            w_planned += act.weight * p_frac

            if current <= as_of_date:
                cum_qty = sum(
                    qty for d, qty in entries_by_act.get(act.id, []) if d <= current
                )
                a_frac = compute_activity_actual_pct(cum_qty, act.planned_qty)
                w_actual += act.weight * a_frac

        planned_series.append(round(100.0 * w_planned / total_weight, 2))
        if current <= as_of_date:
            actual_series.append(round(100.0 * w_actual / total_weight, 2))
        else:
            actual_series.append(None)

        current += timedelta(days=1)

    return {
        "labels": labels,
        "planned": planned_series,
        "actual": actual_series,
    }
