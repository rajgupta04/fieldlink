"""Optional singleton sentence-transformer embeddings for candidate similarity.

Kept strictly behind USE_EMBEDDINGS=True so heavy PyTorch installs are never
required for baseline TF-IDF + rapidfuzz operation.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from django.conf import settings

logger = logging.getLogger(__name__)

_EMBEDDER: Any = None
_LOAD_ATTEMPTED = False
_VECTOR_CACHE: dict[str, np.ndarray] = {}


def get_embedder(model_name: str | None = None) -> Any | None:
    """Lazily load and cache SentenceTransformer once per process."""
    global _EMBEDDER, _LOAD_ATTEMPTED
    if _EMBEDDER is not None:
        return _EMBEDDER
    if _LOAD_ATTEMPTED:
        return None

    _LOAD_ATTEMPTED = True
    name = model_name or getattr(settings, "EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    try:
        from sentence_transformers import SentenceTransformer

        _EMBEDDER = SentenceTransformer(name)
        logger.info("Loaded SentenceTransformer singleton: %s", name)
    except ImportError:
        logger.info("sentence-transformers not installed; skipping dense embeddings.")
        _EMBEDDER = None
    except Exception as exc:
        logger.warning("Failed to load SentenceTransformer (%s): %s", name, exc)
        _EMBEDDER = None
    return _EMBEDDER


def embeddings_available() -> bool:
    return get_embedder() is not None


def reset_embedder_cache() -> None:
    """Reset module-level singleton cache (primarily for unit tests)."""
    global _EMBEDDER, _LOAD_ATTEMPTED
    _EMBEDDER = None
    _LOAD_ATTEMPTED = False
    _VECTOR_CACHE.clear()


def encode_texts(texts: list[str], model: Any | None = None) -> np.ndarray | None:
    """Encode strings into L2-normalised vectors using cached per-text vectors."""
    embedder = model or get_embedder()
    if embedder is None or not texts:
        return None

    missing = [t for t in texts if t not in _VECTOR_CACHE]
    if missing:
        vecs = embedder.encode(missing, normalize_embeddings=True)
        for text, vec in zip(missing, vecs, strict=True):
            _VECTOR_CACHE[text] = np.asarray(vec, dtype=np.float32)

    return np.vstack([_VECTOR_CACHE[t] for t in texts])


def compute_embedding_similarities(
    query: str,
    candidate_docs: list[str],
    model: Any | None = None,
) -> list[float] | None:
    """Return 0.0-1.0 cosine similarities between query and candidate docs."""
    if not candidate_docs:
        return []
    mat = encode_texts([query] + candidate_docs, model=model)
    if mat is None:
        return None
    q_vec = mat[0]
    doc_vecs = mat[1:]
    sims = doc_vecs @ q_vec
    return [round(float(max(0.0, min(1.0, s))), 4) for s in sims]
