"""Duplicate and conflict detection across stored user memories."""

import hashlib
import re
from typing import Any

from app.memory.embeddings import cosine_similarity
from app.memory.ranking import tokenize

_CONFLICT_CUE_PAIRS: tuple[tuple[str, str], ...] = (
    ("prefer", "prefer"),
    ("use", "use"),
    ("default", "default"),
    ("always", "never"),
    ("enable", "disable"),
    ("true", "false"),
    ("postgres", "mysql"),
    ("postgresql", "sqlite"),
    ("gemini", "groq"),
    ("python", "typescript"),
)


def compute_content_hash(content: str) -> str:
    """Normalized SHA-256 hash for exact/whitespace-insensitive deduplication."""
    normalized = " ".join(content.strip().lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def is_near_duplicate(
    new_content: str,
    new_embedding: list[float] | None,
    existing: dict[str, Any],
) -> bool:
    """Detect exact hash match or very high lexical/semantic overlap."""
    if compute_content_hash(new_content) == existing.get("content_hash"):
        return True
    old_vec = existing.get("embedding")
    if new_embedding is not None and isinstance(old_vec, list):
        if cosine_similarity(new_embedding, old_vec) >= 0.96:
            return True
    tok_new = tokenize(new_content)
    tok_old = tokenize(str(existing.get("content", "")))
    if tok_new and tok_old:
        jaccard = len(tok_new & tok_old) / len(tok_new | tok_old)
        if jaccard >= 0.90:
            return True
    return False


def detect_conflicting_memory_ids(
    new_content: str,
    *,
    memory_type: str,
    project_key: str | None,
    existing_records: list[dict[str, Any]],
) -> list[str]:
    """Identify active older memories in the same category/project that conflict with new_content."""
    new_lower = new_content.lower()
    new_tokens = tokenize(new_content)
    conflicting_ids: list[str] = []

    is_explicit_correction = any(
        cue in new_lower for cue in ("instead of", "switch to", "no longer", "actually ", "correction:", "update:", "prefer ")
    )

    for rec in existing_records:
        if rec.get("retention_status", "active") != "active":
            continue
        if rec.get("memory_type") != memory_type:
            continue
        if project_key and rec.get("project_key") and rec.get("project_key") != project_key:
            continue

        old_text = str(rec.get("content", ""))
        old_lower = old_text.lower()
        old_tokens = tokenize(old_text)
        if not new_tokens or not old_tokens:
            continue

        overlap_ratio = len(new_tokens & old_tokens) / max(min(len(new_tokens), len(old_tokens)), 1)
        if overlap_ratio < 0.35:
            continue

        # Check explicit negation, preference shift, or opposing values on overlapping topic
        has_negation_shift = ("not " in new_lower) != ("not " in old_lower) or ("never" in new_lower) != ("never" in old_lower)
        has_cue_shift = any((a in new_lower and b in old_lower) or (b in new_lower and a in old_lower) for a, b in _CONFLICT_CUE_PAIRS if a != b)

        if (is_explicit_correction or has_negation_shift or has_cue_shift) and compute_content_hash(new_content) != rec.get("content_hash"):
            conflicting_ids.append(str(rec["id"]))

    return conflicting_ids
