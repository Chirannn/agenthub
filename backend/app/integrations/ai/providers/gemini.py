"""Google Gemini Cloud AI provider adapter supporting unary and SSE streaming calls."""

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


class GeminiProvider(AIProvider):
    """Adapter for the Google Gemini REST API (v1beta)."""

    slug = "gemini"
    name = "Google Gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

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

    def _build_payload(self, request: AIRequest) -> dict[str, Any]:
        system_parts: list[str] = []
        if request.system_instruction:
            system_parts.append(request.system_instruction)

        contents: list[dict[str, Any]] = []
        for msg in request.messages:
            if msg.role == "system":
                system_parts.append(msg.content)
                continue
            role = "model" if msg.role == "assistant" else "user"
            parts: list[dict[str, Any]] = []
            if msg.content:
                parts.append({"text": msg.content})
            for part in msg.parts:
                if part.type == "text" and part.text:
                    parts.append({"text": part.text})
                elif part.type == "image_base64" and part.data_base64:
                    parts.append(
                        {
                            "inlineData": {
                                "mimeType": part.mime_type or "image/png",
                                "data": part.data_base64,
                            }
                        }
                    )
            if not parts:
                parts.append({"text": ""})
            contents.append({"role": role, "parts": parts})

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_parts)}]
            }
        return payload

    async def validate_connection(self) -> ProviderStatus:
        if not self.is_configured:
            return self.configuration_status()

        try:
            data, latency_ms = await self._request_with_retries(
                "GET",
                f"{self.BASE_URL}/models",
                headers={"x-goog-api-key": self._api_key},
                params={"pageSize": "100"},
            )
            models = data.get("models", [])
            model_ids = {str(m.get("name", "")).removeprefix("models/") for m in models}
            active_model = self.default_model.strip() if self.default_model else None
            if active_model and model_ids and active_model not in model_ids:
                return ProviderStatus(
                    slug=self.slug,
                    name=self.name,
                    configured=True,
                    model_configured=True,
                    active_model=active_model,
                    health=ProviderHealthState.ERROR,
                    latency_ms=latency_ms,
                    detail=f"Configured Gemini model '{active_model}' was not found in available models.",
                )
            return ProviderStatus(
                slug=self.slug,
                name=self.name,
                configured=True,
                model_configured=self.has_model,
                active_model=active_model,
                health=ProviderHealthState.CONNECTED,
                latency_ms=latency_ms,
                detail=f"Verified Gemini API connection ({len(models)} models listed, {latency_ms}ms).",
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
            headers={"x-goog-api-key": self._api_key},
            params={"pageSize": "50"},
        )
        discovered: list[ProviderModelInfo] = []
        for item in data.get("models", []):
            methods = item.get("supportedGenerationMethods", [])
            if methods and "generateContent" not in methods:
                continue
            raw_name = str(item.get("name", ""))
            model_id = raw_name.removeprefix("models/")
            if not model_id:
                continue
            from app.integrations.ai.model_registry import model_capability_registry

            prof = model_capability_registry.infer_fallback_profile(self.slug, model_id)
            info = prof.to_provider_model_info(source="provider_api")
            info.display_name = str(item.get("displayName") or prof.display_name or model_id)
            info.context_window = item.get("inputTokenLimit") or prof.context_window
            info.max_output_tokens = item.get("outputTokenLimit") or prof.max_output_tokens
            discovered.append(info)
        return discovered

    async def generate(self, request: AIRequest) -> AIResponse:
        if not self.is_configured:
            raise ProviderConfigurationError("Gemini API key is not configured.", provider=self.slug)

        model = (request.model or self.default_model).strip()
        if not model:
            raise ProviderConfigurationError("No Gemini model identifier configured.", provider=self.slug)

        payload = self._build_payload(request)
        data, latency_ms = await self._request_with_retries(
            "POST",
            f"{self.BASE_URL}/models/{model}:generateContent",
            headers={
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
            },
            json_body=payload,
        )

        candidates = data.get("candidates", [])
        text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(part.get("text", "") for part in parts)
        if not text or not text.strip():
            raise ProviderUnavailableError(
                "Google Gemini returned an empty response.",
                provider=self.slug,
            )

        usage_meta = data.get("usageMetadata", {})
        usage = TokenUsage(
            prompt_tokens=int(usage_meta.get("promptTokenCount", 0)),
            completion_tokens=int(usage_meta.get("candidatesTokenCount", 0)),
            total_tokens=int(usage_meta.get("totalTokenCount", 0)),
        )
        return AIResponse(
            provider=self.slug,
            model=model,
            content=text,
            usage=usage,
            latency_ms=latency_ms,
            raw_metadata={"finishReason": candidates[0].get("finishReason") if candidates else None},
        )

    async def stream(self, request: AIRequest) -> AsyncIterator[AIStreamEvent]:
        if not self.is_configured:
            raise ProviderConfigurationError("Gemini API key is not configured.", provider=self.slug)

        model = (request.model or self.default_model).strip()
        if not model:
            raise ProviderConfigurationError("No Gemini model identifier configured.", provider=self.slug)

        payload = self._build_payload(request)
        started = perf_counter()
        accumulated: list[str] = []
        usage = TokenUsage()

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                async with client.stream(
                    "POST",
                    f"{self.BASE_URL}/models/{model}:streamGenerateContent",
                    params={"alt": "sse"},
                    headers={
                        "x-goog-api-key": self._api_key,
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

                        candidates = chunk.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            delta_text = "".join(part.get("text", "") for part in parts)
                            if delta_text:
                                accumulated.append(delta_text)
                                yield AIStreamEvent(
                                    event="delta",
                                    provider=self.slug,
                                    model=model,
                                    delta=delta_text,
                                )

                        usage_meta = chunk.get("usageMetadata")
                        if usage_meta:
                            usage = TokenUsage(
                                prompt_tokens=int(usage_meta.get("promptTokenCount", 0)),
                                completion_tokens=int(usage_meta.get("candidatesTokenCount", 0)),
                                total_tokens=int(usage_meta.get("totalTokenCount", 0)),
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
