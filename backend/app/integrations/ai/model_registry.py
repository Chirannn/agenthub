"""Centralized Capability-Aware Model Registry for AgentHub."""

from dataclasses import asdict, dataclass, field
from typing import Any

from app.integrations.ai.schemas import ProviderModelInfo


@dataclass(slots=True)
class ModelCapabilityProfile:
    """Verified capability metadata for a specific AI model."""

    model_id: str
    provider: str
    display_name: str
    version: str = "latest"
    input_modalities: list[str] = field(default_factory=lambda: ["text"])
    output_modalities: list[str] = field(default_factory=lambda: ["text"])
    supports_text: bool = True
    supports_vision: bool = False
    supports_ocr: bool = False
    supports_image_generation: bool = False
    supports_audio: bool = False
    supports_video: bool = False
    supports_tool_calling: bool = False
    supports_structured_output: bool = False
    context_window: int | None = None
    max_output_tokens: int | None = None
    supports_streaming: bool = True
    categories: list[str] = field(default_factory=lambda: ["text"])
    available: bool = True
    deprecated: bool = False
    quality_tier: str = "standard"  # fast | standard | high
    latency_tier: str = "medium"  # low | medium | high

    def supports_capability(self, capability: str) -> bool:
        """Return True if this model supports the requested capability or category."""
        cap = capability.lower().strip()
        if cap in ("text", "nlp", "chat"):
            return self.supports_text
        if cap in ("vision", "image", "image_understanding", "vqa", "multimodal"):
            return self.supports_vision
        if cap == "ocr":
            return self.supports_ocr or self.supports_vision
        if cap in ("image_generation", "image_gen"):
            return self.supports_image_generation
        if cap == "audio":
            return self.supports_audio
        if cap == "video":
            return self.supports_video
        if cap in ("tool_calling", "tools"):
            return self.supports_tool_calling
        if cap in ("structured_output", "json"):
            return self.supports_structured_output
        if cap == "embedding":
            return "embedding" in self.categories
        return cap in self.categories

    def to_provider_model_info(self, *, source: str = "registry", available: bool | None = None) -> ProviderModelInfo:
        """Convert profile to ProviderModelInfo for API responses."""
        return ProviderModelInfo(
            id=self.model_id,
            display_name=self.display_name,
            provider=self.provider,
            version=self.version,
            context_window=self.context_window,
            max_output_tokens=self.max_output_tokens,
            supports_streaming=self.supports_streaming,
            input_modalities=list(self.input_modalities),
            output_modalities=list(self.output_modalities),
            supports_text=self.supports_text,
            supports_vision=self.supports_vision,
            supports_ocr=self.supports_ocr,
            supports_image_generation=self.supports_image_generation,
            supports_audio=self.supports_audio,
            supports_video=self.supports_video,
            supports_tool_calling=self.supports_tool_calling,
            supports_structured_output=self.supports_structured_output,
            categories=list(self.categories),
            available=self.available if available is None else available,
            deprecated=self.deprecated,
            source=source,
            metadata={"quality_tier": self.quality_tier, "latency_tier": self.latency_tier},
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_VERIFIED_PROFILES: list[ModelCapabilityProfile] = [
    # --- Google Gemini ---
    ModelCapabilityProfile(
        model_id="gemini-3.5-flash-lite",
        provider="gemini",
        display_name="Gemini 3.5 Flash Lite",
        version="3.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding", "fast"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-3.5-flash",
        provider="gemini",
        display_name="Gemini 3.5 Flash",
        version="3.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding", "fast"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-3.8-flash",
        provider="gemini",
        display_name="Gemini 3.8 Flash",
        version="3.8",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding", "fast"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-2.5-flash",
        provider="gemini",
        display_name="Gemini 2.5 Flash",
        version="2.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding", "fast"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-2.5-pro",
        provider="gemini",
        display_name="Gemini 2.5 Pro",
        version="2.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=65_536,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="gemini-2.0-flash",
        provider="gemini",
        display_name="Gemini 2.0 Flash",
        version="2.0",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "vision", "ocr", "multimodal", "coding", "fast"],
        quality_tier="standard",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-1.5-flash",
        provider="gemini",
        display_name="Gemini 1.5 Flash",
        version="1.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=1_048_576,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "vision", "ocr", "multimodal", "fast"],
        quality_tier="standard",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="gemini-1.5-pro",
        provider="gemini",
        display_name="Gemini 1.5 Pro",
        version="1.5",
        input_modalities=["text", "image", "audio", "video"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_audio=True,
        supports_video=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=2_097_152,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="gemini-embedding-001",
        provider="gemini",
        display_name="Gemini Embedding 001",
        version="001",
        input_modalities=["text"],
        output_modalities=["embedding"],
        supports_text=False,
        supports_vision=False,
        supports_streaming=False,
        context_window=2_048,
        max_output_tokens=None,
        categories=["embedding"],
        quality_tier="standard",
        latency_tier="low",
    ),
    # --- Groq ---
    ModelCapabilityProfile(
        model_id="llama-3.3-70b-versatile",
        provider="groq",
        display_name="Llama 3.3 70B Versatile",
        version="3.3",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=128_000,
        max_output_tokens=32_768,
        supports_streaming=True,
        categories=["text", "reasoning", "coding"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="llama-3.1-8b-instant",
        provider="groq",
        display_name="Llama 3.1 8B Instant",
        version="3.1",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=128_000,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "fast"],
        quality_tier="standard",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="meta-llama/llama-4-scout-17b-16e-instruct",
        provider="groq",
        display_name="Llama 4 Scout 17B Vision",
        version="4",
        input_modalities=["text", "image"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=131_072,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "vision", "ocr", "multimodal", "fast"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="meta-llama/llama-4-maverick-17b-128e-instruct",
        provider="groq",
        display_name="Llama 4 Maverick 17B Vision",
        version="4",
        input_modalities=["text", "image"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=True,
        supports_ocr=True,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=131_072,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "reasoning", "vision", "ocr", "multimodal", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="deepseek-r1-distill-llama-70b",
        provider="groq",
        display_name="DeepSeek R1 Distill Llama 70B",
        version="r1",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=False,
        supports_structured_output=True,
        context_window=128_000,
        max_output_tokens=16_384,
        supports_streaming=True,
        categories=["text", "reasoning", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="qwen-qwq-32b",
        provider="groq",
        display_name="Qwen QwQ 32B",
        version="32b",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=128_000,
        max_output_tokens=16_384,
        supports_streaming=True,
        categories=["text", "reasoning", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="qwen/qwen3.8-27b",
        provider="groq",
        display_name="Qwen 3.8 27B",
        version="3.8",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=131_072,
        max_output_tokens=16_384,
        supports_streaming=True,
        categories=["text", "reasoning", "coding"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="openai/gpt-oss-120b",
        provider="groq",
        display_name="GPT OSS 120B",
        version="120b",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=131_072,
        max_output_tokens=16_384,
        supports_streaming=True,
        categories=["text", "reasoning", "coding"],
        quality_tier="high",
        latency_tier="medium",
    ),
    ModelCapabilityProfile(
        model_id="openai/gpt-oss-20b",
        provider="groq",
        display_name="GPT OSS 20B",
        version="20b",
        input_modalities=["text"],
        output_modalities=["text"],
        supports_text=True,
        supports_vision=False,
        supports_tool_calling=True,
        supports_structured_output=True,
        context_window=131_072,
        max_output_tokens=8_192,
        supports_streaming=True,
        categories=["text", "fast"],
        quality_tier="standard",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="whisper-large-v3",
        provider="groq",
        display_name="Whisper Large V3",
        version="v3",
        input_modalities=["audio"],
        output_modalities=["text"],
        supports_text=False,
        supports_vision=False,
        supports_audio=True,
        supports_streaming=False,
        categories=["audio"],
        quality_tier="high",
        latency_tier="low",
    ),
    ModelCapabilityProfile(
        model_id="whisper-large-v3-turbo",
        provider="groq",
        display_name="Whisper Large V3 Turbo",
        version="v3-turbo",
        input_modalities=["audio"],
        output_modalities=["text"],
        supports_text=False,
        supports_vision=False,
        supports_audio=True,
        supports_streaming=False,
        categories=["audio", "fast"],
        quality_tier="standard",
        latency_tier="low",
    ),
]


class ModelCapabilityRegistry:
    """Centralized registry of model capabilities across providers."""

    def __init__(self) -> None:
        self._profiles: dict[tuple[str, str], ModelCapabilityProfile] = {
            (p.provider, p.model_id): p for p in _VERIFIED_PROFILES
        }

    @staticmethod
    def is_placeholder_model(provider: str, model_id: str | None) -> bool:
        """Detect unreplaced placeholder names like 'Gemini', 'Groq', or 'default'."""
        if not model_id or not model_id.strip():
            return True
        low = model_id.strip().lower()
        return low in {provider.lower().strip(), "gemini", "groq", "google", "default", "none", "unset"} or " " in low

    def get(self, provider: str, model_id: str) -> ModelCapabilityProfile | None:
        """Retrieve a verified capability profile for (provider, model_id)."""
        prov = provider.lower().strip()
        mid = model_id.strip()
        exact = self._profiles.get((prov, mid))
        if exact:
            return exact
        # Prefix match for versioned model aliases (e.g., gemini-2.5-flash-preview-...)
        for (p_slug, p_mid), profile in self._profiles.items():
            if p_slug == prov and (mid.startswith(p_mid) or p_mid.startswith(mid)):
                return profile
        return None

    def register(self, profile: ModelCapabilityProfile) -> None:
        """Register or update a model capability profile."""
        self._profiles[(profile.provider.lower().strip(), profile.model_id.strip())] = profile

    def list_profiles(
        self,
        *,
        provider: str | None = None,
        capability: str | None = None,
        include_deprecated: bool = False,
    ) -> list[ModelCapabilityProfile]:
        """List registered model profiles optionally filtered by provider and capability."""
        results: list[ModelCapabilityProfile] = []
        for profile in self._profiles.values():
            if not include_deprecated and profile.deprecated:
                continue
            if provider and profile.provider != provider.lower().strip():
                continue
            if capability and not profile.supports_capability(capability):
                continue
            results.append(profile)
        return results

    def infer_fallback_profile(self, provider: str, model_id: str) -> ModelCapabilityProfile:
        """Build a conservative profile for an unknown model discovered from a provider API."""
        known = self.get(provider, model_id)
        if known:
            return known
        lower = model_id.lower()
        is_embed = "embed" in lower
        is_whisper = "whisper" in lower
        # Only mark vision if explicitly indicated in verified model family name
        is_vision = any(tok in lower for tok in ("vision", "llama-4-scout", "llama-4-maverick", "gemini-1.5", "gemini-2.0", "gemini-2.5"))
        cats: list[str] = []
        if is_embed:
            cats.append("embedding")
        elif is_whisper:
            cats.append("audio")
        else:
            cats.append("text")
            if is_vision:
                cats.extend(["vision", "ocr", "multimodal"])
        return ModelCapabilityProfile(
            model_id=model_id,
            provider=provider.lower().strip(),
            display_name=model_id,
            input_modalities=["image", "text"] if is_vision else (["audio"] if is_whisper else ["text"]),
            output_modalities=["embedding"] if is_embed else ["text"],
            supports_text=not is_embed and not is_whisper,
            supports_vision=is_vision,
            supports_ocr=is_vision,
            supports_audio=is_whisper,
            supports_streaming=not is_embed and not is_whisper,
            categories=cats,
        )

    def get_recommended_default(self, provider: str, capability: str = "text") -> str | None:
        """Return the highest-priority recommended model ID for a provider and capability."""
        candidates = self.list_profiles(provider=provider, capability=capability)
        if not candidates:
            return None
        tier_rank = {"high": 0, "standard": 1, "fast": 2}
        latency_rank = {"low": 0, "medium": 1, "high": 2}
        candidates.sort(key=lambda p: (tier_rank.get(p.quality_tier, 9), latency_rank.get(p.latency_tier, 9)))
        return candidates[0].model_id


model_capability_registry = ModelCapabilityRegistry()
