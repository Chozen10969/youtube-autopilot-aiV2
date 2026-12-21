"""Daily queue seeder for YouTube AutoPilot AI V2.

This script only creates durable scheduled jobs. It does not generate,
render, or upload videos yet. Those workers are added in later stages.
"""
import os
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from supabase import create_client

JAKARTA = ZoneInfo("Asia/Jakarta")
PUBLISH_SLOTS = (
    time(8, 0),
    time(11, 0),
    time(14, 0),
    time(17, 0),
    time(20, 0),
)
DEFAULT_TOPICS = (
    "Berhitung 1–10",
    "Warna",
    "Hewan",
    "Bentuk",
    "Alfabet",
    "Kebiasaan baik",
    "Kebersihan",
)


def main() -> None:
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not supabase_url or not service_key:
        raise SystemExit(
            "Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY. "
            "Add them as GitHub Actions repository secrets."
        )

    now_local = datetime.now(JAKARTA)
    day = now_local.date()
    channel = os.environ.get("AUTOPILOT_CHANNEL", "Dunia Ceria Anak").strip()
    duration = int(os.environ.get("AUTOPILOT_DURATION_SECONDS") or "60")
    age = os.environ.get("AUTOPILOT_TARGET_AGE", "4–6 tahun").strip()
    style = os.environ.get("AUTOPILOT_VISUAL_STYLE", "Kartun warna-warni").strip()

    client = create_client(supabase_url, service_key)
    rows = []
    for index, slot in enumerate(PUBLISH_SLOTS):
        scheduled_local = datetime.combine(day, slot, tzinfo=JAKARTA)
        scheduled_utc = scheduled_local.astimezone(timezone.utc)
        topic = DEFAULT_TOPICS[(day.toordinal() * len(PUBLISH_SLOTS) + index) % len(DEFAULT_TOPICS)]
        job_key = f"{day.isoformat()}-{slot.strftime('%H%M')}"
        rows.append({
            "job_key": job_key,
            "scheduled_for": scheduled_utc.isoformat(),
            "local_date": day.isoformat(),
            "slot_wib": slot.strftime("%H:%M"),
            "status": "queued",
            "payload": {
                "channel": channel,
                "topic": topic,
                "duration": duration,
                "age": age,
                "style": style,
                "timezone": "Asia/Jakarta",
            },
        })

    result = (
        client.table("autopilot_jobs")
        .upsert(rows, on_conflict="job_key", ignore_duplicates=True)
        .execute()
    )
    print(
        f"Queue seeding completed for {day.isoformat()} WIB; "
        f"{len(rows)} scheduled slots checked."
    )
    if getattr(result, "data", None):
        print(f"New queue rows: {len(result.data)}")
    else:
        print("No duplicate jobs were created.")


if __name__ == "__main__":
    main()
