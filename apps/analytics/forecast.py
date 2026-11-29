"""Pure-Python productivity-based finish forecasting and delay propagation."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import networkx as nx


@dataclass(frozen=True)
class ForecastResult:
    productivity_per_day: float | None
    forecast_finish: date | None
    forecast_delay_days: int | None


@dataclass(frozen=True)
class ActivityForecastNode:
    id: int
    code: str
    planned_start: date
    planned_finish: date
    forecast_finish: date


@dataclass(frozen=True)
class PropagatedImpact:
    activity_id: int
    code: str
    planned_start: date
    earliest_start: date
    slip_days: int


def compute_productivity(
    entries: list[tuple[date, float]],
    as_of_date: date,
    lookback_days: int = 7,
) -> float | None:
    """Compute average qty/day over the last N distinct working days with entries."""
    daily_totals: dict[date, float] = defaultdict(float)
    for d, qty in entries:
        if d <= as_of_date and qty > 0:
            daily_totals[d] += qty

    if not daily_totals:
        return None

    recent_dates = sorted(daily_totals.keys(), reverse=True)[: max(1, lookback_days)]
    total_qty = sum(daily_totals[d] for d in recent_dates)
    return round(total_qty / len(recent_dates), 4)


def compute_forecast_finish(
    remaining_qty: float,
    productivity_per_day: float | None,
    as_of_date: date,
    planned_finish: date,
) -> ForecastResult:
    """Project finish date from remaining quantity and recent daily productivity."""
    if remaining_qty <= 0:
        return ForecastResult(
            productivity_per_day=productivity_per_day,
            forecast_finish=as_of_date,
            forecast_delay_days=(as_of_date - planned_finish).days,
        )

    if productivity_per_day is None or productivity_per_day <= 0:
        return ForecastResult(
            productivity_per_day=None,
            forecast_finish=None,
            forecast_delay_days=None,
        )

    days_needed = math.ceil(remaining_qty / productivity_per_day)
    projected = as_of_date + timedelta(days=days_needed)
    delay_days = (projected - planned_finish).days
    return ForecastResult(
        productivity_per_day=round(productivity_per_day, 2),
        forecast_finish=projected,
        forecast_delay_days=delay_days,
    )


def propagate_delays(
    nodes: list[ActivityForecastNode],
    dependencies: list[tuple[int, int, int]],
) -> dict[int, PropagatedImpact]:
    """Forward-pass dependency delay propagation using networkx topological sort."""
    by_id = {n.id: n for n in nodes}
    graph = nx.DiGraph()
    for n in nodes:
        graph.add_node(n.id)
    for pred_id, succ_id, lag in dependencies:
        if pred_id in by_id and succ_id in by_id:
            graph.add_edge(pred_id, succ_id, lag_days=lag)

    if not nx.is_directed_acyclic_graph(graph):
        return {}

    earliest_start: dict[int, date] = {n.id: n.planned_start for n in nodes}
    effective_finish: dict[int, date] = {n.id: n.forecast_finish for n in nodes}

    for node_id in nx.topological_sort(graph):
        node = by_id[node_id]
        preds = list(graph.predecessors(node_id))
        if preds:
            max_pred_date = max(
                effective_finish[p] + timedelta(days=graph[p][node_id]["lag_days"])
                for p in preds
            )
            if max_pred_date > earliest_start[node_id]:
                earliest_start[node_id] = max_pred_date
                # Shift downstream forecast finish by the induced start delay
                duration = max(0, (node.planned_finish - node.planned_start).days)
                shifted_finish = earliest_start[node_id] + timedelta(days=duration)
                if shifted_finish > effective_finish[node_id]:
                    effective_finish[node_id] = shifted_finish

    impacts: dict[int, PropagatedImpact] = {}
    for node_id, node in by_id.items():
        slip = (earliest_start[node_id] - node.planned_start).days
        if slip > 0:
            impacts[node_id] = PropagatedImpact(
                activity_id=node_id,
                code=node.code,
                planned_start=node.planned_start,
                earliest_start=earliest_start[node_id],
                slip_days=slip,
            )
    return impacts
