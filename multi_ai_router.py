"""Claude-first AI router with Gemini, OpenRouter and Groq fallbacks."""
import json
import os
from typing import Any

import requests

PROVIDER_ORDER = ("claude", "gemini", "openrouter", "groq")
DEFAULT_MODELS = {
    "claude": "anthropic/claude-sonnet-5.5",
    "gemini": "gemini-3.8-flash",
    "openrouter": "openrouter/free",
    "groq": "openai/gpt-oss-20b",
}
ENV_KEYS = {
    "claude": "CLAUDE_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "groq": "GROQ_API_KEY",
}


def configured_providers() -> list[str]:
    return [p for p in PROVIDER_ORDER if os.getenv(ENV_KEYS[p], "").strip()]


def _extract_json(raw: str) -> dict[str, Any]:
    text = str(raw).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
    if text.endswith("```"):
        text = text[:-3].strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Provider response did not contain a JSON object.")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("Provider response JSON must be an object.")
    return value


def _model(provider: str) -> str:
    configured = os.getenv(f"{provider.upper()}_MODEL", "").strip()
    model = configured or DEFAULT_MODELS[provider]
    if provider == "gemini":
        model = model.removeprefix("models/").strip("/")
        if model in {"gemini-2.5-flash", "gemini-2.5-pro"}:
            model = DEFAULT_MODELS["gemini"]
    return model


def _chat_completion(provider: str, prompt: str, timeout: int) -> dict[str, Any]:
    key = os.getenv(ENV_KEYS[provider], "").strip()
    model = _model(provider)
    system = (
        "You are a professional YouTube content agent. "
        "Return one valid JSON object only. Content must be original, safe, "
        "and factually careful."
    )

    if provider == "claude":
        response = requests.post(
            "https://ai.databyte.co.id/gateway/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4096,
                "system": system + " Do not use Markdown fences.",
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=timeout,
        )
        if not response.ok:
            raise RuntimeError(f"Claude API ({response.status_code}): {response.text[:500]}")
        blocks = response.json().get("content", [])
        return _extract_json("\n".join(
            block.get("text", "") for block in blocks if block.get("type") == "text"
        ))

    if provider == "gemini":
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + model + ":generateContent"
        )
        response = requests.post(
            url,
            params={"key": key},
            json={
                "contents": [{"parts": [{"text": system + "\n\n" + prompt}]}],
                "generationConfig": {
                    "temperature": 0.7,
                    "responseMimeType": "application/json",
                },
            },
            timeout=timeout,
        )
        if not response.ok:
            raise RuntimeError(f"Gemini API ({response.status_code}): {response.text[:500]}")
        parts = response.json()["candidates"][0]["content"]["parts"]
        return _extract_json("".join(part.get("text", "") for part in parts))

    endpoint = (
        "https://openrouter.ai/api/v1/chat/completions"
        if provider == "openrouter"
        else "https://api.groq.com/openai/v1/chat/completions"
    )
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://youtube-autopilot-aiv2.streamlit.app"
        headers["X-Title"] = "YouTube AutoPilot AI V2"

    response = requests.post(
        endpoint,
        headers=headers,
        json={
            "model": model,
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=timeout,
    )
    if not response.ok:
        raise RuntimeError(f"{provider.title()} API ({response.status_code}): {response.text[:500]}")
    return _extract_json(response.json()["choices"][0]["message"]["content"])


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
            "Add CLAUDE_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY."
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
