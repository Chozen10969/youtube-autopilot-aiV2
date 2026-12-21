"""Process one due AutoPilot V2 queue item using the Smart Multi-AI Router.

OpenAI and Gemini are preferred. Optional providers are used automatically
when configured and when earlier providers fail. This worker generates content
for review; it does not render or publish videos.
"""
import json
from datetime import datetime, timezone

from supabase import create_client

from multi_ai_router import generate_json


def required_env(name: str) -> str:
    import os
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required GitHub Actions secret: {name}")
    return value


def main() -> None:
    import os

    supabase = create_client(
        required_env("SUPABASE_URL"),
        required_env("SUPABASE_SERVICE_ROLE_KEY"),
    )

    configured = [
        name for name, env in (
            ("OpenAI", "OPENAI_API_KEY"),
            ("Gemini", "GEMINI_API_KEY"),
            ("Claude", "ANTHROPIC_API_KEY"),
            ("DeepSeek", "DEEPSEEK_API_KEY"),
            ("Groq", "GROQ_API_KEY"),
            ("OpenRouter", "OPENROUTER_API_KEY"),
        )
        if os.environ.get(env, "").strip()
    ]
    if not configured:
        raise SystemExit("Configure at least one AI provider API key in GitHub Actions secrets.")
    print("Configured AI providers: " + ", ".join(configured))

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
        final_content, provider, fallback_errors = generate_json(
            prompt,
            task="creative",
            required_keys=("title", "script", "storyboard"),
        )

        title = str(final_content.get("title") or "").strip()
        script = str(final_content.get("script") or "").strip()
        storyboard = final_content.get("storyboard")
        if not title or not script or not isinstance(storyboard, list):
            raise ValueError("AI output missing title, script, or storyboard.")
        final_content["title"] = title[:100]
        final_content["script"] = script
        final_content["storyboard"] = storyboard[:12]
        final_content["ai_provider"] = provider
        final_content["ai_agents"] = [provider]
        final_content["ai_fallback_errors"] = fallback_errors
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
        print(f"AI provider used: {provider}")
        if fallback_errors:
            print("Fallback history: " + " | ".join(fallback_errors))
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
