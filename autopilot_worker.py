"""Process one due AutoPilot V2 queue item with OpenAI and Gemini.

This first worker stage generates and stores a reviewed-ready content package.
It deliberately does not render or publish videos.
"""
import json
import os
from datetime import datetime, timezone

import requests
from supabase import create_client


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required GitHub Actions secret: {name}")
    return value


def ask_openai(api_key: str, model: str, prompt: str) -> dict:
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": (
                    "Buat konten edukasi anak berbahasa Indonesia yang orisinal, "
                    "aman, sesuai usia, dan faktual. Kembalikan JSON valid."
                )},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=120,
    )
    if not response.ok:
        detail = response.text[:500]
        if response.status_code == 401:
            raise RuntimeError(
                "OpenAI returned 401 Unauthorized. Check that GitHub Actions "
                "secret OPENAI_API_KEY contains a valid, active OpenAI API key. "
                "Create a fresh key if needed and replace the secret. "
                "Provider detail: " + detail
            )
        raise RuntimeError(
            f"OpenAI API ({response.status_code}): " + detail
        )
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def ask_gemini(api_key: str, model: str, prompt: str) -> dict:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    response = requests.post(
        url,
        params={"key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json",
            },
        },
        timeout=120,
    )
    response.raise_for_status()
    text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def main() -> None:
    supabase = create_client(
        required_env("SUPABASE_URL"),
        required_env("SUPABASE_SERVICE_ROLE_KEY"),
    )
    openai_key = required_env("OPENAI_API_KEY")
    gemini_key = required_env("GEMINI_API_KEY")
    # GitHub Actions may define these variables as empty strings; treat blank as unset.
    openai_model = (os.environ.get("OPENAI_MODEL") or "").strip() or "gpt-4.1-mini"
    gemini_model = (os.environ.get("GEMINI_MODEL") or "").strip() or "gemini-2.5-flash"
    print(f"Using OpenAI model: {openai_model}")
    print(f"Using Gemini model: {gemini_model}")

    now = datetime.now(timezone.utc).isoformat()
    result = (
        supabase.table("autopilot_jobs")
        .select("*")
        .eq("status", "queued")
        .lte("scheduled_for", now)
        .order("scheduled_for")
        .limit(1)
        .execute()
    )
    jobs = result.data or []
    if not jobs:
        print("No due AutoPilot jobs. Nothing to process.")
        return

    job = jobs[0]
    job_id = job["id"]
    claimed = (
        supabase.table("autopilot_jobs")
        .update({
            "status": "processing",
            "attempts": int(job.get("attempts") or 0) + 1,
            "updated_at": now,
            "last_error": None,
        })
        .eq("id", job_id)
        .eq("status", "queued")
        .select("id")
        .execute()
    )
    if not claimed.data:
        print(f"Job {job_id} was claimed by another worker; skipping.")
        return

    payload = job.get("payload") or {}
    topic = str(payload.get("topic") or "Edukasi anak")
    channel = str(payload.get("channel") or "Dunia Ceria Anak")
    duration = int(payload.get("duration") or 60)
    age = str(payload.get("age") or "4–6 tahun")
    style = str(payload.get("style") or "Kartun warna-warni")

    prompt = f"""
Buat paket produksi YouTube Shorts edukasi anak dalam bahasa Indonesia.
Channel: {channel}
Topik: {topic}
Durasi target: {duration} detik
Usia: {age}
Gaya visual: {style}

Konten harus orisinal, ramah anak, akurat untuk materi sederhana, dan
tidak meniru karakter, lagu, merek, atau karya terkenal. Buat 3-8 adegan.
Balas hanya satu objek JSON dengan kunci:
"title", "description", "tags", "script", "storyboard".
storyboard berupa array objek dengan kunci "visual", "narasi",
"durasi_detik". Jangan mengarang fakta. Hindari ajakan membeli,
pengumpulan data anak, atau tautan eksternal.
"""
    try:
        openai_result = ask_openai(openai_key, openai_model, prompt)
        gemini_result = ask_gemini(gemini_key, gemini_model, prompt)

        synthesis_prompt = (
            "Gabungkan dua draf berikut menjadi satu paket konten terbaik. "
            "Utamakan fakta yang aman dan sesuai usia. Kembalikan hanya JSON "
            "dengan title, description, tags, script, storyboard. "
            "Storyboard harus berupa array berisi visual, narasi, durasi_detik.\n"
            + json.dumps(
                {"openai": openai_result, "gemini": gemini_result},
                ensure_ascii=False,
            )
        )
        try:
            final_content = ask_openai(
                openai_key, openai_model, synthesis_prompt
            )
        except Exception:
            # The OpenAI draft remains usable if only synthesis fails.
            final_content = openai_result

        title = str(final_content.get("title") or "").strip()
        script = str(final_content.get("script") or "").strip()
        storyboard = final_content.get("storyboard")
        if not title or not script or not isinstance(storyboard, list):
            raise ValueError("AI output missing title, script, or storyboard.")
        final_content["title"] = title[:100]
        final_content["script"] = script
        final_content["storyboard"] = storyboard[:12]
        final_content["ai_agents"] = ["OpenAI", "Google Gemini"]
        final_content["approved"] = False
        final_content["created_at"] = now

        updated_payload = {**payload, "content": final_content}
        (
            supabase.table("autopilot_jobs")
            .update({
                "status": "generated",
                "payload": updated_payload,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "last_error": None,
            })
            .eq("id", job_id)
            .execute()
        )
        print(f"Generated content saved for job {job_id}: {title}")
    except Exception as exc:
        message = f"{type(exc).__name__}: {str(exc)}"[:1500]
        (
            supabase.table("autopilot_jobs")
            .update({
                "status": "failed",
                "last_error": message,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            .eq("id", job_id)
            .execute()
        )
        raise


if __name__ == "__main__":
    main()
