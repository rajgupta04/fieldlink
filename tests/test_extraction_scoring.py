"""Unit tests for extraction and pure-Python candidate scoring/decision."""

from datetime import date

from apps.linking.extraction import extract_with_regex
from apps.linking.scoring import ActivitySpec, decide_link, score_candidates


def test_regex_extraction_ignores_pipe_diameter_and_chainage():
    res = extract_with_regex("Laid 120m 300mm DI pipe near ch 2+400, dewatering ongoing")
    assert res.quantity == 120.0
    assert res.unit == "m"
    assert res.work_type == "laying"
    assert res.chainage_from_m == 2400
    assert res.chainage_to_m == 2400
    assert res.material == "DI"


def test_regex_extraction_abbreviations_and_synonyms():
    res = extract_with_regex("tr. exc. 290 cum at ch 2+600")
    assert res.quantity == 290.0
    assert res.unit == "m3"
    assert res.work_type == "excavation"
    assert res.chainage_from_m == 2600

    res2 = extract_with_regex("DI pipe jnt 14 nos completed at ch 2+700")
    assert res2.quantity == 14.0
    assert res2.unit == "nos"
    assert res2.work_type == "jointing"


def test_scoring_and_auto_link_decision():
    candidates = [
        ActivitySpec(
            id=1,
            code="PL-02-LAY",
            name="Pipe laying - Section 2",
            wbs_name="Section 2 (CH 2+000 - 4+000)",
            work_type="laying",
            unit="m",
            planned_start=date(2026, 7, 16),
            planned_finish=date(2026, 8, 24),
            start_chainage_m=2000,
            end_chainage_m=4000,
        ),
        ActivitySpec(
            id=2,
            code="PL-02-JNT",
            name="Pipe jointing & welding - Section 2",
            wbs_name="Section 2 (CH 2+000 - 4+000)",
            work_type="jointing",
            unit="nos",
            planned_start=date(2026, 7, 22),
            planned_finish=date(2026, 8, 30),
            start_chainage_m=2000,
            end_chainage_m=4000,
        ),
    ]
    ranked = score_candidates(
        raw_text="Laid 120m 300mm DI pipe near ch 2+400",
        report_date=date(2026, 8, 2),
        extracted_unit="m",
        extracted_work_type="laying",
        chainage_from_m=2400,
        chainage_to_m=2400,
        candidates=candidates,
    )
    assert ranked[0].activity.code == "PL-02-LAY"
    assert ranked[0].score > 0.85
    auto_ok, top = decide_link(ranked)
    assert auto_ok is True
    assert top is not None and top.activity.code == "PL-02-LAY"


def test_ambiguous_update_routes_to_review_queue():
    candidates = [
        ActivitySpec(
            id=1,
            code="PL-02-LAY",
            name="Pipe laying - Section 2",
            wbs_name="Section 2 (CH 2+000 - 4+000)",
            work_type="laying",
            unit="m",
            planned_start=date(2026, 7, 16),
            planned_finish=date(2026, 8, 24),
            start_chainage_m=2000,
            end_chainage_m=4000,
        ),
        ActivitySpec(
            id=2,
            code="PL-03-LAY",
            name="Pipe laying - Section 3",
            wbs_name="Section 3 (CH 4+000 - 6+000)",
            work_type="laying",
            unit="m",
            planned_start=date(2026, 8, 12),
            planned_finish=date(2026, 9, 20),
            start_chainage_m=4000,
            end_chainage_m=6000,
        ),
    ]
    ranked = score_candidates(
        raw_text="Completed 140 pipe work",
        report_date=date(2026, 8, 15),
        extracted_unit="",
        extracted_work_type="laying",
        chainage_from_m=None,
        chainage_to_m=None,
        candidates=candidates,
    )
    auto_ok, _ = decide_link(ranked)
    assert auto_ok is False
