"""Hybrid relevance ranking combining semantic vector similarity, keyword overlap, and quality signals."""

from datetime import datetime, timezone
import re
from typing import Any

from app.memory.embeddings import cosine_similarity

_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")


def tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def keyword_overlap_score(query: str, text: str) -> float:
    """Compute normalized lexical overlap between query and memory text."""
    q_tokens = tokenize(query)
    t_tokens = tokenize(text)
    if not q_tokens or not t_tokens:
        return 0.0
    hits = len(q_tokens & t_tokens)
    return round(hits / len(q_tokens), 4)


def recency_boost(updated_or_created_iso: str | None) -> float:
    """Return a gentle 0.0..1.0 recency signal favoring fresher memories."""
    if not updated_or_created_iso:
        return 0.5
    try:
        dt = datetime.fromisoformat(updated_or_created_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_days = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
        return round(1.0 / (1.0 + age_days / 30.0), 4)
    except ValueError:
        return 0.5


def compute_hybrid_score(
    *,
    query: str,
    query_embedding: list[float] | None,
    candidate: dict[str, Any],
    mode: str = "hybrid",
) -> float:
    """Compute final 0.0..1.0 relevance score honoring retrieval mode."""
    text = f"{candidate.get('summary', '')} {candidate.get('content', '')}"
    kw_score = keyword_overlap_score(query, text)
    cand_vec = candidate.get("embedding")
    vec_score = (
        cosine_similarity(query_embedding, cand_vec)
        if (query_embedding is not None and isinstance(cand_vec, list))
        else None
    )

    if mode == "keyword" or vec_score is None:
        base_match = kw_score
    elif mode == "semantic":
        base_match = vec_score
    else:
        base_match = 0.65 * vec_score + 0.35 * kw_score

    importance = float(candidate.get("importance_score", 0.5))
    confidence = float(candidate.get("confidence_score", 0.8))
    recency = recency_boost(candidate.get("updated_at") or candidate.get("created_at"))
    feedback = float(candidate.get("feedback_score", 0))
    feedback_adj = max(-0.1, min(0.1, feedback * 0.02))

    # Do not promote completely unrelated memories solely due to high importance
    if base_match == 0.0:
        return 0.0

    score = 0.72 * base_match + 0.13 * importance + 0.08 * confidence + 0.07 * recency + feedback_adj
    return round(max(0.0, min(1.0, score)), 4)
