"""Dynamic AI model routing configuration service backed by PostgreSQL."""

import asyncio
from dataclasses import dataclass, field, asdict
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import is_db_recently_unavailable, mark_db_unavailable
from app.models.model_registry import ModelConfig, ModelProvider

logger = get_logger("agenthub.ai.config")

AGENT_SLUGS = (
    "manager",
    "planner",
    "research",
    "analysis",
    "coding",
    "writing",
    "verification",
    "memory",
    "tools",
)


@dataclass
class AgentModelAssignment:
    """Model override bound to a specialized AgentHub agent role."""

    provider: str
    model: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@dataclass
class ModelPricing:
    """Optional user-configured pricing (USD per 1M tokens) for cost estimation."""

    input_per_1m_usd: float
    output_per_1m_usd: float


@dataclass
class AIRuntimeConfig:
    """Active routing, generation, and agent-assignment configuration."""

    default_provider: str = "gemini"
    default_models: dict[str, str] = field(default_factory=dict)
    fallback_enabled: bool = True
    fallback_provider: str | None = "groq"
    approved_providers: list[str] = field(default_factory=lambda: ["gemini", "groq"])
    default_temperature: float = 0.3
    default_max_tokens: int = 2048
    agent_assignments: dict[str, dict[str, Any]] = field(default_factory=dict)
    pricing: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AIConfigService:
    """Manages active AI routing configuration and PostgreSQL persistence."""

    def __init__(self) -> None:
        self._runtime_config: AIRuntimeConfig | None = None

    def get_runtime_config(self) -> AIRuntimeConfig:
        """Return active runtime configuration initialized from environment defaults."""
        if self._runtime_config is None:
            settings = get_settings()
            default_models: dict[str, str] = {}
            if settings.GEMINI_MODEL:
                default_models["gemini"] = settings.GEMINI_MODEL
            if settings.GROQ_MODEL:
                default_models["groq"] = settings.GROQ_MODEL

            default_provider = "gemini"
            fallback_provider: str | None = "groq"
            if not settings.GEMINI_API_KEY and settings.GROQ_API_KEY:
                default_provider = "groq"
                fallback_provider = "gemini"

            self._runtime_config = AIRuntimeConfig(
                default_provider=default_provider,
                default_models=default_models,
                fallback_enabled=True,
                fallback_provider=fallback_provider,
                approved_providers=["gemini", "groq"],
            )
        return self._runtime_config

    def reset_cache(self) -> None:
        """Reset cached configuration (used in tests or settings reload)."""
        self._runtime_config = None

    def get_model_for_provider(self, provider_slug: str) -> str | None:
        """Return configured active model identifier for a provider, ignoring placeholder names."""
        cfg = self.get_runtime_config()
        candidate: str | None = None
        if provider_slug in cfg.default_models and cfg.default_models[provider_slug]:
            candidate = cfg.default_models[provider_slug]
        else:
            settings = get_settings()
            if provider_slug == "gemini":
                candidate = settings.GEMINI_MODEL or None
            elif provider_slug == "groq":
                candidate = settings.GROQ_MODEL or None

        if candidate and candidate.strip().lower() not in {provider_slug.lower(), "gemini", "groq", "default"}:
            return candidate.strip()
        if provider_slug == "gemini":
            return "gemini-3.5-flash-lite"
        if provider_slug == "groq":
            return "qwen/qwen3.8-27b"
        return None

    def estimate_cost_usd(self, model_id: str, prompt_tokens: int, completion_tokens: int) -> float | None:
        """Compute estimated USD cost only when reliable pricing is configured."""
        cfg = self.get_runtime_config()
        rates = cfg.pricing.get(model_id)
        if not rates:
            return None
        in_rate = float(rates.get("input_per_1m_usd", 0.0))
        out_rate = float(rates.get("output_per_1m_usd", 0.0))
        if in_rate <= 0.0 and out_rate <= 0.0:
            return None
        return round(
            (prompt_tokens / 1_000_000) * in_rate + (completion_tokens / 1_000_000) * out_rate,
            8,
        )

    async def load_from_db(self, session: AsyncSession) -> AIRuntimeConfig:
        """Load persisted provider and routing configuration from PostgreSQL."""
        cfg = self.get_runtime_config()
        if isinstance(session, AsyncSession) and is_db_recently_unavailable():
            return cfg
        try:
            if isinstance(session, AsyncSession):
                result = await asyncio.wait_for(session.execute(select(ModelProvider)), timeout=1.5)
            else:
                result = await session.execute(select(ModelProvider))
            providers = result.scalars().all()
            if not providers:
                return cfg

            approved: list[str] = []
            for prov in providers:
                if prov.is_enabled:
                    approved.append(prov.slug)
                if prov.is_default:
                    cfg.default_provider = prov.slug
                if prov.is_fallback:
                    cfg.fallback_provider = prov.slug
                settings_json = prov.settings_json or {}
                if settings_json.get("active_model"):
                    cfg.default_models[prov.slug] = str(settings_json["active_model"])
                if prov.slug == cfg.default_provider:
                    if "fallback_enabled" in settings_json:
                        cfg.fallback_enabled = bool(settings_json["fallback_enabled"])
                    if "default_temperature" in settings_json:
                        cfg.default_temperature = float(settings_json["default_temperature"])
                    if "default_max_tokens" in settings_json:
                        cfg.default_max_tokens = int(settings_json["default_max_tokens"])
                    if isinstance(settings_json.get("agent_assignments"), dict):
                        cfg.agent_assignments = settings_json["agent_assignments"]
                    if isinstance(settings_json.get("pricing"), dict):
                        cfg.pricing = settings_json["pricing"]

            if approved:
                cfg.approved_providers = approved
        except Exception as exc:
            if isinstance(session, AsyncSession):
                mark_db_unavailable()
            logger.debug("Skipping DB AI config load (using runtime config): %s", exc)
        return cfg

    async def update_config(
        self,
        *,
        default_provider: str | None = None,
        default_models: dict[str, str] | None = None,
        fallback_enabled: bool | None = None,
        fallback_provider: str | None = None,
        approved_providers: list[str] | None = None,
        default_temperature: float | None = None,
        default_max_tokens: int | None = None,
        agent_assignments: dict[str, dict[str, Any]] | None = None,
        pricing: dict[str, dict[str, float]] | None = None,
        session: AsyncSession | None = None,
    ) -> tuple[AIRuntimeConfig, bool]:
        """Validate, apply immediately, and persist configuration to PostgreSQL."""
        cfg = self.get_runtime_config()

        if approved_providers is not None:
            cfg.approved_providers = [p.lower().strip() for p in approved_providers if p.strip()]
        if default_provider is not None:
            slug = default_provider.lower().strip()
            if slug not in cfg.approved_providers:
                raise ValueError(f"Provider '{slug}' is not in approved_providers.")
            cfg.default_provider = slug
        if default_models is not None:
            for k, v in default_models.items():
                if v.strip():
                    cfg.default_models[k.lower().strip()] = v.strip()
                else:
                    cfg.default_models.pop(k.lower().strip(), None)
        if fallback_enabled is not None:
            cfg.fallback_enabled = fallback_enabled
        if fallback_provider is not None:
            fb = fallback_provider.lower().strip() if fallback_provider else None
            if fb and fb not in cfg.approved_providers:
                raise ValueError(f"Fallback provider '{fb}' must be an approved provider.")
            cfg.fallback_provider = fb
        if default_temperature is not None:
            cfg.default_temperature = default_temperature
        if default_max_tokens is not None:
            cfg.default_max_tokens = default_max_tokens
        if agent_assignments is not None:
            cleaned: dict[str, dict[str, Any]] = {}
            for agent_slug, binding in agent_assignments.items():
                prov_slug = str(binding.get("provider", cfg.default_provider)).lower().strip()
                if prov_slug not in cfg.approved_providers:
                    raise ValueError(f"Agent '{agent_slug}' assigned unapproved provider '{prov_slug}'.")
                cleaned[agent_slug] = {
                    "provider": prov_slug,
                    "model": binding.get("model"),
                    "temperature": binding.get("temperature"),
                    "max_tokens": binding.get("max_tokens"),
                }
            cfg.agent_assignments = cleaned
        if pricing is not None:
            cfg.pricing = pricing

        persisted = False
        if session is not None:
            persisted = await self._persist_to_db(session, cfg)
        return cfg, persisted

    async def _persist_to_db(self, session: AsyncSession, cfg: AIRuntimeConfig) -> bool:
        """Upsert ModelProvider and ModelConfig rows in PostgreSQL."""
        provider_meta = {
            "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta"),
            "groq": ("Groq", "https://api.groq.com/openai/v1"),
        }
        try:
            for slug, (display_name, base_url) in provider_meta.items():
                res = await session.execute(select(ModelProvider).where(ModelProvider.slug == slug))
                prov = res.scalar_one_or_none()
                settings_payload: dict[str, Any] = {
                    "active_model": cfg.default_models.get(slug),
                    "fallback_enabled": cfg.fallback_enabled,
                    "default_temperature": cfg.default_temperature,
                    "default_max_tokens": cfg.default_max_tokens,
                }
                if slug == cfg.default_provider:
                    settings_payload["agent_assignments"] = cfg.agent_assignments
                    settings_payload["pricing"] = cfg.pricing

                if prov is None:
                    prov = ModelProvider(
                        name=display_name,
                        slug=slug,
                        provider_type="cloud",
                        base_url=base_url,
                        is_enabled=slug in cfg.approved_providers,
                        is_default=slug == cfg.default_provider,
                        is_fallback=slug == cfg.fallback_provider,
                        settings_json=settings_payload,
                    )
                    session.add(prov)
                    await session.flush()
                else:
                    prov.is_enabled = slug in cfg.approved_providers
                    prov.is_default = slug == cfg.default_provider
                    prov.is_fallback = slug == cfg.fallback_provider
                    merged = dict(prov.settings_json or {})
                    merged.update(settings_payload)
                    prov.settings_json = merged

                active_model = cfg.default_models.get(slug)
                if active_model:
                    await self._upsert_model_config(
                        session,
                        provider_id=prov.id,
                        model_identifier=active_model,
                        temperature=cfg.default_temperature,
                        max_tokens=cfg.default_max_tokens,
                        is_default=(slug == cfg.default_provider),
                    )
            await session.commit()
            return True
        except Exception as exc:
            logger.warning("Failed to persist AI config to PostgreSQL: %s", exc)
            await session.rollback()
            return False

    async def _upsert_model_config(
        self,
        session: AsyncSession,
        *,
        provider_id: UUID,
        model_identifier: str,
        temperature: float,
        max_tokens: int,
        is_default: bool,
    ) -> None:
        res = await session.execute(
            select(ModelConfig).where(
                ModelConfig.provider_id == provider_id,
                ModelConfig.model_identifier == model_identifier,
            )
        )
        mc = res.scalar_one_or_none()
        if mc is None:
            mc = ModelConfig(
                provider_id=provider_id,
                display_name=model_identifier,
                model_identifier=model_identifier,
                max_output_tokens=max_tokens,
                default_temperature=temperature,
                is_active=True,
                is_default=is_default,
            )
            session.add(mc)
        else:
            mc.default_temperature = temperature
            mc.max_output_tokens = max_tokens
            mc.is_active = True
            mc.is_default = is_default


ai_config_service = AIConfigService()
