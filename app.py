import os
import json
import math
import hmac
import hashlib
import secrets
import tempfile
import requests
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as imageio
import numpy as np

from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


# ============================================================
# KONFIGURASI DASAR
# ============================================================
st.set_page_config(
    page_title="YouTube AutoPilot AI",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 YouTube AutoPilot AI")
st.caption("Generator konten, approval, render MP4, dan upload/jadwal YouTube.")

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
REDIRECT_URI_EXPECTED = (
    "https://youtube-autopilot-aiv2-bohwtccwgfdksftfcjvwfz.streamlit.app/"
)

# Aktifkan HTTPS wajib untuk aplikasi Streamlit Cloud.
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "0"


# ============================================================
# FUNGSI OAUTH
# State dibuat bertanda tangan supaya callback tidak bergantung
# pada st.session_state yang bisa berubah saat kembali dari Google.
# ============================================================
def make_oauth_state(client_secret: str) -> str:
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(
        client_secret.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    return f"{nonce}.{signature}"


def verify_oauth_state(state: str, client_secret: str) -> bool:
    try:
        nonce, supplied_signature = state.rsplit(".", 1)
        expected_signature = hmac.new(
            client_secret.encode("utf-8"),
            nonce.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(supplied_signature, expected_signature)
    except (ValueError, AttributeError):
        return False


def get_youtube_config():
    required = ("client_id", "client_secret", "redirect_uri")
    if "youtube" not in st.secrets:
        raise RuntimeError("Bagian [youtube] belum ada di Streamlit Secrets.")

    cfg = st.secrets["youtube"]
    missing = [key for key in required if not cfg.get(key)]
    if missing:
        raise RuntimeError(
            "Streamlit Secrets belum lengkap: " + ", ".join(missing)
        )

    redirect_uri = str(cfg["redirect_uri"]).strip()
    if redirect_uri != REDIRECT_URI_EXPECTED:
        st.warning(
            "Redirect URI di Secrets berbeda dari alamat aplikasi yang "
            "diharapkan. Pastikan sama persis dengan URI yang didaftarkan "
            "di Google Cloud."
        )

    client_config = {
        "web": {
            "client_id": str(cfg["client_id"]),
            "client_secret": str(cfg["client_secret"]),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri]
        }
    }
    return client_config, str(cfg["client_secret"]), redirect_uri




def process_oauth_callback(client_config, client_secret, redirect_uri):
    code = st.query_params.get("code")
    returned_state = st.query_params.get("state")
    oauth_error = st.query_params.get("error")

    if oauth_error:
        st.error(
            "Google membatalkan proses izin: " + str(oauth_error)
        )
        st.query_params.clear()
        return

    if not code:
        return

    if not returned_state or not verify_oauth_state(
        str(returned_state), client_secret
    ):
        st.error(
            "Validasi keamanan login gagal. "
            "Silakan mulai login baru."
        )
        st.query_params.clear()
        return

    try:
        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            redirect_uri=redirect_uri
        )

        flow.fetch_token(code=str(code))

        st.session_state["yt_credentials"] = (
            flow.credentials.to_json()
        )
        st.session_state["yt_connected"] = True

        st.query_params.clear()
        st.success("Login Google berhasil!")
        st.rerun()

    except Exception as exc:
        st.query_params.clear()
        st.error(
            "Gagal menyelesaikan login Google: " + str(exc)
        )
        st.caption(
            "Periksa Client ID, Client Secret, Redirect URI "
            "dan konfigurasi OAuth Google Cloud."
        )

def get_youtube_service():
    token_json = st.session_state.get("yt_credentials")
    if not token_json:
        return None

    try:
        credentials = Credentials.from_authorized_user_info(
            json.loads(token_json),
            SCOPES
        )

        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            st.session_state["yt_credentials"] = credentials.to_json()

        if not credentials.valid:
            st.session_state.pop("yt_credentials", None)
            st.session_state["yt_connected"] = False
            return None

        return build("youtube", "v3", credentials=credentials)
    except Exception as exc:
        st.session_state.pop("yt_credentials", None)
        st.session_state["yt_connected"] = False
        st.error("Sesi YouTube tidak dapat digunakan: " + str(exc))
        return None


# ============================================================
# ============================================================
# GEMINI-FIRST MULTI-AI ROUTER: GEMINI → OPENROUTER → GROQ
# ============================================================
from multi_ai_router import generate_json


def get_ai_config():
    cfg = st.secrets.get("ai", {})
    providers = {
        "gemini": ("gemini_api_key", "gemini_model", "gemini-2.5-flash"),
        "openrouter": ("openrouter_api_key", "openrouter_model", "openrouter/free"),
        "groq": ("groq_api_key", "groq_model", "openai/gpt-oss-20b"),
    }
    result = {}
    for provider, (key_name, model_name, default_model) in providers.items():
        result[f"{provider}_api_key"] = str(cfg.get(key_name, "")).strip()
        result[f"{provider}_model"] = str(cfg.get(model_name, default_model)).strip()
    return result


def normalize_ai_project(data, topic, channel, style, duration, age):
    if not isinstance(data, dict):
        raise ValueError("Format proyek dari AI tidak sesuai.")
    title = str(data.get("title", "")).strip()
    script = str(data.get("script", "")).strip()
    if not title or not script:
        raise ValueError("AI tidak menghasilkan judul atau naskah.")
    raw_scenes = data.get("storyboard", [])
    storyboard = []
    if isinstance(raw_scenes, list):
        for index, scene in enumerate(raw_scenes[:12]):
            if not isinstance(scene, dict):
                continue
            storyboard.append({
                "adegan": index + 1,
                "visual": str(scene.get("visual", "Karakter 3D orisinal bergerak")),
                "narasi": str(scene.get("narasi", "")),
                "durasi_detik": max(
                    3, int(scene.get("durasi_detik", max(3, duration // 5)))
                ),
            })
    if not storyboard:
        storyboard = [{
            "adegan": 1,
            "visual": f"Karakter 3D orisinal, latar {style}, tema {topic}",
            "narasi": script[:500],
            "durasi_detik": duration,
        }]
    return {
        "title": title[:100],
        "description": str(data.get("description", title)).strip(),
        "tags": str(data.get("tags", "#EdukasiAnak #BelajarSambilBermain")),
        "topic": topic,
        "duration": duration,
        "age": age,
        "style": style,
        "script": script,
        "lyric": str(data.get("lyric", "")),
        "storyboard": storyboard,
        "status": "Menunggu persetujuan",
        "approved": False,
        "created": date.today().isoformat(),
    }


def run_youtube_multi_agent(topic, channel, style, duration, age):
    import os

    cfg = get_ai_config()
    env_names = {
        "gemini": "GEMINI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "groq": "GROQ_API_KEY",
    }
    model_env_names = {
        "gemini": "GEMINI_MODEL",
        "openrouter": "OPENROUTER_MODEL",
        "groq": "GROQ_MODEL",
    }
