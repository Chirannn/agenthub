"""Memory retention policies, expiration calculation, and user preference state."""

from datetime import datetime, timedelta, timezone

from app.memory.schemas import MemoryCategory, RetentionPolicy

DEFAULT_POLICY_BY_CATEGORY: dict[MemoryCategory, RetentionPolicy] = {
    "short_term": "ephemeral",
    "working": "ephemeral",
    "episodic": "standard",
    "long_term": "long_lived",
    "semantic": "long_lived",
}

TTL_BY_POLICY: dict[RetentionPolicy, timedelta | None] = {
    "ephemeral": timedelta(hours=4),
    "standard": timedelta(days=90),
    "long_lived": timedelta(days=365),
    "pinned": None,
}


class RetentionManager:
    """Manages expiration rules and per-user memory enablement preferences."""

    def __init__(self) -> None:
        self._user_preferences: dict[str, dict] = {}

    def clear(self) -> None:
        self._user_preferences.clear()

    def get_preferences(self, user_id: str) -> dict:
        return dict(
            self._user_preferences.get(
                user_id,
                {
                    "memory_enabled": True,
                    "default_retention_policy": "standard",
                    "auto_ingest_tasks": True,
                },
            )
        )

    def update_preferences(
        self,
        user_id: str,
        *,
        memory_enabled: bool | None = None,
        default_retention_policy: RetentionPolicy | None = None,
        auto_ingest_tasks: bool | None = None,
    ) -> dict:
        prefs = self.get_preferences(user_id)
        if memory_enabled is not None:
            prefs["memory_enabled"] = memory_enabled
        if default_retention_policy is not None:
            prefs["default_retention_policy"] = default_retention_policy
        if auto_ingest_tasks is not None:
            prefs["auto_ingest_tasks"] = auto_ingest_tasks
        self._user_preferences[user_id] = prefs
        return dict(prefs)

    @staticmethod
    def resolve_policy(memory_type: MemoryCategory, explicit: RetentionPolicy | None) -> RetentionPolicy:
        if explicit is not None:
            return explicit
        return DEFAULT_POLICY_BY_CATEGORY.get(memory_type, "standard")

    @staticmethod
    def compute_expires_at(policy: RetentionPolicy, *, now: datetime | None = None) -> str | None:
        delta = TTL_BY_POLICY.get(policy)
        if delta is None:
            return None
        base = now or datetime.now(timezone.utc)
        return (base + delta).isoformat()

    @staticmethod
    def is_expired(expires_at_iso: str | None, *, now: datetime | None = None) -> bool:
        if not expires_at_iso:
            return False
        try:
            exp = datetime.fromisoformat(expires_at_iso.replace("Z", "+00:00"))
            ref = now or datetime.now(timezone.utc)
            return exp <= ref
        except ValueError:
            return False


retention_manager = RetentionManager()
