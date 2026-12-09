"""Provider registry managing configured Cloud AI adapters."""

from app.core.config import Settings, get_settings
from app.integrations.ai.base import AIProvider, ProviderStatus
from app.integrations.ai.gemini import GeminiProvider
from app.integrations.ai.groq import GroqProvider


class AIProviderRegistry:
    """Registry and factory for Cloud AI providers."""

    def __init__(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self._providers: dict[str, AIProvider] = {
            "gemini": GeminiProvider(
                api_key=cfg.GEMINI_API_KEY,
                default_model=cfg.GEMINI_MODEL,
                timeout_seconds=cfg.GEMINI_TIMEOUT_SECONDS,
                max_retries=cfg.GEMINI_MAX_RETRIES,
            ),
            "groq": GroqProvider(
                api_key=cfg.GROQ_API_KEY,
                default_model=cfg.GROQ_MODEL,
                timeout_seconds=cfg.GROQ_TIMEOUT_SECONDS,
                max_retries=cfg.GROQ_MAX_RETRIES,
            ),
        }

    def get(self, slug: str) -> AIProvider | None:
        """Retrieve a provider instance by slug."""
        return self._providers.get(slug.lower())

    def list_providers(self) -> list[AIProvider]:
        """Return all registered provider instances."""
        return list(self._providers.values())

    def list_configuration_statuses(self) -> list[ProviderStatus]:
        """Return safe configuration status for every registered provider."""
        return [provider.configuration_status() for provider in self._providers.values()]

    async def validate_all(self) -> list[ProviderStatus]:
        """Actively probe all configured providers and return statuses."""
        results: list[ProviderStatus] = []
        for provider in self._providers.values():
            results.append(await provider.validate_connection())
        return results


def get_provider_registry() -> AIProviderRegistry:
    """Create a provider registry bound to current application settings."""
    return AIProviderRegistry()
