"""Intelligent Memory Evolution Engine inspecting quality, staleness, duplicates, and conflicts safely."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.memory.ingestion import memory_ingestion_engine


class MemoryMaintenanceSuggestion(BaseModel):
    """Non-destructive maintenance recommendation preserving provenance and user ownership."""

    suggestion_id: str = Field(default_factory=lambda: f"memadv-{uuid4().hex[:10]}")
    suggestion_type: Literal["stale_entry", "duplicate_group", "conflict_review", "metadata_enrichment"]
    memory_ids: list[str]
    project_key: str | None = None
    reason: str
    recommended_action: str
    requires_user_confirmation: bool = True


class MemoryEvolutionReport(BaseModel):
    """User-scoped memory health and evolution report."""

    user_id: str
    total_active_memories: int
    stale_count: int
    superseded_count: int
    duplicate_clusters: int
    usefulness_score_avg: float
    suggestions: list[MemoryMaintenanceSuggestion]
    privacy_policy: str = "User-isolated inspection only; memories are never silently rewritten."


class MemoryEvolutionEngine:
    """Evaluates memory usefulness, freshness, duplicates, and conflicts without silent mutations."""

    @staticmethod
    def _token_set(text: str) -> set[str]:
        return {w for w in text.lower().split() if len(w) >= 4}

    def analyze_user_memories(self, *, user_id: str, stale_days: int = 30) -> MemoryEvolutionReport:
        records = memory_ingestion_engine.get_user_records(user_id)
        active = [r for r in records if r.get("retention_status") == "active"]
        superseded = [r for r in records if r.get("retention_status") == "superseded"]
        expired = [r for r in records if r.get("retention_status") == "expired"]

        suggestions: list[MemoryMaintenanceSuggestion] = []
        now = datetime.now(timezone.utc)

        # 1. Identify stale or expired records
        stale_ids: list[str] = [str(r["id"]) for r in expired]
        for rec in active:
            raw_ts = rec.get("updated_at") or rec.get("created_at")
            if isinstance(raw_ts, str):
                try:
                    dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    if (now - dt).days >= stale_days and rec.get("retention_policy") != "pinned":
                        stale_ids.append(str(rec["id"]))
                except ValueError:
                    pass
        if stale_ids:
            suggestions.append(
                MemoryMaintenanceSuggestion(
                    suggestion_type="stale_entry",
                    memory_ids=stale_ids[:10],
                    reason=f"Detected {len(stale_ids)} stale or expired memory record(s).",
                    recommended_action="Archive or remove outdated memories to keep retrieval sharp.",
                )
            )

        # 2. Identify near-duplicate active clusters (word Jaccard >= 0.55)
        dup_clusters = 0
        seen_pairs: set[tuple[str, str]] = set()
        for i, rec_a in enumerate(active):
            tok_a = self._token_set(str(rec_a.get("content", "")))
            if not tok_a:
                continue
            for rec_b in active[i + 1 :]:
                if rec_a.get("project_key") != rec_b.get("project_key"):
                    continue
                tok_b = self._token_set(str(rec_b.get("content", "")))
                if not tok_b:
                    continue
                jaccard = len(tok_a & tok_b) / len(tok_a | tok_b)
                if jaccard >= 0.55:
                    pair = (str(rec_a["id"]), str(rec_b["id"]))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        dup_clusters += 1
                        suggestions.append(
                            MemoryMaintenanceSuggestion(
                                suggestion_type="duplicate_group",
                                memory_ids=[pair[0], pair[1]],
                                project_key=rec_a.get("project_key"),
                                reason=f"High semantic overlap ({round(jaccard, 2)}) between active memories.",
                                recommended_action="Suggest user-approved consolidation preserving provenance.",
                            )
                        )

        # 3. Conflict / metadata check
        if superseded:
            suggestions.append(
                MemoryMaintenanceSuggestion(
                    suggestion_type="conflict_review",
                    memory_ids=[str(r["id"]) for r in superseded[:10]],
                    reason=f"{len(superseded)} conflicting memory record(s) have been superseded.",
                    recommended_action="Confirm cleanup of superseded conflicts if no longer needed for history.",
                )
            )

        untagged = [str(r["id"]) for r in active if not r.get("project_key")]
        if len(untagged) >= 3:
            suggestions.append(
                MemoryMaintenanceSuggestion(
                    suggestion_type="metadata_enrichment",
                    memory_ids=untagged[:10],
                    reason=f"{len(untagged)} active memory item(s) lack project_key scoping metadata.",
                    recommended_action="Tag active memories with project_key for cleaner workspace isolation.",
                )
            )

        scores = [float(r.get("importance_score", 0.5)) for r in active]
        avg_score = round(sum(scores) / len(scores), 3) if scores else 0.0

        return MemoryEvolutionReport(
            user_id=user_id,
            total_active_memories=len(active),
            stale_count=len(stale_ids),
            superseded_count=len(superseded),
            duplicate_clusters=dup_clusters,
            usefulness_score_avg=avg_score,
            suggestions=suggestions,
        )


memory_evolution_engine = MemoryEvolutionEngine()
