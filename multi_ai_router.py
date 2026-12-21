"""Smart multi-provider JSON router for YouTube AutoPilot AI V2.

OpenAI and Gemini are preferred. Claude, DeepSeek, Groq and OpenRouter
are optional fallbacks; providers without keys are skipped automatically.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import requests


PROVIDER_ORDER = ("openai", "gemini", "claude", "deepseek", "groq", "openrouter")
DEFAULT_MODELS = {
    "openai": "gpt-4.1-mini",
    "gemini": "gemini-2.5-flash",
    "claude": "claude-3-5-haiku-latest",
    "deepseek": "deepseek-chat",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "openai/gpt-4.1-mini",
}
ENV_KEYS = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "claude": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def configured_providers() -> list[str]:
    """Return configured providers in preferred order; blank keys are ignored."""
    return [name for name in PROVIDER_ORDER if os.getenv(ENV_KEYS[name], "").strip()]


def _extract_json(raw: str) -> dict[str, Any]:
    text = str(raw).strip()
    text = re.sub(r"^\s*```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```\s*$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Provider response did not contain a JSON object.")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("Provider response JSON must be an object.")
    return value


def _model(provider: str) -> str:
    env_name = f"{provider.upper()}_MODEL"
    return os.getenv(env_name, "").strip() or DEFAULT_MODELS[provider]


def _chat_completion(provider: str, prompt: str, timeout: int) -> dict[str, Any]:
    key = os.getenv(ENV_KEYS[provider], "").strip()
    model = _model(provider)
    system = (
        "You are a professional YouTube children's educational content agent. "
        "Return one valid JSON object only. Content must be original, safe, "
        "age-appropriate and factually careful."
    )

    if provider == "gemini":
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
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

    if provider == "claude":
        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 4096,
                "temperature": 0.7,
                "system": system,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=timeout,
        )
        if not response.ok:
            raise RuntimeError(f"Claude API ({response.status_code}): {response.text[:500]}")
        blocks = response.json().get("content", [])
        return _extract_json("".join(block.get("text", "") for block in blocks if block.get("type") == "text"))

    endpoints = {
        "openai": "https://api.openai.com/v1/chat/completions",
        "deepseek": "https://api.deepseek.com/chat/completions",
        "groq": "https://api.groq.com/openai/v1/chat/completions",
        "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://youtube-autopilot-aiv2.streamlit.app"
        headers["X-Title"] = "YouTube AutoPilot AI V2"
    response = requests.post(
        endpoints[provider],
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


TASK_ORDER = {
    "creative": ("gemini", "openai", "claude", "deepseek", "groq", "openrouter"),
    "analysis": ("openai", "claude", "deepseek", "gemini", "groq", "openrouter"),
    "seo": ("openai", "gemini", "groq", "deepseek", "claude", "openrouter"),
    "general": PROVIDER_ORDER,
}


def generate_json(
    prompt: str,
    *,
    task: str = "general",
    preferred: tuple[str, ...] | None = None,
    required_keys: tuple[str, ...] = (),
    timeout: int = 120,
) -> tuple[dict[str, Any], str, list[str]]:
    """Route by task, validate required fields, and fall back on provider errors."""
    available = configured_providers()
    selected_order = preferred or TASK_ORDER.get(task, TASK_ORDER["general"])
    order = [name for name in selected_order if name in available]
    order.extend(name for name in available if name not in order)
    if not order:
        raise RuntimeError(
            "No AI provider API key is configured. Add OPENAI_API_KEY or "
            "GEMINI_API_KEY; optional fallbacks are ANTHROPIC_API_KEY, "
            "DEEPSEEK_API_KEY, GROQ_API_KEY and OPENROUTER_API_KEY."
        )

    errors: list[str] = []
    for provider in order:
        try:
            result = _chat_completion(provider, prompt, timeout)
            missing = [field for field in required_keys if field not in result or result[field] in (None, "", [])]
            if missing:
                raise ValueError("JSON response missing required fields: " + ", ".join(missing))
            print(f"AI router selected provider: {provider} for task={task} ({_model(provider)})")
            return result, provider, errors
        except Exception as exc:
            message = f"{provider}: {type(exc).__name__}: {str(exc)[:350]}"
            errors.append(message)
            print(f"AI provider failed; trying fallback. {message}")

    raise RuntimeError("All configured AI providers failed. " + " | ".join(errors))
