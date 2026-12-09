"""Groq Cloud AI provider adapter supporting unary and SSE streaming calls."""

from collections.abc import AsyncIterator
import json
from time import perf_counter
from typing import Any

import httpx

from app.integrations.ai.base import (
    AIProvider,
    AIRequest,
    AIResponse,
    AIStreamEvent,
    ProviderHealthState,
    ProviderModelInfo,
    ProviderStatus,
    TokenUsage,
)
from app.integrations.ai.exceptions import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


class GroqProvider(AIProvider):
    """Adapter for the Groq OpenAI-compatible REST API."""

    slug = "groq"
    name = "Groq"
    BASE_URL = "https://api.groq.com/openai/v1"

    def _status_from_error(self, exc: Exception) -> ProviderStatus:
        health = ProviderHealthState.ERROR
        if isinstance(exc, ProviderAuthenticationError):
            health = ProviderHealthState.AUTH_FAILED
        elif isinstance(exc, ProviderRateLimitError):
            health = ProviderHealthState.RATE_LIMITED
        elif isinstance(exc, ProviderUnavailableError):
            health = ProviderHealthState.UNAVAILABLE
        return ProviderStatus(
            slug=self.slug,
            name=self.name,
            configured=True,
            model_configured=self.has_model,
            active_model=self.default_model or None,
            health=health,
            detail=self._sanitize_text(str(exc)),
        )

    def _build_messages(self, request: AIRequest) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        for msg in request.messages:
            if msg.has_images:
                content_parts: list[dict[str, Any]] = []
                if msg.content:
                    content_parts.append({"type": "text", "text": msg.content})
                for part in msg.parts:
                    if part.type == "text" and part.text:
                        content_parts.append({"type": "text", "text": part.text})
                    elif part.type == "image_base64" and part.data_base64:
                        mime = part.mime_type or "image/png"
                        content_parts.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime};base64,{part.data_base64}"},
                            }
                        )
                    elif part.type == "image_url" and part.url:
                        content_parts.append(
                            {
                                "type": "image_url",
                                "image_url": {"url": part.url},
                            }
                        )
                messages.append({"role": msg.role, "content": content_parts})
            else:
                messages.append({"role": msg.role, "content": msg.content})
        return messages

    @staticmethod
    def _ensure_model_supports_request(model: str, request: AIRequest) -> None:
        if not request.has_images:
            return
        from app.integrations.ai.model_registry import model_capability_registry

        prof = model_capability_registry.infer_fallback_profile("groq", model)
        if not prof.supports_vision:
            raise ProviderConfigurationError(
                f"Groq model '{model}' does not support image/vision inputs.",
                provider="groq",
            )

    async def validate_connection(self) -> ProviderStatus:
        if not self.is_configured:
            return self.configuration_status()

        active_model = self.default_model.strip() if self.default_model else None
        if active_model and active_model.lower() == "groq":
            return ProviderStatus(
                slug=self.slug,
                name=self.name,
                configured=True,
                model_configured=False,
                active_model=active_model,
                health=ProviderHealthState.ERROR,
                detail="Invalid GROQ_MODEL='Groq': configure a valid Groq model ID such as 'qwen/qwen3.8-27b'.",
            )

        try:
            data, latency_ms = await self._request_with_retries(
                "GET",
                f"{self.BASE_URL}/models",
                headers={"Authorization": f"Bearer {self._api_key}"},
            )
            models = data.get("data", [])
            model_ids = {str(m.get("id", "")) for m in models if m.get("active", True) is not False}
            if active_model and model_ids and active_model not in model_ids:
                return ProviderStatus(
                    slug=self.slug,
                    name=self.name,
                    configured=True,
                    model_configured=True,
                    active_model=active_model,
                    health=ProviderHealthState.ERROR,
                    latency_ms=latency_ms,
                    detail=f"Configured Groq model '{active_model}' is not available on Groq API.",
                )
            return ProviderStatus(
                slug=self.slug,
                name=self.name,
                configured=True,
                model_configured=self.has_model,
                active_model=active_model,
                health=ProviderHealthState.CONNECTED,
                latency_ms=latency_ms,
                detail=f"Verified Groq API connection ({len(models)} models listed, {latency_ms}ms).",
            )
        except Exception as exc:
            return self._status_from_error(exc)

    async def list_models(self) -> list[ProviderModelInfo]:
        if not self.is_configured:
            return (
                [
                    ProviderModelInfo(
                        id=self.default_model,
                        display_name=self.default_model,
                        provider=self.slug,
                        source="env_config",
                    )
                ]
                if self.default_model
                else []
            )

        data, _ = await self._request_with_retries(
            "GET",
            f"{self.BASE_URL}/models",
            headers={"Authorization": f"Bearer {self._api_key}"},
        )
        discovered: list[ProviderModelInfo] = []
        for item in data.get("data", []):
            model_id = str(item.get("id", ""))
            if not model_id:
                continue
            if item.get("active") is False:
                continue
            from app.integrations.ai.model_registry import model_capability_registry

            prof = model_capability_registry.infer_fallback_profile(self.slug, model_id)
            info = prof.to_provider_model_info(source="provider_api")
            info.context_window = item.get("context_window") or prof.context_window
            info.max_output_tokens = item.get("max_completion_tokens") or prof.max_output_tokens
            info.metadata = {**info.metadata, "owned_by": item.get("owned_by")}
            discovered.append(info)
        return discovered

    async def generate(self, request: AIRequest) -> AIResponse:
        if not self.is_configured:
            raise ProviderConfigurationError("Groq API key is not configured.", provider=self.slug)

        model = (request.model or self.default_model).strip()
        if not model:
            raise ProviderConfigurationError("No Groq model identifier configured.", provider=self.slug)
        if model.lower() == "groq":
            raise ProviderConfigurationError(
                "Invalid GROQ_MODEL='Groq': configure a valid Groq model ID such as 'qwen/qwen3.8-27b'.",
                provider=self.slug,
            )
        self._ensure_model_supports_request(model, request)

        payload = {
            "model": model,
            "messages": self._build_messages(request),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        data, latency_ms = await self._request_with_retries(
            "POST",
            f"{self.BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json_body=payload,
        )

        choices = data.get("choices", [])
        text = choices[0].get("message", {}).get("content", "") if choices else ""
        if not text or not text.strip():
            raise ProviderUnavailableError(
                "Groq returned an empty response.",
                provider=self.slug,
            )
        usage_meta = data.get("usage", {})
        usage = TokenUsage(
            prompt_tokens=int(usage_meta.get("prompt_tokens", 0)),
            completion_tokens=int(usage_meta.get("completion_tokens", 0)),
            total_tokens=int(usage_meta.get("total_tokens", 0)),
        )
        return AIResponse(
            provider=self.slug,
            model=model,
            content=text,
            usage=usage,
            latency_ms=latency_ms,
            raw_metadata={"id": data.get("id")},
        )

    async def stream(self, request: AIRequest) -> AsyncIterator[AIStreamEvent]:
        if not self.is_configured:
            raise ProviderConfigurationError("Groq API key is not configured.", provider=self.slug)

        model = (request.model or self.default_model).strip()
        if not model:
            raise ProviderConfigurationError("No Groq model identifier configured.", provider=self.slug)
        if model.lower() == "groq":
            raise ProviderConfigurationError(
                "Invalid GROQ_MODEL='Groq': configure a valid Groq model ID such as 'qwen/qwen3.8-27b'.",
                provider=self.slug,
            )
        self._ensure_model_supports_request(model, request)

        payload: dict[str, Any] = {
            "model": model,
            "messages": self._build_messages(request),
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        started = perf_counter()
        accumulated: list[str] = []
        usage = TokenUsage()

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    f"{self.BASE_URL}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                ) as response:
                    if response.status_code >= 400:
                        raise self._classify_http_error(response.status_code, response.headers)

                    async for raw_line in response.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        chunk = json.loads(data_str)

                        choices = chunk.get("choices", [])
                        if choices:
                            delta_text = choices[0].get("delta", {}).get("content") or ""
                            if delta_text:
                                accumulated.append(delta_text)
                                yield AIStreamEvent(
                                    event="delta",
                                    provider=self.slug,
                                    model=model,
                                    delta=delta_text,
                                )

                        usage_meta = chunk.get("usage") or chunk.get("x_groq", {}).get("usage")
                        if usage_meta:
                            usage = TokenUsage(
                                prompt_tokens=int(usage_meta.get("prompt_tokens", 0)),
                                completion_tokens=int(usage_meta.get("completion_tokens", 0)),
                                total_tokens=int(usage_meta.get("total_tokens", 0)),
                            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderUnavailableError(
                self._sanitize_text(f"{self.name} stream failed: {exc}"),
                provider=self.slug,
            ) from exc

        latency_ms = round((perf_counter() - started) * 1000, 2)
        yield AIStreamEvent(
            event="done",
            provider=self.slug,
            model=model,
            content="".join(accumulated),
            usage=usage,
            latency_ms=latency_ms,
        )
