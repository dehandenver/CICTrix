"""
Gemini via the REST API (httpx) instead of the google-generativeai SDK.

The SDK pulls in grpcio + protobuf + google-api-core + google-auth. Swapping
anthropic for it pushed the Vercel Python serverless function past its 250 MB
size limit, so the deploy that added `google-generativeai` failed to build
(1f3802a deployed fine on anthropic; 317ddc2 broke on the swap). httpx is
already a dependency and calls the same Generative Language endpoint with none
of that weight.

Returns an object exposing `.text`, so callers' existing
`json.loads(response.text)` extraction keeps working unchanged.
"""

from __future__ import annotations

from typing import Optional
import uuid

import httpx

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiAPIError(RuntimeError):
    """Sanitized upstream Gemini error carrying only status code and correlation ID."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        correlation_id: Optional[str] = None,
    ):
        self.status_code = status_code
        self.correlation_id = correlation_id or uuid.uuid4().hex[:12]
        status_part = f"status={self.status_code}, " if self.status_code is not None else ""
        super().__init__(f"{message} ({status_part}ref={self.correlation_id})")


class GeminiResponse:
    """Minimal stand-in for the SDK response — just the `.text` callers read."""

    def __init__(self, text: str):
        self.text = text


def generate_content(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    user_message: str,
    response_schema: Optional[dict] = None,
    temperature: float = 0.2,
    timeout: float = 60.0,
) -> GeminiResponse:
    """Call Gemini generateContent and return the model's text.

    Mirrors the previous SDK usage: a system instruction, one user message, and
    JSON output constrained by `response_schema` when supplied. Passes the API
    key via `x-goog-api-key` header (never URL query params) and raises a
    sanitized `GeminiAPIError` so secrets or upstream URLs never leak.
    """
    generation_config: dict = {
        "responseMimeType": "application/json",
        "temperature": temperature,
    }
    if response_schema is not None:
        generation_config["responseSchema"] = response_schema

    body = {
        "systemInstruction": {"parts": [{"text": system_instruction}]},
        "contents": [{"role": "user", "parts": [{"text": user_message}]}],
        "generationConfig": generation_config,
    }

    url = _ENDPOINT.format(model=model)
    try:
        response = httpx.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=body,
            timeout=timeout,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise GeminiAPIError(
            "Gemini upstream request failed",
            status_code=exc.response.status_code if exc.response is not None else None,
        ) from None
    except httpx.RequestError:
        raise GeminiAPIError("Gemini upstream network error") from None

    try:
        data = response.json()
    except ValueError:
        raise GeminiAPIError(
            "Gemini returned invalid JSON",
            status_code=response.status_code,
        ) from None

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        raise GeminiAPIError(
            "Gemini returned no text content",
            status_code=response.status_code,
        ) from None

    return GeminiResponse(text)
