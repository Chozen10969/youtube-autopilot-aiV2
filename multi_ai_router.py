"""Claude-first AI router with resilient JSON parsing and provider fallbacks."""
import json
import os
import re
import time
from typing import Any

import requests

PROVIDER_ORDER = ("freellmapi", "claude", "gemini", "openrouter")
DEFAULT_MODELS = {
    "freellmapi": "auto",
    "claude": "anthropic/claude-sonnet-5.5",
    "gemini": "gemini-3.8-flash",
    "openrouter": "openrouter/free",
}
ENV_KEYS = {
    "freellmapi": "FREELLMAPI_API_KEY",
    "claude": "CLAUDE_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


def configured_providers() -> list[str]:
    return [p for p in PROVIDER_ORDER if os.getenv(ENV_KEYS[p], "").strip()]


def _extract_json(raw: str) -> dict[str, Any]:
    """Extract a JSON object, tolerating fences, surrounding prose and trailing commas."""
    text = str(raw or "").strip().lstrip("\ufeff")
    text = re.sub(r"^\s*```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)

    decoder = json.JSONDecoder()
    # Try each opening brace; this avoids being confused by braces in leading prose.
    for start, char in enumerate(text):
        if char != "{":
            continue
        candidate = text[start:].strip()
        try:
            value, _ = decoder.raw_decode(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass

        # Common model formatting error: comma immediately before } or ].
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            value, _ = decoder.raw_decode(repaired)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass

    raise ValueError(
        "Provider response was not a complete valid JSON object. "
        "The model may have returned truncated or malformed JSON."
    )


def _model(provider: str) -> str:
    configured = os.getenv(f"{provider.upper()}_MODEL", "").strip()
    model = configured or DEFAULT_MODELS[provider]
    if provider == "gemini":
        model = model.removeprefix("models/").strip("/")
    return model


def _post_with_retry(url: str, *, provider: str, timeout: int, **kwargs):
    last_error = None
    attempts = 3 if provider == "gemini" else 2
    for attempt in range(attempts):
        try:
            response = requests.post(url, timeout=timeout, **kwargs)
            if response.status_code not in RETRYABLE_STATUS:
                if not response.ok:
                    raise RuntimeError(
                        f"{provider.title()} API ({response.status_code}): "
                        f"{response.text[:500]}"
                    )
                return response

            last_error = RuntimeError(
                f"{provider.title()} API sementara gagal "
                f"(HTTP {response.status_code}): {response.text[:350]}"
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc

        if attempt < attempts - 1:
            retry_after = 0
            try:
                retry_after = float(response.headers.get("Retry-After", 0))
            except (NameError, ValueError, TypeError):
                pass
            time.sleep(min(max(retry_after, 2 ** attempt), 12))

    raise last_error or RuntimeError(f"{provider.title()} request failed")


def _chat_completion(provider: str, prompt: str, timeout: int) -> dict[str, Any]:
    key = os.getenv(ENV_KEYS[provider], "").strip()
    model = _model(provider)
    system = (
        "You are a professional YouTube content agent. "
        "Return exactly one complete, syntactically valid JSON object. "
        "Do not include Markdown fences, comments, or text outside the JSON. "
        "Use double quotes for every JSON key and string. "
        "Do not leave trailing commas. Content must be original and safe."
    )

    if provider == "freellmapi":
        base_url = os.getenv("FREELLMAPI_BASE_URL", "").strip().rstrip("/")
        if not base_url:
            raise RuntimeError(
                "FREELLMAPI_API_KEY is set but FREELLMAPI_BASE_URL is missing. "
                "Set it to the reachable server URL ending in /v1."
            )
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        response = _post_with_retry(
            base_url + "/chat/completions",
            provider=provider,
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "temperature": 0.5,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        payload = response.json()
        choices = payload.get("choices") or []
        if not choices:
            raise ValueError("FreeLLMAPI response did not contain choices.")
        message = choices[0].get("message") or {}
        raw = message.get("content")
        if isinstance(raw, list):
            raw = "".join(
                item.get("text", "") for item in raw if isinstance(item, dict)
            )
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("FreeLLMAPI response did not contain JSON text.")
        return _extract_json(raw)

    if provider == "claude":
        response = _post_with_retry(
            "https://ai.databyte.co.id/gateway/v1/messages",
            provider=provider,
            timeout=timeout,
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 8192,
                "system": system,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        payload = response.json()
        blocks = payload.get("content", [])
        raw = "\n".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not raw:
            raise ValueError("Claude response did not contain text content.")
        return _extract_json(raw)

    if provider == "gemini":
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + model + ":generateContent"
        )
        response = _post_with_retry(
            url,
            provider=provider,
            timeout=timeout,
            params={"key": key},
            json={
                "contents": [{"parts": [{"text": system + "\n\n" + prompt}]}],
                "generationConfig": {
                    "temperature": 0.5,
                    "responseMimeType": "application/json",
                    "maxOutputTokens": 8192,
                },
            },
        )
        payload = response.json()
        candidates = payload.get("candidates") or []
        if not candidates:
            raise ValueError("Gemini response did not contain a candidate.")
        parts = candidates[0].get("content", {}).get("parts", [])
        raw = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
        if not raw:
            finish = candidates[0].get("finishReason", "unknown")
            raise ValueError(f"Gemini returned empty content (finishReason={finish}).")
        return _extract_json(raw)

    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://youtube-autopilot-aiv2.streamlit.app",
        "X-Title": "YouTube AutoPilot AI V2",
    }
    response = _post_with_retry(
        "https://openrouter.ai/api/v1/chat/completions",
        provider=provider,
        timeout=timeout,
        headers=headers,
        json={
            "model": model,
            "temperature": 0.5,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        },
    )
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("OpenRouter response did not contain choices.")
    message = choices[0].get("message") or {}
    raw = message.get("content")
    if isinstance(raw, list):
        raw = "".join(
            item.get("text", "") for item in raw if isinstance(item, dict)
        )
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("OpenRouter response did not contain JSON text.")
    return _extract_json(raw)


def generate_json(
    prompt: str,
    *,
    task: str = "general",
    preferred: tuple[str, ...] | None = None,
    required_keys: tuple[str, ...] = (),
    timeout: int = 120,
) -> tuple[dict[str, Any], str, list[str]]:
    available = configured_providers()
    order = [p for p in (preferred or PROVIDER_ORDER) if p in available]
    order.extend(p for p in available if p not in order)
    if not order:
        raise RuntimeError(
            "Add FREELLMAPI_API_KEY with FREELLMAPI_BASE_URL, CLAUDE_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY."
        )

    errors = []
    for provider in order:
        try:
            result = _chat_completion(provider, prompt, timeout)
            missing = [
                key for key in required_keys
                if key not in result or result[key] in (None, "", [])
            ]
            if missing:
                raise ValueError(
                    "JSON response missing required fields: " + ", ".join(missing)
                )
            print(f"AI router selected provider: {provider} ({_model(provider)})")
            return result, provider, errors
        except Exception as exc:
            message = f"{provider}: {type(exc).__name__}: {str(exc)[:350]}"
            errors.append(message)
            print("AI provider failed; trying fallback. " + message)

    raise RuntimeError("All configured AI providers failed. " + " | ".join(errors))
