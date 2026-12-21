"""Persist the YouTube OAuth refresh token in a service-role-only Supabase row."""
from datetime import datetime, timezone

from supabase import create_client


def save_refresh_token(refresh_token: str, supabase_url: str, service_role_key: str) -> None:
    if not refresh_token:
        raise ValueError("Google tidak mengirim refresh token. Putuskan izin aplikasi lalu hubungkan ulang dengan consent.")
    if not supabase_url or not service_role_key:
        raise RuntimeError("Tambahkan SUPABASE_URL dan SUPABASE_SERVICE_ROLE_KEY pada Streamlit Secrets.")
    client = create_client(supabase_url, service_role_key)
    client.table("youtube_oauth_credentials").upsert({
        "id": 1,
        "refresh_token": refresh_token,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).execute()
