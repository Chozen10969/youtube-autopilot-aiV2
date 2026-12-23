"""Upload due rendered AutoPilot videos to YouTube as Public."""
import os
from datetime import datetime, timezone

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from supabase import create_client

BUCKET = os.getenv("AUTOPILOT_VIDEO_BUCKET", "autopilot-videos")
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def main():
    supabase = create_client(
        os.environ["SUPABASE_URL"].strip(),
        os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip(),
    )
    client_id = os.environ["GOOGLE_CLIENT_ID"].strip()
    client_secret = os.environ["GOOGLE_CLIENT_SECRET"].strip()

    saved = (
        supabase.table("youtube_oauth_credentials")
        .select("refresh_token").eq("id", 1).limit(1).execute()
    )
    if not saved.data:
        raise RuntimeError("YouTube OAuth belum tersimpan. Hubungkan akun Google dari aplikasi Streamlit.")
    refresh_token = saved.data[0]["refresh_token"]

    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    credentials.refresh(Request())
    youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)

    result = (
        supabase.table("autopilot_jobs").select("*")
        .eq("status", "rendered").order("scheduled_for").limit(1).execute()
    )
    jobs = result.data or []
    if not jobs:
        print("No rendered AutoPilot jobs. Nothing to publish.")
        return

    job = jobs[0]
    job_id = job["id"]
    payload = job.get("payload") or {}
    content = payload.get("content") or {}
    render = payload.get("render") or {}
    storage_path = render.get("storage_path")
    if not storage_path:
        raise RuntimeError(f"Job {job_id} has no rendered storage path.")

    # Claim before upload so overlapping workflow runs cannot publish the same job.
    claim = (
        supabase.table("autopilot_jobs")
        .update({"status": "processing", "updated_at": now_iso(), "last_error": None})
        .eq("id", job_id).eq("status", "rendered").select("id").execute()
    )
    if not claim.data:
        print(f"Job {job_id} was claimed by another worker; skipping.")
        return

    try:
        video_bytes = supabase.storage.from_(BUCKET).download(storage_path)
        temp_path = f"/tmp/autopilot-{job_id}.mp4"
        with open(temp_path, "wb") as f:
            f.write(video_bytes)

        title = str(content.get("title") or f"Video AutoPilot {job_id}")[:100]
        description = str(content.get("description") or title)
        tags = [tag.strip().lstrip("#") for tag in str(content.get("tags") or "").split() if tag.strip()]
        tags = [tag[:30] for tag in tags[:15]]
        video_format = str(content.get("format") or "short")
        channel_hashtags = (
            "#JurnalSerem #CeritaHoror #CeritaMistis #HororIndonesia #Misteri"
            if video_format == "long"
            else "#Shorts #JurnalSerem #CeritaHoror #CeritaMistis"
        )
        body = {
            "snippet": {
                "title": title,
                "description": description + f"\n\n{channel_hashtags}",
                "tags": tags,
                "categoryId": "24",
            },
            "status": {
                "privacyStatus": "public",
            },
        }
        response = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=MediaFileUpload(temp_path, mimetype="video/mp4", resumable=True),
        ).execute()
        video_id = response["id"]
        payload["youtube"] = {
            "video_id": video_id,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "privacy_status": "public",
            "uploaded_at": now_iso(),
        }
        supabase.table("autopilot_jobs").update({
            "status": "published",
            "youtube_video_id": video_id,
            "payload": payload,
            "updated_at": now_iso(),
            "last_error": None,
        }).eq("id", job_id).execute()
        print(f"Published job {job_id}: https://www.youtube.com/watch?v={video_id}")
    except Exception as exc:
        supabase.table("autopilot_jobs").update({
            "status": "rendered",
            "last_error": f"{type(exc).__name__}: {str(exc)}"[:1500],
            "updated_at": now_iso(),
        }).eq("id", job_id).execute()
        raise
    finally:
        if os.path.exists(f"/tmp/autopilot-{job_id}.mp4"):
            os.remove(f"/tmp/autopilot-{job_id}.mp4")


if __name__ == "__main__":
    main()
