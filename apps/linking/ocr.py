"""OCR helper for photographed Daily Progress Reports (DPR).

Supports OpenAI-compatible Vision API (when LLM_API_KEY is configured) and
local pytesseract fallback when Tesseract is installed on the host.
"""

from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path

import httpx
from django.conf import settings
from PIL import Image


@dataclass(frozen=True)
class OCRResult:
    text: str
    method: str  # "llm_vision" | "tesseract" | "none"


def _ocr_with_llm_vision(image_path: Path) -> str | None:
    api_key = getattr(settings, "LLM_API_KEY", "")
    if not api_key:
        return None

    mime, _ = mimetypes.guess_type(str(image_path))
    mime = mime or "image/jpeg"
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")

    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": settings.LLM_MODEL,
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Transcribe all construction progress text, quantities, units, "
                            "and chainages from this Daily Progress Report image. Return plain text only."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    },
                ],
            }
        ],
    }
    try:
        with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            return (resp.json()["choices"][0]["message"]["content"] or "").strip()
    except (httpx.HTTPError, KeyError, IndexError, TypeError):
        return None


def _ocr_with_tesseract(image_path: Path) -> str | None:
    try:
        import pytesseract
    except ImportError:
        return None

    try:
        with Image.open(image_path) as img:
            text = pytesseract.image_to_string(img)
            return text.strip()
    except Exception:
        return None


def extract_text_from_image(
    image_path: str | Path,
    *,
    use_llm_vision: bool = True,
) -> OCRResult:
    """Extract text from a DPR image using LLM Vision or local Tesseract OCR."""
    path = Path(image_path)
    if not path.exists():
        return OCRResult(text="", method="none")

    if use_llm_vision:
        vision_text = _ocr_with_llm_vision(path)
        if vision_text:
            return OCRResult(text=vision_text, method="llm_vision")

    tess_text = _ocr_with_tesseract(path)
    if tess_text:
        return OCRResult(text=tess_text, method="tesseract")

    return OCRResult(text="", method="none")
