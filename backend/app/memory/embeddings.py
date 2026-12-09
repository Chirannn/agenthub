"""Embedding provider abstraction, Gemini adapter, and SHA-256 vector cache."""

from abc import ABC, abstractmethod
import hashlib
import math

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.memory.exceptions import EmbeddingUnavailableError

logger = get_logger("agenthub.memory.embeddings")

TARGET_VECTOR_DIM = 1536


class EmbeddingProvider(ABC):
    """Abstract embedding generator returning fixed-dimension float vectors."""

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """True if API credentials are available."""

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """Generate a normalized embedding vector for the input text."""


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Google Gemini embedContent REST adapter (outputDimensionality=1536)."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, *, api_key: str, model: str = "gemini-embedding-001", timeout: float = 15.0) -> None:
        self._api_key = api_key.strip()
        self.model = model.strip() or "gemini-embedding-001"
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def embed(self, text: str) -> list[float]:
        if not self.is_configured:
            raise EmbeddingUnavailableError("GEMINI_API_KEY is not configured for embeddings.")

        payload = {
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": text[:8000]}]},
            "outputDimensionality": TARGET_VECTOR_DIM,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{self.BASE_URL}/models/{self.model}:embedContent",
                    headers={
                        "x-goog-api-key": self._api_key,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
            if resp.status_code >= 400:
                raise EmbeddingUnavailableError(f"Gemini embedding API returned HTTP {resp.status_code}.")
            data = resp.json()
            values = data.get("embedding", {}).get("values")
            if not isinstance(values, list) or not values:
                raise EmbeddingUnavailableError("Gemini embedding response missing vector values.")
            return [float(v) for v in values]
        except EmbeddingUnavailableError:
            raise
        except Exception as exc:
            raise EmbeddingUnavailableError(f"Embedding generation failed: {exc}") from exc


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


class EmbeddingService:
    """Caches and generates embeddings with safe degradation when providers are offline."""

    def __init__(self, provider: EmbeddingProvider | None = None, max_cache: int = 512) -> None:
        self._override_provider = provider
        self._cache: dict[str, list[float]] = {}
        self._max_cache = max_cache

    def _get_provider(self) -> EmbeddingProvider:
        if self._override_provider is not None:
            return self._override_provider
        settings = get_settings()
        return GeminiEmbeddingProvider(
            api_key=settings.GEMINI_API_KEY,
            model=settings.GEMINI_EMBEDDING_MODEL,
        )

    @property
    def is_configured(self) -> bool:
        return self._get_provider().is_configured

    def clear_cache(self) -> None:
        self._cache.clear()

    async def generate_embedding(self, text: str) -> list[float] | None:
        """Return cached or freshly generated embedding, or None if unavailable."""
        normalized = " ".join(text.strip().split())
        if not normalized:
            return None
        key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        if key in self._cache:
            return self._cache[key]

        provider = self._get_provider()
        if not provider.is_configured:
            return None

        try:
            vec = await provider.embed(normalized)
            if len(self._cache) >= self._max_cache:
                oldest = next(iter(self._cache))
                del self._cache[oldest]
            self._cache[key] = vec
            return vec
        except EmbeddingUnavailableError as exc:
            logger.debug("Embedding fallback triggered: %s", exc)
            return None


embedding_service = EmbeddingService()
