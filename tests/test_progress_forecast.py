"""Unit tests with hand-computed values for progress, S-curve, forecast, and propagation."""

from datetime import date

from apps.analytics.forecast import (
    ActivityForecastNode,
    compute_forecast_finish,
    compute_productivity,
    propagate_delays,
)
from apps.analytics.progress import (
    ActivityProgressInput,
    compute_activity_metrics,
    compute_project_summary,
    compute_s_curve,
)


def test_activity_metrics_hand_computed():
    # 10-day activity: June 1 to June 11; on June 6 planned = 50%
    # actual = 30 / 100 = 30% -> variance = 20.0 pts -> amber (>10, <=20)
    m = compute_activity_metrics(
        planned_qty=100.0,
        actual_qty=30.0,
        weight=100.0,
        planned_start=date(2026, 6, 1),
        planned_finish=date(2026, 6, 11),
        as_of_date=date(2026, 6, 6),
    )
    assert m.planned_pct == 50.0
    assert m.actual_pct == 30.0
    assert m.variance_pts == 20.0
    assert m.spi == 0.6
    assert m.flag == "amber"
    assert m.remaining_qty == 70.0

    # 25% actual -> variance = 25.0 pts -> red (>20)
    m_red = compute_activity_metrics(
        planned_qty=100.0,
        actual_qty=25.0,
        weight=100.0,
        planned_start=date(2026, 6, 1),
        planned_finish=date(2026, 6, 11),
        as_of_date=date(2026, 6, 6),
    )
    assert m_red.flag == "red"


def test_project_summary_and_s_curve():
    acts = [
        ActivityProgressInput(
            id=1,
            code="A1",
            name="Act 1",
            wbs_name="S1",
            unit="m",
            planned_qty=100.0,
            actual_qty=100.0,
            weight=300.0,
            planned_start=date(2026, 6, 1),
            planned_finish=date(2026, 6, 11),
        ),
        ActivityProgressInput(
            id=2,
            code="A2",
            name="Act 2",
            wbs_name="S1",
            unit="m",
            planned_qty=100.0,
            actual_qty=50.0,
            weight=100.0,
            planned_start=date(2026, 6, 1),
            planned_finish=date(2026, 6, 11),
        ),
    ]
    summary = compute_project_summary(acts, date(2026, 6, 11))
    # Weighted actual = (300*1.0 + 100*0.5) / 400 = 87.5%
    assert summary.planned_pct == 100.0
    assert summary.actual_pct == 87.5
    assert summary.variance_pts == 12.5
    assert summary.flag == "amber"

    curve = compute_s_curve(
        acts,
        [(date(2026, 6, 5), 1, 100.0), (date(2026, 6, 6), 2, 50.0)],
        date(2026, 6, 1),
        date(2026, 6, 11),
        date(2026, 6, 6),
    )
    assert len(curve["labels"]) == 11
    assert curve["actual"][-1] is None  # future dates after as_of_date are None
    assert curve["actual"][5] == 87.5  # June 6 index


def test_productivity_forecast_and_propagation():
    entries = [
        (date(2026, 8, 10), 100.0),
        (date(2026, 8, 12), 140.0),
    ]
    prod = compute_productivity(entries, date(2026, 8, 15), lookback_days=7)
    assert prod == 120.0

    fc = compute_forecast_finish(
        remaining_qty=600.0,
        productivity_per_day=prod,
        as_of_date=date(2026, 8, 15),
        planned_finish=date(2026, 8, 18),
    )
    # 600 / 120 = 5 days -> Aug 20 (+2 days slip vs Aug 18)
    assert fc.forecast_finish == date(2026, 8, 20)
    assert fc.forecast_delay_days == 2

    nodes = [
        ActivityForecastNode(
            id=1,
            code="PRED",
            planned_start=date(2026, 8, 1),
            planned_finish=date(2026, 8, 18),
            forecast_finish=date(2026, 8, 22),
        ),
        ActivityForecastNode(
            id=2,
            code="SUCC",
            planned_start=date(2026, 8, 19),
            planned_finish=date(2026, 8, 29),
            forecast_finish=date(2026, 8, 29),
        ),
    ]
    impacts = propagate_delays(nodes, [(1, 2, 0)])
    assert 2 in impacts
    assert impacts[2].earliest_start == date(2026, 8, 22)
    assert impacts[2].slip_days == 3
