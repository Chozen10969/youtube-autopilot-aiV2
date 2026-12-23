"""Seed the weekly Jurnal Serem publishing plan into Supabase."""
import os
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from supabase import create_client

JAKARTA = ZoneInfo("Asia/Jakarta")
PUBLISH_TIME = time(19, 0)

# Four Shorts and one long-form episode per week.
# Python weekday: Monday=0 ... Sunday=6.
WEEKLY_PLAN = {
    0: {
        "format": "short",
        "duration": 90,
        "topic": "Penunggu Jembatan Tua",
        "series": "Arsip Malam Nusantara",
        "episode": "Bagian 1",
    },
    2: {
        "format": "short",
        "duration": 90,
        "topic": "Rumah Kontrakan Nomor 13",
        "series": "Arsip Malam Nusantara",
        "episode": "Bagian 2",
    },
    4: {
        "format": "short",
        "duration": 90,
        "topic": "Penumpang Terakhir Bus Malam",
        "series": "Arsip Malam Nusantara",
        "episode": "Bagian 3",
    },
    5: {
        "format": "short",
        "duration": 90,
        "topic": "Suara dari Sumur Tua",
        "series": "Arsip Malam Nusantara",
        "episode": "Bagian 4",
    },
    6: {
        "format": "long",
        "duration": 600,
        "topic": "Desa yang Hilang dari Peta",
        "series": "Jurnal Serem: Kisah Utama",
        "episode": "Episode Mingguan",
    },
}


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
    plan = WEEKLY_PLAN.get(day.weekday())
    if not plan:
        print(f"No Jurnal Serem post scheduled for {day.isoformat()} WIB.")
        return

    channel = os.environ.get("AUTOPILOT_CHANNEL", "Jurnal Serem").strip()
    age = os.environ.get(
        "AUTOPILOT_TARGET_AGE", "Remaja dan dewasa (13+)"
    ).strip()
    style = os.environ.get(
        "AUTOPILOT_VISUAL_STYLE",
        "Ilustrasi horor 2D sinematik dengan gerakan kamera halus",
    ).strip()

    scheduled_local = datetime.combine(day, PUBLISH_TIME, tzinfo=JAKARTA)
    scheduled_utc = scheduled_local.astimezone(timezone.utc)
    job_key = f"{day.isoformat()}-{plan['format']}-{PUBLISH_TIME.strftime('%H%M')}"

    row = {
        "job_key": job_key,
        "scheduled_for": scheduled_utc.isoformat(),
        "local_date": day.isoformat(),
        "slot_wib": PUBLISH_TIME.strftime("%H:%M"),
        "status": "queued",
        "payload": {
            "channel": channel,
            "topic": plan["topic"],
            "duration": plan["duration"],
            "age": age,
            "style": style,
            "format": plan["format"],
            "series": plan["series"],
            "episode": plan["episode"],
            "timezone": "Asia/Jakarta",
        },
    }

    client = create_client(supabase_url, service_key)
    result = (
        client.table("autopilot_jobs")
        .upsert([row], on_conflict="job_key", ignore_duplicates=True)
        .execute()
    )
    print(
        f"Jurnal Serem weekly plan checked: {day.isoformat()} WIB, "
        f"{plan['format']} at {PUBLISH_TIME.strftime('%H:%M')} WIB."
    )
    if getattr(result, "data", None):
        print(f"New queue rows: {len(result.data)}")
    else:
        print("The scheduled job already exists; no duplicate was created.")


if __name__ == "__main__":
    main()
