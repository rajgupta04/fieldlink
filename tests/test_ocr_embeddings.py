"""Unit tests for DPR photo OCR and optional sentence-transformer embeddings."""

from datetime import date

import numpy as np

from apps.linking.embeddings import (
    compute_embedding_similarities,
    encode_texts,
    reset_embedder_cache,
)
from apps.linking.ocr import extract_text_from_image
from apps.linking.scoring import ActivitySpec, score_candidates


class _DummyEmbedder:
    """Deterministic unit-norm stub mimicking SentenceTransformer.encode."""

    def __init__(self):
        self.calls = 0

    def encode(self, texts, normalize_embeddings=True):
        self.calls += 1
        vecs = []
        for t in texts:
            low = t.lower()
            v = np.array(
                [
                    1.0 if ("lay" in low or "laid" in low) else 0.1,
                    1.0 if ("exc" in low or "dug" in low) else 0.1,
                    1.0 if ("joint" in low or "jnt" in low) else 0.1,
                ],
                dtype=np.float32,
            )
            if normalize_embeddings:
                v = v / np.linalg.norm(v)
            vecs.append(v)
        return np.vstack(vecs)


def test_embeddings_singleton_caching_and_scoring():
    reset_embedder_cache()
    dummy = _DummyEmbedder()

    sims = compute_embedding_similarities(
        "Laid 120m pipe near ch 2+400",
        ["PL-02-LAY Pipe laying", "PL-02-EXC Trench excavation"],
        model=dummy,
    )
    assert sims is not None
    assert len(sims) == 2
    assert sims[0] > sims[1]
    assert dummy.calls == 1

    # Second call with same docs reuses per-text vector cache
    encode_texts(["PL-02-LAY Pipe laying"], model=dummy)
    assert dummy.calls == 1

    specs = [
        ActivitySpec(
            id=1,
            code="PL-02-LAY",
            name="Pipe laying - Section 2",
            wbs_name="Section 2",
            work_type="laying",
            unit="m",
            planned_start=date(2026, 7, 16),
            planned_finish=date(2026, 8, 24),
            start_chainage_m=2000,
            end_chainage_m=4000,
        ),
        ActivitySpec(
            id=2,
            code="PL-02-EXC",
            name="Trench excavation - Section 2",
            wbs_name="Section 2",
            work_type="excavation",
            unit="m3",
            planned_start=date(2026, 6, 28),
            planned_finish=date(2026, 7, 26),
            start_chainage_m=2000,
            end_chainage_m=4000,
        ),
    ]
    ranked = score_candidates(
        raw_text="Laid 120m pipe near ch 2+400",
        report_date=date(2026, 8, 2),
        extracted_unit="m",
        extracted_work_type="laying",
        chainage_from_m=2400,
        chainage_to_m=2400,
        candidates=specs,
        embedding_sims=sims,
    )
    assert ranked[0].activity.code == "PL-02-LAY"


def test_dpr_photo_ocr_fallback_chain(tmp_path, monkeypatch):
    img_path = tmp_path / "dpr.png"
    img_path.write_bytes(b"fake-image-bytes")

    monkeypatch.setattr(
        "apps.linking.ocr._ocr_with_llm_vision",
        lambda _p: None,
    )
    monkeypatch.setattr(
        "apps.linking.ocr._ocr_with_tesseract",
        lambda _p: "Laid 95m DI pipe at CH 2+500",
    )

    res = extract_text_from_image(img_path, use_llm_vision=True)
    assert res.method == "tesseract"
    assert "95m" in res.text

    # Missing file fails safely
    missing = extract_text_from_image(tmp_path / "missing.png")
    assert missing.method == "none"
    assert missing.text == ""
