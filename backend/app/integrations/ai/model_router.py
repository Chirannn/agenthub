"""Capability-Aware Intelligent Model Router for AgentHub."""

from dataclasses import dataclass, field

from app.integrations.ai.base import AIProvider, AIRequest
from app.integrations.ai.exceptions import ProviderConfigurationError
from app.integrations.ai.model_registry import (
    ModelCapabilityProfile,
    ModelCapabilityRegistry,
    model_capability_registry,
)
from app.integrations.ai.registry import AIProviderRegistry
from app.services.ai_config_service import AIConfigService, ai_config_service


@dataclass(slots=True)
class ModelSelectionResult:
    """Result of capability-aware model selection."""

    provider_slug: str
    model_id: str
    profile: ModelCapabilityProfile
    rationale: str
    required_capabilities: list[str] = field(default_factory=list)


class IntelligentModelRouter:
    """Selects the best compatible model & provider based on task and modality requirements."""

    def __init__(
        self,
        *,
        capability_registry: ModelCapabilityRegistry | None = None,
        config_service: AIConfigService | None = None,
    ) -> None:
        self.capabilities = capability_registry or model_capability_registry
        self.config_service = config_service or ai_config_service

    @staticmethod
    def infer_required_capabilities(request: AIRequest) -> list[str]:
        """Determine required capabilities from request modalities and task metadata."""
        caps: list[str] = list(request.required_capabilities or [])
        if request.has_images and "vision" not in caps:
            caps.append("vision")
        if request.task_category:
            cat = request.task_category.lower().strip()
            if cat in ("ocr", "document_ocr") and "ocr" not in caps:
                caps.append("ocr")
            elif cat in ("coding", "debugging", "code_generation") and "coding" not in caps:
                caps.append("coding")
            elif cat in ("reasoning", "analysis", "complex_reasoning", "planning") and "reasoning" not in caps:
                caps.append("reasoning")
            elif cat in ("fast", "classification", "simple_qa") and "fast" not in caps:
                caps.append("fast")
        if not caps:
            caps.append("text")
        return caps

    @staticmethod
    def estimate_context_tokens(request: AIRequest) -> int:
        """Rough character-based token estimate for context-window filtering."""
        chars = len(request.system_instruction or "")
        for msg in request.messages:
            chars += len(msg.content or "")
            for part in msg.parts:
                if part.text:
                    chars += len(part.text)
        return max(1, chars // 4)

    def _is_model_compatible(
        self,
        profile: ModelCapabilityProfile,
        required_caps: list[str],
        min_context_tokens: int,
    ) -> bool:
        if not profile.available or profile.deprecated:
            return False
        for cap in required_caps:
            if not profile.supports_capability(cap):
                return False
        if profile.context_window is not None and min_context_tokens > profile.context_window:
            return False
        return True

    def _score_candidate(
        self,
        profile: ModelCapabilityProfile,
        *,
        preferred_provider: str,
        required_caps: list[str],
        prefer_low_latency: bool,
    ) -> tuple[int, int, int, int]:
        """Lower tuple = higher priority."""
        prov_rank = 0 if profile.provider == preferred_provider else 1
        tier_rank = {"high": 0, "standard": 1, "fast": 2}.get(profile.quality_tier, 2)
        latency_rank = {"low": 0, "medium": 1, "high": 2}.get(profile.latency_tier, 1)
        if prefer_low_latency or "fast" in required_caps:
            return (prov_rank, latency_rank, tier_rank, 0)
        return (prov_rank, tier_rank, latency_rank, 0)

    def select_model(
        self,
        request: AIRequest,
        *,
        provider_registry: AIProviderRegistry,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
        prefer_low_latency: bool = False,
        require_configured: bool = True,
    ) -> ModelSelectionResult:
        """Select a compatible provider and model for the request."""
        cfg = self.config_service.get_runtime_config()
        required_caps = self.infer_required_capabilities(request)
        min_tokens = self.estimate_context_tokens(request)
        pref_prov = (preferred_provider or request.provider or cfg.default_provider).lower().strip()

        # 1. Explicit model requested: validate capability before honoring it
        explicit_model = (preferred_model or request.model or "").strip()
        if explicit_model and not self.capabilities.is_placeholder_model(pref_prov, explicit_model):
            target_prov = pref_prov
            provider_obj = provider_registry.get(target_prov)
            if provider_obj is not None and (not require_configured or provider_obj.is_configured):
                profile = self.capabilities.infer_fallback_profile(target_prov, explicit_model)
                if self._is_model_compatible(profile, required_caps, min_tokens):
                    return ModelSelectionResult(
                        provider_slug=target_prov,
                        model_id=explicit_model,
                        profile=profile,
                        rationale=f"Explicit model '{explicit_model}' on '{target_prov}' matches {required_caps}.",
                        required_capabilities=required_caps,
                    )
                if "vision" in required_caps and not profile.supports_vision:
                    # Never silently use a text-only model for vision; search for a compatible vision model
                    pass
                else:
                    raise ProviderConfigurationError(
                        f"Model '{explicit_model}' on '{target_prov}' does not support required capabilities: {required_caps}.",
                        provider=target_prov,
                    )

        # 2. Check configured default model for preferred provider if valid & compatible
        default_for_pref = self.config_service.get_model_for_provider(pref_prov)
        pref_provider_obj = provider_registry.get(pref_prov)
        if (
            default_for_pref
            and not self.capabilities.is_placeholder_model(pref_prov, default_for_pref)
            and pref_prov in cfg.approved_providers
            and pref_provider_obj is not None
            and (not require_configured or pref_provider_obj.is_configured)
        ):
            profile = self.capabilities.infer_fallback_profile(pref_prov, default_for_pref)
            if self._is_model_compatible(profile, required_caps, min_tokens):
                return ModelSelectionResult(
                    provider_slug=pref_prov,
                    model_id=default_for_pref,
                    profile=profile,
                    rationale=f"Configured default model '{default_for_pref}' on '{pref_prov}' satisfies {required_caps}.",
                    required_capabilities=required_caps,
                )

        # 3. Search all approved, configured providers for the best compatible model
        candidates: list[ModelCapabilityProfile] = []
        for slug in cfg.approved_providers:
            prov_obj: AIProvider | None = provider_registry.get(slug)
            if prov_obj is None:
                continue
            if require_configured and not prov_obj.is_configured:
                continue
            for profile in self.capabilities.list_profiles(provider=slug):
                if self._is_model_compatible(profile, required_caps, min_tokens):
                    candidates.append(profile)

        if not candidates:
            raise ProviderConfigurationError(
                f"No configured and approved model supports required capabilities: {required_caps}.",
                provider=pref_prov,
            )

        candidates.sort(
            key=lambda p: self._score_candidate(
                p,
                preferred_provider=pref_prov,
                required_caps=required_caps,
                prefer_low_latency=prefer_low_latency,
            )
        )
        chosen = candidates[0]
        return ModelSelectionResult(
            provider_slug=chosen.provider,
            model_id=chosen.model_id,
            profile=chosen,
            rationale=f"Selected '{chosen.model_id}' ({chosen.provider}) for capabilities {required_caps}.",
            required_capabilities=required_caps,
        )

    def select_compatible_fallback(
        self,
        primary_slug: str,
        request: AIRequest,
        *,
        provider_registry: AIProviderRegistry,
    ) -> tuple[AIProvider, str] | None:
        """Select an approved, configured fallback provider whose model satisfies all required capabilities."""
        if not request.allow_fallback or request.has_side_effects:
            return None

        cfg = self.config_service.get_runtime_config()
        if not cfg.fallback_enabled:
            return None

        required_caps = self.infer_required_capabilities(request)
        min_tokens = self.estimate_context_tokens(request)

        # Ordered candidate providers: configured fallback first, then any other approved provider
        ordered_slugs: list[str] = []
        if cfg.fallback_provider:
            fb = cfg.fallback_provider.lower().strip()
            if fb != primary_slug and fb in cfg.approved_providers:
                ordered_slugs.append(fb)
        for slug in cfg.approved_providers:
            if slug != primary_slug and slug not in ordered_slugs:
                ordered_slugs.append(slug)

        for slug in ordered_slugs:
            fb_provider = provider_registry.get(slug)
            if fb_provider is None or not fb_provider.is_configured:
                continue

            # Check provider's configured default model first
            configured_model = self.config_service.get_model_for_provider(slug)
            if configured_model and not self.capabilities.is_placeholder_model(slug, configured_model):
                prof = self.capabilities.infer_fallback_profile(slug, configured_model)
                if self._is_model_compatible(prof, required_caps, min_tokens):
                    return fb_provider, configured_model

            # Otherwise find a verified compatible model on that fallback provider
            compatible = [
                p
                for p in self.capabilities.list_profiles(provider=slug)
                if self._is_model_compatible(p, required_caps, min_tokens)
            ]
            if compatible:
                compatible.sort(
                    key=lambda p: self._score_candidate(
                        p,
                        preferred_provider=slug,
                        required_caps=required_caps,
                        prefer_low_latency="fast" in required_caps,
                    )
                )
                return fb_provider, compatible[0].model_id

        return None


intelligent_model_router = IntelligentModelRouter()
