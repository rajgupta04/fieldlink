"""Linking orchestration service: extract -> filter -> score -> decide."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q

from apps.capture.models import ProgressEntry
from apps.schedule.models import Activity

from .embeddings import compute_embedding_similarities
from .extraction import ExtractedUpdate, extract_fields
from .models import LinkCandidate
from .ocr import extract_text_from_image
from .scoring import ActivitySpec, ScoredCandidate, decide_link, score_candidates


def activity_to_spec(act: Activity) -> ActivitySpec:
    return ActivitySpec(
        id=act.id,
        code=act.code,
        name=act.name,
        wbs_name=act.wbs.name,
        work_type=act.work_type,
        unit=act.unit,
        planned_start=act.planned_start,
        planned_finish=act.planned_finish,
        start_chainage_m=act.start_chainage_m,
        end_chainage_m=act.end_chainage_m,
    )


def filter_candidate_activities(
    project_id: int,
    report_date: date,
    extracted: ExtractedUpdate,
    *,
    buffer_days: int | None = None,
    ignore_completion: bool = False,
) -> list[Activity]:
    """Cheap rule-based ORM candidate filter with graceful fallback."""
    buf = (
        buffer_days
        if buffer_days is not None
        else getattr(settings, "LINK_WINDOW_BUFFER_DAYS", 14)
    )
    delta = timedelta(days=buf)

    base_qs = (
        Activity.objects.filter(project_id=project_id)
        .select_related("wbs")
        .with_actual_qty()
    )

    qs = base_qs.filter(
        planned_start__lte=report_date + delta,
        planned_finish__gte=report_date - delta,
    )

    if not ignore_completion:
        qs = qs.filter(actual_qty__lt=F("planned_qty"))

    if extracted.chainage_from_m is not None:
        ch_from = extracted.chainage_from_m
        ch_to = extracted.chainage_to_m if extracted.chainage_to_m is not None else ch_from
        # Include project-wide activities (null chainage) and overlapping chainage intervals
        qs = qs.filter(
            Q(start_chainage_m__isnull=True)
            | Q(start_chainage_m__lte=ch_to + 200, end_chainage_m__gte=max(0, ch_from - 200))
        )

    candidates = list(qs)
    if candidates:
        return candidates

    # Fallback 1: relax completion filter within date + chainage window
    relaxed = list(
        base_qs.filter(
            planned_start__lte=report_date + delta,
            planned_finish__gte=report_date - delta,
        )
    )
    if relaxed:
        return relaxed

    # Fallback 2: all project activities so review queue always has options
    return list(base_qs)


def rank_for_update(
    project_id: int,
    raw_text: str,
    report_date: date,
    extracted: ExtractedUpdate,
    *,
    use_filters: bool = True,
    include_tfidf: bool = True,
    use_unit_chainage: bool = True,
    ignore_completion: bool = False,
    use_embeddings: bool | None = None,
) -> list[ScoredCandidate]:
    """Filter and score activities for a given text + extracted fields."""
    if use_filters:
        acts = filter_candidate_activities(
            project_id,
            report_date,
            extracted,
            ignore_completion=ignore_completion,
        )
    else:
        acts = list(
            Activity.objects.filter(project_id=project_id).select_related("wbs")
        )

    specs = [activity_to_spec(a) for a in acts]
    embed_flag = (
        getattr(settings, "USE_EMBEDDINGS", False)
        if use_embeddings is None
        else use_embeddings
    )
    embedding_sims = None
    if embed_flag and specs:
        docs = [f"{s.code} {s.wbs_name} {s.name} {s.work_type}" for s in specs]
        embedding_sims = compute_embedding_similarities(raw_text, docs)

    return score_candidates(
        raw_text=raw_text,
        report_date=report_date,
        extracted_unit=extracted.unit,
        extracted_work_type=extracted.work_type,
        chainage_from_m=extracted.chainage_from_m,
        chainage_to_m=extracted.chainage_to_m,
        candidates=specs,
        section_hint=extracted.section_hint,
        weights=getattr(settings, "LINK_SCORING_WEIGHTS", None),
        buffer_days=getattr(settings, "LINK_WINDOW_BUFFER_DAYS", 14),
        include_tfidf=include_tfidf,
        use_unit_chainage=use_unit_chainage,
        embedding_sims=embedding_sims,
    )


@transaction.atomic
def process_progress_entry(
    entry: ProgressEntry,
    *,
    use_llm: bool = True,
    top_k_store: int = 5,
) -> ProgressEntry:
    """Run optional DPR photo OCR, extraction, candidate scoring, and linking."""
    combined_text = entry.raw_text or ""
    ocr_meta: dict[str, str] = {}

    if entry.photo:
        try:
            ocr_res = extract_text_from_image(entry.photo.path, use_llm_vision=use_llm)
            if ocr_res.text:
                ocr_meta = {"ocr_text": ocr_res.text, "ocr_method": ocr_res.method}
                combined_text = f"{combined_text}\n{ocr_res.text}".strip()
                if not entry.raw_text or entry.raw_text == "DPR photo uploaded":
                    entry.raw_text = ocr_res.text
        except (ValueError, NotImplementedError):
            pass

    extracted = extract_fields(combined_text, use_llm=use_llm)
    audit = extracted.to_audit_dict()
    audit.update(ocr_meta)
    entry.extracted = audit
    entry.extraction_method = extracted.method

    if entry.quantity is None and extracted.quantity is not None:
        entry.quantity = Decimal(str(round(extracted.quantity, 2)))
    if not entry.unit and extracted.unit:
        entry.unit = extracted.unit

    ranked = rank_for_update(
        project_id=entry.project_id,
        raw_text=combined_text,
        report_date=entry.report_date,
        extracted=extracted,
    )

    auto_ok, top_cand = decide_link(
        ranked,
        auto_threshold=getattr(settings, "LINK_AUTO_SCORE_THRESHOLD", 0.85),
        margin_threshold=getattr(settings, "LINK_AUTO_MARGIN_THRESHOLD", 0.15),
    )

    if auto_ok and top_cand is not None:
        entry.activity_id = top_cand.activity.id
        entry.link_status = ProgressEntry.LinkStatus.AUTO
        entry.link_confidence = top_cand.score
        if not entry.unit:
            entry.unit = top_cand.activity.unit
    else:
        entry.activity = None
        entry.link_status = ProgressEntry.LinkStatus.PENDING
        entry.link_confidence = ranked[0].score if ranked else 0.0

    entry.save()

    LinkCandidate.objects.filter(entry=entry).delete()
    candidates_to_create = [
        LinkCandidate(
            entry=entry,
            activity_id=cand.activity.id,
            score=cand.score,
            rank=idx,
            breakdown=cand.breakdown,
        )
        for idx, cand in enumerate(ranked[:top_k_store], start=1)
    ]
    if candidates_to_create:
        LinkCandidate.objects.bulk_create(candidates_to_create)

    return entry


@transaction.atomic
def confirm_entry_link(
    entry: ProgressEntry,
    activity: Activity,
    *,
    quantity: Decimal | None = None,
    unit: str | None = None,
) -> ProgressEntry:
    """Human confirmation or reassignment of a ProgressEntry to an Activity."""
    entry.activity = activity
    entry.link_status = ProgressEntry.LinkStatus.CONFIRMED
    if quantity is not None:
        entry.quantity = quantity
    if unit:
        entry.unit = unit
    elif not entry.unit:
        entry.unit = activity.unit
    entry.save()
    return entry
