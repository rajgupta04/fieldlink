"""Pure-Python candidate scoring and confidence-gated linking decision."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .chainage import chainage_overlap_score

# Domain synonyms per work type so fuzzy & TF-IDF matching bridge jargon/typos
WORK_TYPE_SYNONYM_LIST: dict[str, tuple[str, ...]] = {
    "survey": ("survey", "centerline", "marking", "pegging", "total station", "alignment"),
    "excavation": ("trench excavation", "excavation", "excavated", "tr. exc", "tr exc", "trenching", "trench cutting", "dug"),
    "bedding": ("sand bedding", "bedding", "beding", "sand bed", "cushion sand"),
    "laying": ("pipe laying", "laying", "laid", "layed", "lowered", "lowering", "installed"),
    "jointing": ("jointing", "jonting", "jnt", "joints", "joint", "welding", "welded", "coupling", "collar"),
    "hydrotest": ("hydrostatic", "hydrotest", "hydro test", "pressure test", "pressure testing"),
    "backfill": ("backfilling", "backfilled", "backfill", "bckfill"),
    "restoration": ("restoration", "restortion", "reinstatement", "reinstated", "asphalt", "road surface"),
    "other": ("mobilisation", "procurement", "delivered", "delivery", "commissioning", "chlorination"),
}

WORK_TYPE_SYNONYMS: dict[str, str] = {
    k: " ".join(v) for k, v in WORK_TYPE_SYNONYM_LIST.items()
}

DEFAULT_WEIGHTS: dict[str, float] = {
    "text_similarity": 0.35,
    "unit_match": 0.15,
    "chainage_overlap": 0.25,
    "date_fit": 0.10,
    "work_type_match": 0.15,
}

_SECTION_NUM_RE = re.compile(r"\bsection\s*(\d+)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ActivitySpec:
    """Plain-Python representation of a schedule activity for pure scoring."""

    id: int
    code: str
    name: str
    wbs_name: str
    work_type: str
    unit: str
    planned_start: date
    planned_finish: date
    start_chainage_m: int | None
    end_chainage_m: int | None


@dataclass(frozen=True)
class ScoredCandidate:
    activity: ActivitySpec
    score: float
    breakdown: dict[str, float]


def compute_text_similarities(
    raw_text: str,
    candidates: list[ActivitySpec],
    include_tfidf: bool = True,
    embedding_sims: list[float] | None = None,
) -> list[float]:
    """Compute 0.0-1.0 text similarity using rapidfuzz + optional TF-IDF / embeddings."""
    if not candidates:
        return []

    query = raw_text.lower().strip()
    fuzzy_scores: list[float] = []
    docs: list[str] = []

    for c in candidates:
        name_lower = c.name.lower()
        syns = WORK_TYPE_SYNONYM_LIST.get(c.work_type, (c.work_type,))
        name_score = max(
            fuzz.token_set_ratio(query, name_lower) / 100.0,
            fuzz.partial_ratio(name_lower, query) / 100.0,
        )
        syn_score = max((fuzz.partial_ratio(s, query) / 100.0 for s in syns), default=0.0)
        fuzzy_scores.append(min(1.0, max(name_score, 0.92 * syn_score)))
        docs.append(f"{c.code} {c.wbs_name} {c.name} {' '.join(syns)}".lower())

    if not include_tfidf and embedding_sims is None:
        return [round(s, 4) for s in fuzzy_scores]

    if include_tfidf:
        try:
            vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1)
            matrix = vectorizer.fit_transform([query] + docs)
            cos_sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
        except ValueError:
            cos_sims = [0.0] * len(candidates)
    else:
        cos_sims = [0.0] * len(candidates)

    if embedding_sims is not None and len(embedding_sims) == len(candidates):
        return [
            round(min(1.0, 0.58 * f + 0.30 * float(t) + 0.25 * float(e)), 4)
            for f, t, e in zip(fuzzy_scores, cos_sims, embedding_sims, strict=True)
        ]

    combined = [
        round(min(1.0, 0.72 * f + 0.45 * float(t)), 4)
        for f, t in zip(fuzzy_scores, cos_sims, strict=True)
    ]
    return combined


def compute_unit_match(extracted_unit: str, activity_unit: str) -> float:
    """Score unit compatibility: 1.0 exact, 0.35 missing unit, 0.0 mismatch."""
    ext = (extracted_unit or "").strip().lower()
    act = (activity_unit or "").strip().lower()
    if not ext:
        return 0.35
    return 1.0 if ext == act else 0.0


def compute_date_fit(
    report_date: date,
    planned_start: date,
    planned_finish: date,
    buffer_days: int = 14,
) -> float:
    """Return 1.0 inside planned window, decaying linearly across buffer_days."""
    if planned_start <= report_date <= planned_finish:
        return 1.0
    if report_date < planned_start:
        delta = (planned_start - report_date).days
    else:
        delta = (report_date - planned_finish).days

    if buffer_days <= 0 or delta > buffer_days:
        return 0.0
    return round(max(0.0, 0.85 * (1.0 - delta / float(buffer_days))), 4)


def compute_work_type_match(
    extracted_work_type: str | None,
    activity_work_type: str,
) -> float:
    """Return 1.0 on work_type match, 0.3 when unknown, 0.0 on mismatch."""
    if not extracted_work_type:
        return 0.3
    return 1.0 if extracted_work_type == activity_work_type else 0.0


def _section_hint_multiplier(section_hint: int | None, wbs_name: str) -> float:
    """Small disambiguation factor when update explicitly names a section number."""
    if section_hint is None:
        return 1.0
    m = _SECTION_NUM_RE.search(wbs_name)
    if not m:
        return 0.9
    return 1.05 if int(m.group(1)) == section_hint else 0.72


def score_candidates(
    raw_text: str,
    report_date: date,
    extracted_unit: str,
    extracted_work_type: str | None,
    chainage_from_m: int | None,
    chainage_to_m: int | None,
    candidates: list[ActivitySpec],
    *,
    section_hint: int | None = None,
    weights: dict[str, float] | None = None,
    buffer_days: int = 14,
    include_tfidf: bool = True,
    use_unit_chainage: bool = True,
    embedding_sims: list[float] | None = None,
) -> list[ScoredCandidate]:
    """Score and rank candidate activities descending by weighted total score."""
    if not candidates:
        return []

    w = weights or DEFAULT_WEIGHTS
    text_sims = compute_text_similarities(
        raw_text,
        candidates,
        include_tfidf=include_tfidf,
        embedding_sims=embedding_sims,
    )

    results: list[ScoredCandidate] = []
    for cand, text_sim in zip(candidates, text_sims, strict=True):
        unit_score = compute_unit_match(extracted_unit, cand.unit) if use_unit_chainage else 0.5
        ch_score = (
            chainage_overlap_score(
                chainage_from_m,
                chainage_to_m,
                cand.start_chainage_m,
                cand.end_chainage_m,
            )
            if use_unit_chainage
            else 0.5
        )
        date_score = compute_date_fit(
            report_date,
            cand.planned_start,
            cand.planned_finish,
            buffer_days=buffer_days,
        )
        wt_score = compute_work_type_match(extracted_work_type, cand.work_type)

        raw_total = (
            w["text_similarity"] * text_sim
            + w["unit_match"] * unit_score
            + w["chainage_overlap"] * ch_score
            + w["date_fit"] * date_score
            + w["work_type_match"] * wt_score
        )
        adjusted_total = min(
            1.0,
            raw_total * _section_hint_multiplier(section_hint, cand.wbs_name),
        )

        breakdown = {
            "text_similarity": round(text_sim, 4),
            "unit_match": round(unit_score, 4),
            "chainage_overlap": round(ch_score, 4),
            "date_fit": round(date_score, 4),
            "work_type_match": round(wt_score, 4),
        }
        results.append(
            ScoredCandidate(
                activity=cand,
                score=round(adjusted_total, 4),
                breakdown=breakdown,
            )
        )

    results.sort(key=lambda item: item.score, reverse=True)
    return results


def decide_link(
    ranked: list[ScoredCandidate],
    auto_threshold: float = 0.85,
    margin_threshold: float = 0.15,
) -> tuple[bool, ScoredCandidate | None]:
    """Decide whether top candidate qualifies for automatic linking."""
    if not ranked:
        return False, None
    top = ranked[0]
    second_score = ranked[1].score if len(ranked) > 1 else 0.0
    if top.score >= auto_threshold and (top.score - second_score) >= margin_threshold:
        return True, top
    return False, None
