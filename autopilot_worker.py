"""Generate original Jurnal Serem horror scripts for one due queue item."""
import os
from datetime import datetime, timezone

from supabase import create_client
from multi_ai_router import generate_json


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required GitHub Actions secret: {name}")
    return value


def main() -> None:
    supabase = create_client(
        required_env("SUPABASE_URL"),
        required_env("SUPABASE_SERVICE_ROLE_KEY"),
    )
    providers = [
        (label, env)
        for label, env in (
            ("Claude (DataByte)", "CLAUDE_API_KEY"),
            ("Gemini", "GEMINI_API_KEY"),
            ("OpenRouter", "OPENROUTER_API_KEY"),
        )
        if os.environ.get(env, "").strip()
    ]
    if not providers:
        raise SystemExit(
            "Configure CLAUDE_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY."
        )
    print("Configured AI providers: " + ", ".join(label for label, _ in providers))

    now = datetime.now(timezone.utc).isoformat()
    result = (
        supabase.table("autopilot_jobs").select("*")
        .eq("status", "queued").lte("scheduled_for", now)
        .order("scheduled_for").limit(1).execute()
    )
    jobs = result.data or []
    if not jobs:
        print("No due Jurnal Serem jobs. Nothing to process.")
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
        .eq("id", job_id).eq("status", "queued").select("id").execute()
    )
    if not claimed.data:
        print(f"Job {job_id} was claimed by another worker; skipping.")
        return

    payload = job.get("payload") or {}
    topic = str(payload.get("topic") or "Misteri rumah tua di desa")
    channel = str(payload.get("channel") or "Jurnal Serem")
    duration = int(payload.get("duration") or 90)
    age = str(payload.get("age") or "Remaja dan dewasa (13+)")
    style = str(payload.get("style") or "Ilustrasi horor 2D sinematik")
    video_format = str(payload.get("format") or ("long" if duration >= 300 else "short"))
    series = str(payload.get("series") or "Arsip Malam Nusantara")
    episode = str(payload.get("episode") or "")

    if video_format == "long":
        format_instructions = (
            "Buat video cerita panjang 8–15 menit, 8–12 adegan, naskah narasi "
            "sekitar 1.000–1.700 kata sesuai durasi. Bangun atmosfer perlahan, "
            "konflik yang berkembang, petunjuk, minimal dua kejutan yang masuk akal, "
            "klimaks, dan resolusi yang memuaskan. Jangan mengulang kalimat untuk "
            "mengejar durasi."
        )
    else:
        format_instructions = (
            "Buat YouTube Shorts 60–120 detik, 3–8 adegan, dengan hook kuat pada "
            "5 detik pertama, konflik cepat, dan akhir cliffhanger bila menjadi "
            "bagian serial."
        )

    prompt = f"""
Buat paket produksi untuk channel YouTube faceless Jurnal Serem.
Channel: {channel}
Serial/semesta cerita: {series}
Episode/bagian: {episode or "Buat nomor bagian yang sesuai"}
Topik: {topic}
Format: {"video panjang" if video_format == "long" else "YouTube Shorts"}
Durasi target: {duration} detik
Target penonton: {age}
Gaya visual: {style}

IDENTITAS CHANNEL:
Cerita horor, mistis, legenda urban, dan misteri Indonesia. Gunakan latar yang
terasa lokal seperti kampung, rumah kontrakan, kos-kosan, jembatan, hutan,
terminal, kendaraan malam, atau tempat terpencil. Cerita harus orisinal dan
jelas merupakan fiksi/rekonstruksi kreatif; jangan mengaku sebagai kejadian
nyata tanpa sumber. Hindari gore ekstrem, eksploitasi, dan peniruan karya
berhak cipta.

ARAH CERITA:
{format_instructions}
Buat karakter dan lokasi yang konsisten jika cerita merupakan serial.
Setiap adegan harus punya deskripsi visual 2D horor sinematik yang spesifik:
subjek, ekspresi/siluet, latar Indonesia, cuaca, pencahayaan, komposisi,
dan gerakan kamera. Bukan kartun anak, bukan warna ceria.
Narasi tiap adegan harus berisi bagian naskah yang benar-benar akan dibacakan,
bukan satu kalimat ringkasan. Total durasi suara harus mendekati target.

Kembalikan satu objek JSON saja dengan kunci:
title, description, tags, script, storyboard.
storyboard adalah array objek dengan kunci visual, narasi, durasi_detik.
Gunakan tagar #JurnalSerem #CeritaHoror #CeritaMistis #HororIndonesia #Misteri.
Jangan sertakan Markdown atau teks di luar JSON.
"""
    try:
        content, provider, fallback_errors = generate_json(
            prompt,
            task="creative",
            required_keys=("title", "script", "storyboard"),
            timeout=150 if video_format == "long" else 90,
        )
        title = str(content.get("title") or "").strip()
        script = str(content.get("script") or "").strip()
        storyboard = content.get("storyboard")
        if not title or not script or not isinstance(storyboard, list):
            raise ValueError("AI output missing title, script, or storyboard.")
        storyboard = [
            scene for scene in storyboard[:12]
            if isinstance(scene, dict) and str(scene.get("narasi") or "").strip()
        ]
        if not storyboard:
            raise ValueError("AI returned no usable narrated storyboard scenes.")

        content.update({
            "title": title[:100],
            "description": str(content.get("description") or title),
            "tags": str(
                content.get("tags")
                or "#JurnalSerem #CeritaHoror #CeritaMistis #HororIndonesia #Misteri"
            ),
            "script": script,
            "storyboard": storyboard,
            "format": video_format,
            "channel": channel,
            "topic": topic,
            "duration": duration,
            "series": series,
            "episode": episode,
            "ai_provider": provider,
            "ai_agents": [provider],
            "ai_fallback_errors": fallback_errors,
            "approved": True,
            "created_at": now,
        })
        updated_payload = {**payload, "content": content}
        (
            supabase.table("autopilot_jobs")
            .update({
                "status": "generated",
                "payload": updated_payload,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "last_error": None,
            })
            .eq("id", job_id).execute()
        )
        print(f"Generated Jurnal Serem content for job {job_id}: {title}")
        print(f"Format: {video_format}; AI provider: {provider}")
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
            .eq("id", job_id).execute()
        )
        raise


if __name__ == "__main__":
    main()
