"""Structured field extraction from messy site updates (LLM + regex fallback)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from django.conf import settings
from pydantic import BaseModel, Field, ValidationError

from .chainage import extract_chainage_range

UNIT_NORMALISATION = {
    "m": "m",
    "mtr": "m",
    "mtrs": "m",
    "meter": "m",
    "meters": "m",
    "rm": "m",
    "m3": "m3",
    "m³": "m3",
    "cum": "m3",
    "cbm": "m3",
    "cubic meter": "m3",
    "cubic meters": "m3",
    "nos": "nos",
    "no": "nos",
    "nos.": "nos",
    "unit": "nos",
    "units": "nos",
    "joint": "nos",
    "joints": "nos",
}

# Ordered longest/most-specific patterns first so abbreviations & typos match accurately
WORK_TYPE_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    (
        "hydrotest",
        (
            "hydrostatic",
            "hydrotest",
            "hydro test",
            "hydro-test",
            "pressure test",
            "pressure testing",
        ),
    ),
    (
        "backfill",
        (
            "backfilling",
            "backfilled",
            "backfill",
            "bckfill",
            "back fill",
        ),
    ),
    (
        "restoration",
        (
            "restoration",
            "restortion",
            "reinstatement",
            "reinstated",
            "asphalt",
            "road surface",
        ),
    ),
    (
        "bedding",
        (
            "sand bedding",
            "bedding",
            "beding",
            "sand bed",
            "cushion sand",
        ),
    ),
    (
        "excavation",
        (
            "trench excavation",
            "excavation",
            "excavated",
            "excavat",
            "tr. exc",
            "tr exc",
            "trenching",
            "trench cutting",
            "dug",
        ),
    ),
    (
        "laying",
        (
            "pipe laying",
            "laying",
            "laid",
            "layed",
            "lowered",
            "lowering",
            "installed",
        ),
    ),
    (
        "jointing",
        (
            "jointing",
            "jonting",
            "joints",
            "joint",
            "jnt",
            "welding",
            "welded",
            "coupling",
            "collar",
        ),
    ),
    (
        "survey",
        (
            "survey",
            "centerline",
            "marking",
            "pegging",
            "total station",
            "alignment",
        ),
    ),
    (
        "other",
        (
            "mobilisation",
            "mobilization",
            "procurement",
            "delivered",
            "delivery",
            "commissioning",
            "chlorination",
        ),
    ),
]

_PIPE_SPEC_RE = re.compile(r"\b(?:dn\s*)?\d+\s*mm\b", re.IGNORECASE)
_CHAINAGE_TOKEN_RE = re.compile(
    r"\b(?:ch\.?\s*\d{1,2}\s*\+\s*\d{3}|ch\.?\s*\d{3,5}|\d{1,2}\s*\+\s*\d{3}|km\.?\s*\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_QTY_UNIT_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(cubic\s+meters?|mtrs?|meters?|m3|m³|cum|cbm|nos\.?|joints?|units?|rm|m)\b",
    re.IGNORECASE,
)
_BARE_QTY_RE = re.compile(r"\b(\d+(?:\.\d+)?)\b")
_MATERIAL_RE = re.compile(r"\b(DI|HDPE|MS|PVC|RCC|CI|GI)\b", re.IGNORECASE)
_SECTION_RE = re.compile(r"\bsec(?:tion)?\.?\s*(\d+)\b", re.IGNORECASE)


class ExtractedUpdate(BaseModel):
    """Canonical structured output from site update extraction."""

    quantity: float | None = None
    unit: str = ""
    work_type: str | None = None
    chainage_from_m: int | None = None
    chainage_to_m: int | None = None
    material: str | None = None
    section_hint: int | None = None
    method: str = Field(default="regex")

    def to_audit_dict(self) -> dict[str, Any]:
        return self.model_dump()


def normalise_unit(raw_unit: str | None) -> str:
    if not raw_unit:
        return ""
    cleaned = raw_unit.strip().lower()
    return UNIT_NORMALISATION.get(cleaned, cleaned[:10])


def infer_work_type(text: str) -> str | None:
    """Infer primary work_type by earliest/strongest keyword match in text."""
    lowered = text.lower()
    best_pos: int | None = None
    best_type: str | None = None
    for work_type, patterns in WORK_TYPE_PATTERNS:
        for pat in patterns:
            idx = lowered.find(pat)
            if idx != -1:
                if best_pos is None or idx < best_pos:
                    best_pos = idx
                    best_type = work_type
    return best_type


def extract_with_regex(raw_text: str) -> ExtractedUpdate:
    """Deterministic offline extractor using regex + domain normalisation."""
    ch_from, ch_to = extract_chainage_range(raw_text)

    # Remove chainage expressions, pipe diameter specs (300mm), section numbers, and ISO dates
    # before scanning for progress quantity so they are never misread as quantities.
    scrubbed = _DATE_RE.sub(" ", raw_text)
    scrubbed = _CHAINAGE_TOKEN_RE.sub(" ", scrubbed)
    scrubbed = _PIPE_SPEC_RE.sub(" ", scrubbed)
    scrubbed = _SECTION_RE.sub(" ", scrubbed)

    quantity: float | None = None
    unit = ""

    qty_match = _QTY_UNIT_RE.search(scrubbed)
    if qty_match:
        quantity = float(qty_match.group(1))
        unit = normalise_unit(qty_match.group(2))
    else:
        bare_match = _BARE_QTY_RE.search(scrubbed)
        if bare_match:
            quantity = float(bare_match.group(1))

    mat_match = _MATERIAL_RE.search(raw_text)
    material = mat_match.group(1).upper() if mat_match else None

    sec_match = _SECTION_RE.search(raw_text)
    section_hint = int(sec_match.group(1)) if sec_match else None

    work_type = infer_work_type(raw_text)

    return ExtractedUpdate(
        quantity=quantity,
        unit=unit,
        work_type=work_type,
        chainage_from_m=ch_from,
        chainage_to_m=ch_to,
        material=material,
        section_hint=section_hint,
        method="regex",
    )


def _call_llm_json(raw_text: str) -> dict[str, Any]:
    """Call OpenAI-compatible chat completions endpoint expecting strict JSON."""
    system_prompt = (
        "Extract structured construction progress fields from the site update. "
        "Return ONLY valid JSON with keys: "
        '{"quantity": number|null, "unit": string, '
        '"work_type": "survey"|"excavation"|"bedding"|"laying"|"jointing"|"hydrotest"|"backfill"|"restoration"|"other"|null, '
        '"chainage_from_m": int|null, "chainage_to_m": int|null, '
        '"material": string|null, "section_hint": int|null}. '
        "Convert chainages like 2+400 to 2400 metres. Normalise units to m, m3, or nos."
    )
    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.LLM_MODEL,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": raw_text},
        ],
    }
    with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        return json.loads(content)


def extract_fields(raw_text: str, use_llm: bool = True) -> ExtractedUpdate:
    """Extract structured fields via LLM (with one retry) or regex fallback."""
    api_key = getattr(settings, "LLM_API_KEY", "")
    if use_llm and api_key:
        for _attempt in range(2):
            try:
                data = _call_llm_json(raw_text)
                data["unit"] = normalise_unit(data.get("unit"))
                data["method"] = "llm"
                parsed = ExtractedUpdate.model_validate(data)
                # Fill missing chainage from deterministic parser if LLM omitted it
                if parsed.chainage_from_m is None:
                    ch_from, ch_to = extract_chainage_range(raw_text)
                    parsed.chainage_from_m = ch_from
                    parsed.chainage_to_m = ch_to
                return parsed
            except (httpx.HTTPError, json.JSONDecodeError, KeyError, ValidationError, TypeError):
                continue

    return extract_with_regex(raw_text)
