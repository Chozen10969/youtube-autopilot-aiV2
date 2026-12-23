import os
import json
import math
import hmac
import hashlib
import secrets
import random
import tempfile
import zipfile
import subprocess
import time
import requests
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np

from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from youtube_token_store import save_refresh_token


# ============================================================
# KONFIGURASI DASAR
# ============================================================
st.set_page_config(
    page_title="Video Random Lucu | Studio Video Komedi",
    page_icon="🎬",
    layout="wide"
)

st.title("😂 Video Random Lucu")
st.caption("Studio otomatis video lucu random · Komedi absurd, kejadian kocak, dan Shorts.")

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

        supabase_cfg = st.secrets.get("supabase", {})
        supabase_url = str(
            os.getenv("SUPABASE_URL")
            or st.secrets.get("SUPABASE_URL", "")
            or supabase_cfg.get("url", "")
        ).strip()
        supabase_service_key = str(
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
            or st.secrets.get("SUPABASE_SERVICE_ROLE_KEY", "")
            or supabase_cfg.get("service_role_key", "")
        ).strip()
        save_refresh_token(
            flow.credentials.refresh_token,
            supabase_url,
            supabase_service_key,
        )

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
# CLAUDE-FIRST MULTI-AI ROUTER: CLAUDE → GEMINI → OPENROUTER
# ============================================================
from multi_ai_router import generate_json


def get_ai_config():
    cfg = st.secrets.get("ai", {})
    providers = {
        "claude": ("claude_api_key", "claude_model", "anthropic/claude-sonnet-5.5"),
        "gemini": ("gemini_api_key", "gemini_model", "gemini-3.8-flash"),
        "openrouter": ("openrouter_api_key", "openrouter_model", "openrouter/free"),
    }
    result = {}
    for provider, (key_name, model_name, default_model) in providers.items():
        secret_value = cfg.get(key_name, "")
        if provider == "claude" and not secret_value:
            secret_value = st.secrets.get("CLAUDE_API_KEY", "")
        result[f"{provider}_api_key"] = str(secret_value).strip()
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
                "visual": str(scene.get("visual", "Animasi komedi 2D berwarna cerah dengan gerakan ekspresif")),
                "narasi": str(scene.get("narasi", "")),
                "durasi_detik": max(
                    3, int(scene.get("durasi_detik", max(3, duration // 5)))
                ),
            })
    if not storyboard:
        storyboard = [{
            "adegan": 1,
            "visual": f"Animasi komedi 2D cerah, latar {style}, tema {topic}",
            "narasi": script[:500],
            "durasi_detik": duration,
        }]
    return {
        "title": title[:100],
        "description": str(data.get("description", title)).strip(),
        "tags": str(data.get("tags", "#VideoRandomLucu #VideoLucu #Komedi")),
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
        "claude": "CLAUDE_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
    }
    model_env_names = {
        "claude": "CLAUDE_MODEL",
        "gemini": "GEMINI_MODEL",
        "openrouter": "OPENROUTER_MODEL",
    }
    for provider, env_name in env_names.items():
        key = cfg[f"{provider}_api_key"]
        if key:
            os.environ[env_name] = key
        else:
            os.environ.pop(env_name, None)
        os.environ[model_env_names[provider]] = cfg[f"{provider}_model"]

    prompt = f"""
Buat paket produksi video YouTube komedi random yang lucu dan menghibur dalam bahasa Indonesia.
Topik: {topic}
Nama channel: {channel}
Gaya visual: {style}
Durasi target: {duration} detik
Target penonton: {age}

Buat sketsa komedi orisinal dengan hook lucu dalam 1–3 detik, situasi absurd yang mudah dipahami, eskalasi kelucuan, punchline kuat, dan ending menghibur. Variasikan tema: hewan bertingkah seperti manusia, salah paham, kejadian sehari-hari yang absurd, eksperimen kocak yang aman, benda seolah hidup, dan humor visual. Jangan membuat lelucon yang merendahkan kelompok tertentu, berbahaya, atau meniru karakter/karya berhak cipta.

IDENTITAS VIDEO RANDOM LUCU: kanal hiburan berisi video komedi random yang ceria, ekspresif, dan mudah dibagikan. Utamakan visual animasi 2D bergerak atau ilustrasi komedi dengan ekspresi wajah jelas, warna cerah, gerakan kamera dinamis, dan aksi visual yang lucu.

Jika durasi 30–120 detik: buat komedi Shorts dengan hook cepat dan punchline yang kuat. Jika durasi 480–900 detik: buat kompilasi/sketsa komedi 8–15 menit dengan 8–12 segmen lucu yang bervariasi. Hindari pengulangan dan pastikan setiap segmen punya momen lucu tersendiri.

Kembalikan SATU objek JSON dengan struktur:
{{
  "title": "judul maksimal 100 karakter",
  "description": "deskripsi YouTube dan ajakan yang wajar",
  "tags": "#tagar #tagar",
  "script": "naskah narasi lengkap",
  "lyric": "lirik pendek orisinal atau string kosong",
  "storyboard": [
    {{
      "visual": "deskripsi visual karakter dan gerakan yang spesifik",
      "narasi": "narasi adegan",
      "durasi_detik": 10
    }}
  ]
}}
Buat 3–8 adegan untuk Shorts atau 8–12 adegan untuk video panjang. Setiap adegan harus berisi narasi yang cukup agar total audio mendekati durasi target.
Jangan sertakan markdown atau teks di luar JSON.
"""
    result, provider, fallback_errors = generate_json(
        prompt,
        task="creative",
        required_keys=("title", "script", "storyboard"),
        timeout=90,
    )
    project = normalize_ai_project(result, topic, channel, style, duration, age)
    project["ai_provider"] = provider
    project["ai_agents"] = [provider]
    project["ai_fallback_errors"] = fallback_errors
    return project


# DATA PROYEK DAN GENERATOR
# ============================================================
if "projects" not in st.session_state:
    st.session_state.projects = []
TOPICS = [
    "Kucing bertingkah seperti bos", "Ayam sok jago yang ketakutan", "Salah paham paling kocak",
    "Orang panik karena hal sepele", "Hewan dan manusia bertukar peran", "Benda rumah tangga seolah hidup",
    "Eksperimen lucu yang gagal", "Kejadian absurd di warung", "Robot belajar jadi manusia", "Kompilasi momen apes yang aman",
]


def make_content(topic, channel, style, duration, age, idx=0):
    """Buat konsep komedi random; pilihan adegan diacak agar hasil tidak monoton."""
    ideas = {
        "Kucing bertingkah seperti bos": [
            ("Kucing duduk di kursi kantor memakai dasi, mengetuk meja dengan kaki.", "Bos kucing memanggil semua karyawan. Agenda rapat hari ini cuma satu: siapa yang menghabiskan ikan terakhir?"),
            ("Kucing menunjuk papan presentasi dengan grafik ikan yang terus naik.", "Presentasinya sangat serius. Sayangnya, semua grafik berakhir dengan gambar ikan."),
            ("Kucing tertidur di atas laptop saat rapat berlangsung.", "Ketika ditanya pendapatnya, sang bos menjawab dengan dengkuran paling meyakinkan.")
        ],
        "Ayam sok jago yang ketakutan": [
            ("Ayam berjalan gagah di halaman, dada dibusungkan.", "Ayam ini mengaku paling pemberani di kampung. Katanya, tidak ada yang bisa membuatnya takut."),
            ("Bayangan balon kecil bergerak tertiup angin di belakang ayam.", "Sampai sebuah balon lewat. Sang jagoan langsung lupa cara berjalan."),
            ("Ayam bersembunyi di balik sandal yang jauh lebih kecil.", "Sejak itu, gelar paling berani resmi diberikan kepada… sandal.")
        ],
        "Salah paham paling kocak": [
            ("Dua teman berbicara serius di depan warung.", "Dia bilang, 'Aku sudah nunggu kamu dari tadi.' Temannya langsung merasa bersalah."),
            ("Teman kedua menunjuk jam dinding dengan ekspresi dramatis.", "Ternyata yang ditunggu bukan orangnya, tapi promo mi instan yang tinggal satu menit."),
            ("Keduanya berlari ke rak mi instan.", "Persahabatan memang penting. Tapi diskon mi instan ternyata lebih mendesak.")
        ],
        "Orang panik karena hal sepele": [
            ("Seseorang mencari ponsel dengan panik sambil mengacak sofa.", "Ponselnya hilang! Rumah sudah dibongkar, bantal sudah diperiksa, semua orang ikut panik."),
            ("Orang itu menelepon ponselnya sendiri memakai ponsel yang sedang dipegang.", "Dia akhirnya punya ide jenius: telepon nomor ponselnya."),
            ("Ia terdiam melihat ponsel di tangannya.", "Kasus selesai. Detektifnya perlu libur panjang.")
        ],
        "Hewan dan manusia bertukar peran": [
            ("Anjing santai di sofa sementara manusia memakai kalung dan duduk di lantai.", "Hari ini mereka bertukar peran. Anjing bekerja dari rumah, manusia menunggu jadwal jalan-jalan."),
            ("Anjing memberikan tali ke manusia yang sedang rebahan.", "Jam jalan-jalan sudah tiba. Manusia malah pura-pura tidur."),
            ("Anjing memasang ekspresi kecewa.", "Pemiliknya akhirnya sadar: ternyata yang paling susah dilatih itu manusia.")
        ],
        "Benda rumah tangga seolah hidup": [
            ("Sapu berdiri sendiri di sudut ruangan dengan pose seperti penjaga.", "Sapu di rumah ini mulai mogok. Katanya, dia capek disuruh bersih-bersih sendirian."),
            ("Kemoceng dan lap berkumpul seperti sedang rapat.", "Mereka menuntut bonus dan libur akhir pekan."),
            ("Pemilik rumah datang membawa vacuum cleaner.", "Negosiasi langsung selesai. Semua alat kebersihan mendadak rajin.")
        ],
        "Eksperimen lucu yang gagal": [
            ("Seseorang menyiapkan eksperimen sederhana dengan gelas dan kertas.", "Hari ini kita akan melakukan eksperimen paling mudah di dunia. Katanya."),
            ("Kertas terbang dan membuat semua alat berantakan.", "Secara teori berhasil. Secara praktik, ruang tamu jadi korban."),
            ("Orang itu tersenyum sambil memegang sapu.", "Kesimpulannya: eksperimen berikutnya dilakukan di luar rumah.")
        ],
        "Kejadian absurd di warung": [
            ("Pelanggan berdiri serius di depan etalase warung.", "Seorang pelanggan memesan nasi goreng tanpa nasi. Penjualnya langsung butuh waktu untuk memproses."),
            ("Penjual menatap pelanggan sambil mengangkat alis.", "Setelah berpikir keras, penjual bertanya: 'Jadi mau gorengannya saja atau mau ikut bingung?'"),
            ("Pelanggan mengangguk dengan bangga.", "Akhirnya mereka sepakat: pesan es teh saja dulu.")
        ],
        "Robot belajar jadi manusia": [
            ("Robot kecil mencoba meniru orang sedang tertawa.", "Robot ini diprogram untuk memahami manusia. Pelajaran pertamanya: cara tertawa."),
            ("Robot tertawa terlalu lama sampai baterainya berkedip.", "Dia tertawa pada lelucon yang bahkan belum selesai."),
            ("Robot menampilkan tulisan ERROR di wajah digitalnya.", "Kesimpulannya, memahami manusia ternyata butuh memori tak terbatas.")
        ],
        "Kompilasi momen apes yang aman": [
            ("Seseorang berjalan penuh percaya diri lalu salah masuk pintu.", "Momen pertama: masuk dengan penuh gaya, keluar dengan penuh pertanyaan."),
            ("Orang lain melambaikan tangan ke seseorang yang ternyata bukan temannya.", "Momen kedua: melambaikan tangan dengan semangat, lalu pura-pura sedang mengusir lalat."),
            ("Seseorang mencari kacamata yang ternyata bertengger di kepala.", "Momen ketiga: pencarian besar berakhir di atas kepala sendiri.")
        ]
    }
    topic = topic if topic in ideas else list(ideas)[idx % len(ideas)]
    scenes = ideas[topic][:]
    # Acak urutan tema yang dipilih, tetapi pertahankan alur setup-punchline di dalam sketsa.
    title_options = ["Plot Twist Paling Absurd", "Kok Bisa Begini?!", "Ketika Logika Sedang Libur", "Hari Ini Ada-Ada Saja"]
    title = f"{topic}: {title_options[idx % len(title_options)]}"
    storyboard = []
    count = min(len(scenes), max(3, math.ceil(duration / 15)))
    for i, (visual, narration) in enumerate(scenes[:count]):
        storyboard.append({
            "adegan": i + 1,
            "visual": f"{visual} Gaya visual: {style}. Animasi 2D ekspresif, warna cerah, gerakan lucu.",
            "narasi": narration,
            "durasi_detik": max(3, duration // count)
        })
    intro = f"Siap-siap ketawa! Ini dia: {topic.lower()}."
    script = intro + "\n\n" + "\n\n".join(s["narasi"] for s in storyboard)
    return {
        "title": title[:100],
        "description": f"{title}. Video komedi random dari {channel}. Tonton sampai akhir untuk punchline-nya!",
        "tags": "#VideoRandomLucu #VideoLucu #Komedi #Humor #Shorts",
        "topic": topic, "duration": duration, "age": age, "style": style,
        "script": script, "lyric": "", "storyboard": storyboard,
        "status": "Menunggu persetujuan", "approved": False,
        "created": date.today().isoformat()
    }


def gemini_generate_with_retry(endpoint, api_key, body, max_attempts=5):
    """Retry temporary Gemini API failures with exponential backoff."""
    retryable_statuses = {429, 500, 502, 503, 504}
    last_error = None

    for attempt in range(max_attempts):
        try:
            response = requests.post(
                endpoint,
                params={"key": api_key},
                json=body,
                timeout=900,
            )
            if response.status_code not in retryable_statuses:
                response.raise_for_status()
                return response

            last_error = RuntimeError(
                f"Gemini sementara tidak tersedia (HTTP {response.status_code}): "
                f"{response.text[:500]}"
            )
            if attempt == max_attempts - 1:
                break

            retry_after = response.headers.get("Retry-After")
            try:
                delay = min(max(float(retry_after), 1.0), 30.0) if retry_after else min(2 ** (attempt + 1), 16)
            except (TypeError, ValueError):
                delay = min(2 ** (attempt + 1), 16)
            time.sleep(delay)

        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc
            if attempt == max_attempts - 1:
                break
            time.sleep(min(2 ** (attempt + 1), 16))

    raise RuntimeError(
        f"Gemini gagal setelah {max_attempts} percobaan. "
        f"Coba lagi beberapa menit kemudian. Detail: {last_error}"
    )


def analyze_video_for_shorts(video_path, mime_type, api_key, max_clips=5):
    """Upload a user-provided, rights-cleared video to Gemini and request clip timestamps."""
    upload_url = "https://generativelanguage.googleapis.com/upload/v1beta/files"
    with open(video_path, "rb") as source:
        response = requests.post(
            upload_url,
            params={"key": api_key},
            headers={"X-Goog-Upload-Protocol": "multipart"},
            files={
                "metadata": (None, json.dumps({"file": {"display_name": os.path.basename(video_path)}}), "application/json"),
                "file": (os.path.basename(video_path), source, mime_type),
            },
            timeout=900,
        )
    response.raise_for_status()
    file_info = response.json().get("file", {})
    file_name = file_info.get("name")
    if not file_name:
        raise RuntimeError("Gemini tidak mengembalikan ID file video.")

    file_uri = file_info.get("uri")
    state = file_info.get("state", "")
    for _ in range(60):
        if state == "ACTIVE":
            break
        if state == "FAILED":
            raise RuntimeError("Gemini gagal memproses file video.")
        time.sleep(5)
        poll = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/{file_name}",
            params={"key": api_key}, timeout=30
        )
        poll.raise_for_status()
        file_info = poll.json()
        state = file_info.get("state", "")
        file_uri = file_info.get("uri", file_uri)
    if state != "ACTIVE" or not file_uri:
        raise RuntimeError("Pemrosesan video Gemini belum selesai. Coba video yang lebih kecil.")

    prompt = f"""
Analisis video ini dan pilih maksimal {max_clips} momen terbaik untuk YouTube Shorts.
Pilih momen yang punya hook kuat, emosi/kejutan/ketegangan, konteks yang cukup, dan bisa dipahami tanpa menyesatkan.
Jangan mengarang ucapan atau kejadian. Hindari bagian yang melanggar privasi atau hak pihak ketiga.
Setiap klip harus berdurasi 30 sampai 60 detik, tidak melewati durasi video, dan sebaiknya tidak tumpang tindih.
Kembalikan JSON saja dengan struktur:
{{
 "clips":[
  {{
   "title":"judul pendek berbahasa Indonesia",
   "start_seconds":12.5,
   "end_seconds":52.0,
   "reason":"alasan memilih momen ini",
   "hook":"kalimat hook",
   "captions":[
    {{"start":0.0,"end":3.0,"text":"teks subtitle singkat"}}
   ]
  }}
 ]
}}
Waktu subtitle relatif terhadap awal klip. Maksimal 12 cue subtitle per klip. Waktu harus akurat terhadap video.
"""
    body = {
        "contents": [{
            "parts": [
                {"file_data": {"mime_type": mime_type, "file_uri": file_uri}},
                {"text": prompt}
            ]
        }],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}
    }
    generated = gemini_generate_with_retry(
        "https://generativelanguage.googleapis.com/v1/models/gemini-3.8-flash:generateContent",
        api_key,
        body,
        max_attempts=5,
    )
    candidates = generated.json().get("candidates", [])
    raw = candidates[0]["content"]["parts"][0]["text"] if candidates else ""
    result = json.loads(raw)
    return result.get("clips", []), file_name


def srt_timestamp(seconds):
    millis = max(0, int(round(float(seconds) * 1000)))
    hours, millis = divmod(millis, 3600000)
    minutes, millis = divmod(millis, 60000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"


def create_shorts_package(source_path, clips, output_zip):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix="jurnal-serem-clips-") as workdir:
        manifest = []
        for index, clip in enumerate(clips, 1):
            start = float(clip["start_seconds"])
            end = float(clip["end_seconds"])
            duration = end - start
            if start < 0 or duration < 30 or duration > 60:
                continue
            safe_title = "".join(c if c.isalnum() or c in "-_ " else "" for c in str(clip.get("title", f"Short {index}"))).strip()
            stem = f"short_{index:02d}_{safe_title[:36].replace(' ', '_') or 'clip'}"
            mp4_path = os.path.join(workdir, stem + ".mp4")
            srt_path = os.path.join(workdir, stem + ".srt")
            subprocess.run([
                ffmpeg, "-y", "-ss", str(start), "-i", source_path, "-t", str(duration),
                "-vf", "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                mp4_path
            ], check=True, capture_output=True, text=True, timeout=900)

            cues = clip.get("captions", [])
            srt_lines = []
            for cue_no, cue in enumerate(cues[:12], 1):
                cue_start = max(0, min(duration, float(cue.get("start", 0))))
                cue_end = max(cue_start + 0.2, min(duration, float(cue.get("end", duration))))
                caption = str(cue.get("text", "")).replace("-->", "→").strip()
                if caption:
                    srt_lines.extend([str(cue_no), f"{srt_timestamp(cue_start)} --> {srt_timestamp(cue_end)}", caption, ""])
            with open(srt_path, "w", encoding="utf-8-sig") as subtitle:
                subtitle.write("\n".join(srt_lines))
            manifest.append({
                "mp4": mp4_path, "srt": srt_path, "title": clip.get("title", stem),
                "start": start, "end": end, "reason": clip.get("reason", ""),
                "hook": clip.get("hook", "")
            })
        if not manifest:
            raise RuntimeError("AI tidak menghasilkan rentang klip valid 30–60 detik.")
        with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in manifest:
                archive.write(item["mp4"], os.path.basename(item["mp4"]))
                archive.write(item["srt"], os.path.basename(item["srt"]))
            archive.writestr("daftar_klip.json", json.dumps(manifest, ensure_ascii=False, indent=2, default=str))
    return manifest


# ============================================================
# HIGGSFIELD AI VIDEO GENERATION
# ============================================================
def get_higgsfield_credentials():
    """Read Higgsfield credentials from Streamlit Secrets, preferring the explicit pair."""
    cfg = st.secrets.get("higgsfield", {})

    # Prefer the newly configured separate Key ID + Secret pair over any legacy HF_KEY.
    key_id = str(
        cfg.get("api_key_id", st.secrets.get("HF_API_KEY", st.secrets.get("HF_API_KEY_ID", "")))
    ).strip()
    key_secret = str(
        cfg.get("api_key_secret", st.secrets.get("HF_API_SECRET", st.secrets.get("HF_API_KEY_SECRET", "")))
    ).strip()
    if key_id and key_secret:
        return key_id, key_secret

    # Fall back to the combined format only when a complete separate pair is absent.
    combined = str(cfg.get("api_key", st.secrets.get("HF_KEY", ""))).strip()
    if combined and ":" in combined:
        return combined, ""

    return key_id, key_secret


def generate_higgsfield_scene(
    prompt, key_id, key_secret="", duration=5, resolution="720p",
    aspect_ratio="9:16", bitrate_mode="high", output_format="mp4",
    generate_audio=True
):
    """Generate one Seedance 2.6 clip using the official Higgsfield Python SDK."""

    # Configure credentials before importing the SDK so its auth layer sees the
    # current Streamlit Secrets on its first credential lookup.
    if key_secret:
        os.environ.pop("HF_KEY", None)
        os.environ["HF_API_KEY"] = key_id
        os.environ["HF_API_SECRET"] = key_secret
    else:
        if ":" not in key_id:
            raise RuntimeError(
                "Format API key Higgsfield tidak lengkap. Isi api_key_id dan "
                "api_key_secret, atau api_key dengan format KEY_ID:KEY_SECRET."
            )
        os.environ["HF_KEY"] = key_id
        os.environ.pop("HF_API_KEY", None)
        os.environ.pop("HF_API_SECRET", None)

    # Import only after setting the environment variables expected by the SDK.
    import higgsfield_client

    endpoint = "bytedance/seedance-2.6/text-to-video"
    arguments = {
        "prompt": prompt,
        "duration": int(duration),
        "resolution": resolution,
        "aspect_ratio": aspect_ratio,
        "bitrate_mode": bitrate_mode,
        "output_format": output_format,
        "generate_audio": bool(generate_audio),
    }

    try:
        result = higgsfield_client.subscribe(endpoint, arguments=arguments)
    except Exception as exc:
        message = str(exc)
        if "401" in message or "Invalid credentials" in message:
            raise RuntimeError(
                "Higgsfield menolak API Key/Secret (401). Periksa pasangan "
                "api_key_id dan api_key_secret di Streamlit Secrets."
            ) from exc
        raise RuntimeError(f"SDK Higgsfield gagal: {message[:700]}") from exc

    # The SDK returns the completed response. Handle common video result shapes.
    video_url = None
    if isinstance(result, dict):
        video = result.get("video")
        if isinstance(video, dict):
            video_url = video.get("url")
        elif isinstance(video, str):
            video_url = video
        if not video_url:
            videos = result.get("videos")
            if isinstance(videos, list) and videos:
                first = videos[0]
                video_url = first.get("url") if isinstance(first, dict) else first
        if not video_url:
            outputs = result.get("outputs") or result.get("results")
            if isinstance(outputs, list) and outputs:
                first = outputs[0]
                if isinstance(first, dict):
                    video_url = first.get("url") or (first.get("video") or {}).get("url")

    if not video_url:
        raise RuntimeError(
            "SDK Higgsfield berhasil merespons, tetapi URL video tidak ditemukan. "
            "Periksa struktur hasil SDK di log aplikasi."
        )

    media = requests.get(video_url, timeout=180)
    media.raise_for_status()
    return media.content

def create_higgsfield_shorts(project, key_id, key_secret, seconds_per_scene=5, resolution="720p", aspect_ratio="9:16", bitrate_mode="high", output_format="mp4", generate_audio=True):
    """Generate each storyboard scene and join the returned clips into one vertical MP4."""
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix="higgsfield-comedy-") as workdir:
        clip_paths = []
        scenes = project.get("storyboard", [])
        if not scenes:
            raise RuntimeError("Storyboard proyek kosong.")
        for index, scene in enumerate(scenes, 1):
            prompt = (
                "Create a funny, family-friendly, original animated comedy scene for a vertical "
                "YouTube Shorts video. Bright colorful 3D cartoon animation, expressive characters, "
                "clear physical comedy, smooth natural motion, lively camera movement, polished "
                "high-quality animation. No subtitles, no captions, no logos, no watermark. "
                "Keep character appearance consistent within this scene. "
                f"Scene action: {scene.get('visual', '')} "
                f"Comedy narration context: {scene.get('narasi', '')}"
            )
            clip_bytes = generate_higgsfield_scene(prompt, key_id, key_secret, seconds_per_scene, resolution, aspect_ratio, bitrate_mode, output_format, generate_audio)
            clip_path = os.path.join(workdir, f"scene_{index:02d}.{output_format}")
            with open(clip_path, "wb") as output:
                output.write(clip_bytes)
            clip_paths.append(clip_path)

        concat_file = os.path.join(workdir, "clips.txt")
        with open(concat_file, "w", encoding="utf-8") as listing:
            for clip_path in clip_paths:
                listing.write("file '" + clip_path.replace("'", "'\\''") + "'\n")
        output_path = os.path.join(workdir, "video-random-lucu.mp4")
        long_edge = {"720p": 1280, "1080p": 1920, "4k": 3840}.get(resolution, 1280)
        ratio_w, ratio_h = (int(part) for part in aspect_ratio.split(":"))
        if ratio_w >= ratio_h:
            target_w, target_h = long_edge, max(2, int(long_edge * ratio_h / ratio_w))
        else:
            target_h, target_w = long_edge, max(2, int(long_edge * ratio_w / ratio_h))
        target_w -= target_w % 2
        target_h -= target_h % 2
        video_filter = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},setsar=1"
        command = [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", concat_file,
            "-vf", video_filter, "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", output_path
        ]
        done = subprocess.run(command, capture_output=True, text=True, timeout=900)
        if done.returncode != 0:
            raise RuntimeError("Gagal menggabungkan klip Higgsfield: " + done.stderr[-1200:])
        with open(output_path, "rb") as final_video:
            return final_video.read()

# ============================================================
# ANTARMUKA PRODUKSI KONTEN
# ============================================================
with st.sidebar:
    st.header("Pengaturan channel")
    channel = st.text_input("Nama channel", "Video Random Lucu")
    style = st.selectbox(
        "Konsep visual",
        [
            "Animasi 2D komedi warna cerah",
            "Kartun ekspresif dan slapstick",
            "Animasi 3D lucu",
            "Meme visual dan reaksi kocak",
            "Ilustrasi komedi dengan gerakan dinamis"
        ]
    )
    st.caption(
        "Pilih visual cerah, ekspresif, dan lucu. Gunakan ide orisinal; hindari "
        "meniru karakter atau karya berhak cipta."
    )

tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
    "🗓️ Generator Harian",
    "📋 Approval & Proyek",
    "🎞️ Render MP4",
    "📖 Panduan",
    "🤖 AI Multi-Agent",
    "✂️ AI Shorts Clipper",
    "🎥 Higgsfield AI"
])

with tab1:
    st.subheader("Generator video random lucu")
    st.caption("Buat video komedi random yang bervariasi; setiap generate menghasilkan ide dan punchline baru untuk Shorts maupun video panjang.")
    col1, col2, col3 = st.columns(3)
    with col1:
        target = st.selectbox("Jumlah konsep hari ini", [1, 2, 3])
    with col2:
        duration = st.selectbox(
            "Durasi tiap video",
            [30, 60, 90, 120],
            index=2,
            format_func=lambda x: f"{x} detik"
        )
    with col3:
        age = st.selectbox(
            "Target penonton",
            ["Remaja dan dewasa (13+)", "Dewasa (18+)", "Penonton umum"]
        )

    chosen = st.multiselect(
        "Tema pilihan (kosongkan untuk tema random)",
        TOPICS,
        default=[]
    )

    if st.button(
        "✨ Buat rencana konten",
        type="primary",
        use_container_width=True
    ):
        for index, topic in enumerate(random.sample(chosen or TOPICS, k=min(target, len(chosen or TOPICS)))):
            st.session_state.projects.insert(
                0,
                make_content(topic, channel, style, duration, age, index)
            )
        st.success("Konsep video lucu berhasil dibuat secara random.")
        st.rerun()

with tab2:
    st.subheader("Periksa dan setujui konten")
    if not st.session_state.projects:
        st.warning("Belum ada konten. Buat rencana di tab Generator Harian.")
    else:
        st.write(f"Total proyek dalam sesi ini: **{len(st.session_state.projects)}**")
        for idx, project in enumerate(st.session_state.projects):
            with st.expander(
                f"{project['title']} · {project['status']} · {project['created']}",
                expanded=(idx == 0)
            ):
                st.write(
                    f"**Tema:** {project['topic']} | "
                    f"**Durasi:** {project['duration']} detik | "
                    f"**Usia:** {project['age']}"
                )
                st.text_input(
                    "Judul",
                    value=project["title"],
                    key=f"title_{idx}"
                )
                st.text_area(
                    "Deskripsi YouTube",
                    value=project["description"],
                    height=80,
                    key=f"desc_{idx}"
                )
                st.text_input(
                    "Tagar",
                    value=project["tags"],
                    key=f"tags_{idx}"
                )
                st.text_area(
                    "Naskah",
                    value=project["script"],
                    height=180,
                    key=f"script_{idx}"
                )
                if project.get("lyric"):
                    st.write("**Teks tambahan:**", project["lyric"])
                st.dataframe(project["storyboard"], use_container_width=True)

                left, right = st.columns(2)
                with left:
                    if st.button(
                        "✅ Setujui untuk render",
                        key=f"approve_{idx}",
                        use_container_width=True
                    ):
                        project["approved"] = True
                        project["status"] = "Disetujui untuk render"
                        st.rerun()
                with right:
                    if st.button(
                        "↩️ Kembalikan untuk revisi",
                        key=f"revise_{idx}",
                        use_container_width=True
                    ):
                        project["approved"] = False
                        project["status"] = "Perlu revisi"
                        st.rerun()

        backup = json.dumps(
            st.session_state.projects,
            ensure_ascii=False,
            indent=2
        )
        st.download_button(
            "⬇️ Simpan cadangan semua proyek (JSON)",
            backup,
            file_name="autopilot-projects.json",
            mime="application/json"
        )

        uploaded_backup = st.file_uploader(
            "Pulihkan proyek dari file JSON cadangan",
            type=["json"]
        )
        if uploaded_backup is not None:
            try:
                restored = json.load(uploaded_backup)
                if isinstance(restored, list):
                    st.session_state.projects = restored
                    st.success("Cadangan berhasil dimuat.")
                    st.rerun()
                else:
                    st.error("Format file tidak sesuai.")
            except Exception:
                st.error("File JSON tidak dapat dibaca.")

with tab7:
    st.subheader("🎥 Higgsfield AI — Animasi Video")
    st.caption("Buat adegan komedi bergerak menggunakan Higgsfield Seedance 2.6, lalu gabungkan menjadi satu MP4.")
    hf_key, hf_secret = get_higgsfield_credentials()
    if not hf_key:
        st.warning("Higgsfield belum tersambung. Masukkan Key ID dan Secret di Streamlit Secrets.")
        st.markdown("Buat kredensial di [Higgsfield API Console](https://open.higgsfield.ai/api-keys), lalu simpan kedua nilai tersebut secara terpisah.")
        st.code('[higgsfield]\napi_key_id = "KEY_ID_ANDA"\napi_key_secret = "SECRET_ANDA"', language="toml")
        st.caption("SDK resmi Higgsfield aktif. Simpan Key ID dan Secret hanya di Streamlit Secrets, jangan di GitHub atau chat.")
    else:
        st.success("Kredensial Higgsfield ditemukan di server.")
        st.caption("Model aktif: Seedance 2.6 · Audio dapat diaktifkan/nonaktifkan.")
        st.warning("Tarif dasar per detik: 720p US$0.2647, 1080p US$0.6518, 4K US$1.1052. Setiap adegan berbayar.")
    if not st.session_state.projects:
        st.info("Buat proyek komedi terlebih dahulu di tab Generator Harian.")
    else:
        hf_choices = [f"{i + 1}. {p['title']} — {p['status']}" for i, p in enumerate(st.session_state.projects)]
        hf_selected = st.selectbox("Pilih proyek untuk dibuat dengan Higgsfield", range(len(hf_choices)), format_func=lambda i: hf_choices[i], key="hf_project_select")
        hf_project = st.session_state.projects[hf_selected]
        if not hf_project.get("approved"):
            st.info("Setujui proyek terlebih dahulu di tab Approval & Proyek.")
        else:
            hf_seconds = st.slider("Durasi setiap adegan", 4, 30, 5, key="hf_scene_seconds")
            hf_resolution = st.selectbox("Resolusi", ["720p", "1080p", "4k"], key="hf_resolution")
            hf_aspect = st.selectbox("Rasio video", ["9:16", "16:9", "4:3", "1:1", "3:4", "21:9"], key="hf_aspect")
            hf_bitrate = st.selectbox("Bitrate", ["high", "standard"], key="hf_bitrate")
            hf_format = st.selectbox("Format sumber", ["mp4", "mov"], key="hf_format")
            hf_audio = st.checkbox("Buat audio generatif", value=True, key="hf_audio")
            hf_rates = {"720p": 0.2647, "1080p": 0.6518, "4k": 1.1052}
            hf_scene_count = len(hf_project.get("storyboard", []))
            estimated_cost = hf_scene_count * hf_seconds * hf_rates[hf_resolution]
            st.caption(f"Jumlah adegan: {hf_scene_count} · Perkiraan durasi hasil: sekitar {hf_scene_count * hf_seconds} detik.")
            st.caption(f"Estimasi biaya Seedance 2.6: US${estimated_cost:.2f} (tarif dasar, belum termasuk diskon/pajak).")
            if st.button("🚀 Buat video dengan Seedance 2.6", type="primary", disabled=not hf_key or (":" not in hf_key and not hf_secret), use_container_width=True):
                try:
                    with st.spinner("Seedance 2.6 sedang membuat adegan animasi. Proses dapat memerlukan beberapa menit dan menggunakan saldo API."):
                        hf_video = create_higgsfield_shorts(hf_project, hf_key, hf_secret, hf_seconds, hf_resolution, hf_aspect, hf_bitrate, hf_format, hf_audio)
                    st.video(hf_video)
                    st.download_button("⬇️ Unduh MP4 Higgsfield", hf_video, file_name="video-random-lucu-seedance-2-6.mp4", mime="video/mp4")
                    st.success("Video Seedance 2.6 berhasil dibuat.")
                except Exception as exc:
                    st.error("Pembuatan video Higgsfield gagal: " + str(exc))
with tab3:
    st.subheader("Render video random lucu")
    if not st.session_state.projects:
        st.warning("Buat proyek terlebih dahulu.")
    else:
        choices = [
            f"{i + 1}. {p['title']} — {p['status']}"
            for i, p in enumerate(st.session_state.projects)
        ]
        selected = st.selectbox(
            "Pilih proyek",
            range(len(choices)),
            format_func=lambda i: choices[i]
        )
        project = st.session_state.projects[selected]

        if not project["approved"]:
            st.warning(
                "Proyek belum disetujui. Setujui di tab Approval & Proyek."
            )
        else:
            st.caption(
                "Pratinjau lokal menggunakan visual sederhana. Pipeline otomatis memakai ilustrasi horor 2D, narasi TTS, dan gerakan kamera halus; belum animasi karakter frame-by-frame."
            )
            if st.button("🎬 Render MP4", type="primary"):
                output_path = None
                try:
                    width, height, fps = 720, 1280, 12
                    total_frames = min(900, project["duration"] * fps)
                    texts = [
                        scene["narasi"] for scene in project["storyboard"]
                    ]
                    palette = [(255, 225, 130), (160, 225, 255), (255, 180, 205), (190, 245, 180), (220, 190, 255)]

                    output = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".mp4"
                    )
                    output_path = output.name
                    output.close()

                    writer = imageio.get_writer(
                        output_path,
                        fps=fps,
                        codec="libx264",
                        quality=7,
                        macro_block_size=16
                    )
                    try:
                        try:
                            big_font = ImageFont.truetype(
                                "DejaVuSans-Bold.ttf", 58
                            )
                            small_font = ImageFont.truetype(
                                "DejaVuSans.ttf", 30
                            )
                        except Exception:
                            big_font = ImageFont.load_default()
                            small_font = ImageFont.load_default()

                        for frame_no in range(total_frames):
                            scene_index = min(
                                len(texts) - 1,
                                frame_no * len(texts) // total_frames
                            )
                            elapsed = frame_no / fps
                            image = Image.new(
                                "RGB",
                                (width, height),
                                palette[scene_index % len(palette)]
                            )
                            draw = ImageDraw.Draw(image)

                            for j in range(12):
                                x = int(
                                    (j * 117 + elapsed * (25 + j))
                                    % (width + 100)
                                ) - 50
                                y = int((j * 71 + (j % 3) * 90) % height)
                                radius = 18 + (j % 4) * 8
                                draw.ellipse(
                                    (
                                        x - radius, y - radius,
                                        x + radius, y + radius
                                    ),
                                    fill=(255, 255, 255)
                                )

                            draw.rounded_rectangle(
                                (45, 390, 675, 880),
                                radius=45,
                                fill=(255, 255, 255)
                            )
                            scene_text = texts[scene_index]
                            bbox = draw.multiline_textbbox(
                                (0, 0),
                                scene_text,
                                font=big_font,
                                align="center"
                            )
                            text_width = bbox[2] - bbox[0]
                            text_height = bbox[3] - bbox[1]
                            draw.multiline_text(
                                (
                                    (width - text_width) // 2,
                                    635 - text_height // 2
                                ),
                                scene_text,
                                font=big_font,
                                fill=(35, 35, 45),
                                align="center"
                            )
                            draw.text(
                                (45, 100),
                                project["title"][:55],
                                font=small_font,
                                fill=(255, 255, 255)
                            )
                            draw.text(
                                (45, 1160),
                                channel + " • Hiburan & Komedi",
                                font=small_font,
                                fill=(255, 255, 255)
                            )
                            writer.append_data(np.asarray(image))
                    finally:
                        writer.close()

                    with open(output_path, "rb") as video_file:
                        video_bytes = video_file.read()

                    st.video(video_bytes)
                    st.download_button(
                        "⬇️ Unduh video MP4",
                        video_bytes,
                        file_name="video-random-lucu.mp4",
                        mime="video/mp4"
                    )
                    st.success("Render selesai. Periksa video sebelum upload.")
                except Exception as exc:
                    st.error("Render gagal: " + str(exc))
                finally:
                    if output_path and os.path.exists(output_path):
                        os.remove(output_path)

with tab5:
    st.subheader("🤖 Produksi video lucu dengan Smart Multi-AI")
    st.caption(
        "Router memilih AI utama dan berpindah otomatis ke AI cadangan jika diperlukan. "
        "Hasilnya menjadi satu proyek untuk diperiksa."
    )
    ai_topic = st.selectbox("Topik AI Agent", TOPICS, key="agent_topic")
    ai_duration = st.selectbox(
        "Durasi video AI", [30, 60, 90, 120, 480, 600, 900], index=2,
        format_func=lambda x: (f"{x // 60} menit" if x >= 60 else f"{x} detik"), key="agent_duration"
    )
    ai_age = st.selectbox(
        "Target penonton AI",
        ["Remaja dan dewasa (13+)", "Dewasa (18+)", "Penonton umum"],
        key="agent_age"
    )
    if st.button(
        "🚀 Jalankan seluruh AI Agent",
        type="primary",
        use_container_width=True,
    ):
        try:
            with st.spinner(
                "Smart AI Router sedang memilih penyedia dan membuat konten..."
            ):
                ai_project = run_youtube_multi_agent(
                    ai_topic, channel, style, ai_duration, ai_age
                )
            st.session_state.projects.insert(0, ai_project)
            st.success(
                f"Konten selesai menggunakan {ai_project.get('ai_provider', 'AI')}. Proyek ditambahkan ke Approval & Proyek."
            )
            st.rerun()
        except Exception as exc:
            st.error("AI Agent gagal: " + str(exc))

    with st.expander("Status konfigurasi API"):
        ai_cfg = get_ai_config()
        st.write({
            "Claude (DataByte) tersedia": bool(ai_cfg["claude_api_key"]),
            "Gemini tersedia": bool(ai_cfg["gemini_api_key"]),
            "OpenRouter tersedia": bool(ai_cfg["openrouter_api_key"]),
            "Urutan utama": "Claude (DataByte) → Gemini → OpenRouter",
        })



with tab6:
    st.subheader("✂️ AI Shorts Clipper")
    st.caption("Unggah video yang kamu miliki atau sudah mendapat izin tertulis untuk dipotong dan dipublikasikan. AI memilih momen terbaik; FFmpeg membuat klip vertikal.")
    rights_ok = st.checkbox("Saya memiliki hak atau izin yang mengizinkan video ini dipotong dan dipublikasikan.")
    source_video = st.file_uploader(
        "Unggah video sumber (MP4, MOV, atau WEBM)",
        type=["mp4", "mov", "webm"],
        key="shorts_source_video"
    )
    max_clips = st.selectbox("Maksimal jumlah klip", [1, 2, 3, 4, 5], index=2)
    st.info("Hasil awal berupa MP4 vertikal 9:16 dan file subtitle SRT terpisah. Periksa subtitle dan framing sebelum upload.")
    if st.button("🔎 Analisis & buat Shorts otomatis", type="primary", use_container_width=True):
        if not rights_ok:
            st.error("Konfirmasi hak penggunaan video diperlukan sebelum memproses.")
        elif source_video is None:
            st.error("Unggah file video sumber terlebih dahulu.")
        else:
            gemini_key = get_ai_config().get("gemini_api_key", "")
            if not gemini_key:
                st.error("API key Gemini belum tersedia di pengaturan AI.")
            else:
                source_path = None
                zip_path = None
                try:
                    suffix = os.path.splitext(source_video.name)[1].lower() or ".mp4"
                    mime_type = source_video.type or ("video/mp4" if suffix == ".mp4" else "video/quicktime")
                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_source:
                        temp_source.write(source_video.getbuffer())
                        source_path = temp_source.name
                    with st.spinner("Gemini sedang menonton dan menganalisis video. Durasi proses bergantung pada ukuran video..."):
                        clips, gemini_file_name = analyze_video_for_shorts(
                            source_path, mime_type, gemini_key, max_clips
                        )
                    valid_clips = []
                    video_duration = None
                    for clip in clips[:max_clips]:
                        try:
                            start = float(clip.get("start_seconds"))
                            end = float(clip.get("end_seconds"))
                            if start >= 0 and 30 <= end-start <= 60:
                                valid_clips.append(clip)
                        except (TypeError, ValueError):
                            continue
                    if not valid_clips:
                        raise RuntimeError("AI belum menemukan klip 30–60 detik yang valid. Coba video lain atau kurangi jumlah klip.")
                    with st.spinner("FFmpeg sedang memotong dan mengubah video ke format Shorts..."):
                        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as temp_zip:
                            zip_path = temp_zip.name
                        manifest = create_shorts_package(source_path, valid_clips, zip_path)
                    st.success(f"Berhasil membuat {len(manifest)} klip. Tinjau setiap klip sebelum dipublikasikan.")
                    for item in manifest:
                        st.markdown(f"**{item['title']}** · {item['start']:.1f}–{item['end']:.1f} detik")
                        st.caption(item["reason"])
                    with open(zip_path, "rb") as package:
                        st.download_button(
                            "⬇️ Unduh semua Shorts + subtitle",
                            package.read(),
                            file_name="video-random-lucu-shorts.zip",
                            mime="application/zip",
                            use_container_width=True
                        )
                except Exception as exc:
                    st.error("Pembuatan Shorts gagal: " + str(exc))
                finally:
                    for temp_path in (source_path, zip_path):
                        if temp_path and os.path.exists(temp_path):
                            os.remove(temp_path)


with tab4:
    st.subheader("Panduan dan batasan")
    st.markdown("""
**Alur kerja**
1. Buat video lucu atau misteri di Generator Harian.
2. Periksa dan setujui konten.
3. Render video MP4.
4. Hubungkan akun Google pada bagian Upload YouTube di bawah.
5. Upload video atau jadwalkan publikasi.

**Catatan**
- Proyek masih tersimpan di sesi browser. Unduh cadangan JSON secara berkala.
- Tab AI Multi-Agent menggunakan urutan Claude (DataByte) → Gemini → OpenRouter. OpenAI API tidak diperlukan.
- Renderer otomatis memakai ilustrasi horor 2D dan gerakan kamera halus, disertai narasi TTS. Ini belum merupakan animasi karakter 2D frame-by-frame.
- AI Agent membuat naskah dan storyboard; ilustrasi adegan dibuat saat proses render.
- Untuk video lucu Jurnal Serem, pastikan setelan audiens YouTube sesuai dengan target penonton dan isi video.
""")


# ============================================================
# KONEKSI OAUTH DAN UPLOAD YOUTUBE
# ============================================================
st.divider()
st.header("📺 Upload dan Jadwalkan YouTube")


try:
    client_config, client_secret, redirect_uri = get_youtube_config()

    # Callback diproses sebelum tombol login dan UI upload
    process_oauth_callback(
        client_config,
        client_secret,
        redirect_uri
    )

    youtube = get_youtube_service()

except Exception as exc:
    st.error(
        f"Gagal memuat koneksi YouTube: {str(exc)}"
    )
    youtube = None


if youtube is None:
    st.info("Akun YouTube belum terhubung pada sesi browser ini.")

    if st.button(
        "🔐 Hubungkan Google",
        type="primary",
        use_container_width=True
    ):
        oauth_state = make_oauth_state(client_secret)

        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            state=oauth_state,
            redirect_uri=redirect_uri,
            autogenerate_code_verifier=False
        )

        authorization_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true"
        )

        st.link_button(
            "Lanjutkan ke halaman izin Google",
            authorization_url,
            use_container_width=True
        )

else:
    st.success("YouTube sudah terhubung pada sesi ini.")

    if st.button("Putuskan koneksi pada sesi ini"):
        st.session_state.pop("yt_credentials", None)
        st.session_state["yt_connected"] = False
        st.rerun()

    video_file = st.file_uploader(
        "Pilih video MP4 untuk diupload",
        type=["mp4"],
        key="yt_video_file"    )

    video_title = st.text_input(
        "Judul video",
        key="yt_video_title"
    )

    video_description = st.text_area(
        "Deskripsi video",
        key="yt_video_description"
    )

    publish_mode = st.radio(
        "Jenis publikasi",
        ["Upload biasa", "Jadwalkan publikasi"],
        horizontal=True
    )

    privacy = st.selectbox(
        "Privasi untuk upload biasa",
        ["private", "unlisted", "public"]
    )



    publish_at = None

    if publish_mode == "Jadwalkan publikasi":
        st.info(
            "Jadwal menggunakan zona waktu WIB. Video akan diunggah "
            "sebagai Private dan dipublikasikan otomatis pada waktunya."
        )

        publish_date = st.date_input(
            "Tanggal tayang",
            value=date.today(),
            min_value=date.today()
        )

        publish_time = st.time_input(
            "Jam tayang WIB",
            value=datetime.strptime("09:00", "%H:%M").time()
        )

        jakarta = ZoneInfo("Asia/Jakarta")

        scheduled_local = datetime.combine(
            publish_date,
            publish_time
        ).replace(tzinfo=jakarta)

        now_local = datetime.now(jakarta)

        if scheduled_local <= now_local:
            st.warning("Pilih tanggal dan jam yang masih akan datang.")
        else:
            publish_at = (
                scheduled_local
                .astimezone(timezone.utc)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z")
            )

    upload_clicked = st.button(
        "🚀 Upload ke YouTube",
        type="primary",
        use_container_width=True
    )

    if upload_clicked:
        if video_file is None or not video_title.strip():
            st.warning("Pilih video MP4 dan isi judul terlebih dahulu.")

        elif (
            publish_mode == "Jadwalkan publikasi"
            and publish_at is None
        ):
            st.error("Jadwal belum valid. Pilih waktu di masa depan.")

        else:
            temp_path = None

            try:
                with tempfile.NamedTemporaryFile(
                    delete=False,
                    suffix=".mp4"
                ) as temp_video:
                    temp_video.write(video_file.getvalue())
                    temp_path = temp_video.name

                status = {
                    "privacyStatus": (
                        "private"
                        if publish_mode == "Jadwalkan publikasi"
                        else privacy
                    )
                }

                if publish_mode == "Jadwalkan publikasi":
                    status["publishAt"] = publish_at

                upload_request = youtube.videos().insert(
                    part="snippet,status",
                    body={
                        "snippet": {
                            "title": video_title.strip(),
                            "description": video_description,
                            "categoryId": "22"
                        },
                        "status": status
                    },
                    media_body=MediaFileUpload(
                        temp_path,
                        mimetype="video/mp4",
                        resumable=True
                    )
                )

                with st.spinner("Mengunggah video ke YouTube..."):
                    result = upload_request.execute()

                video_id = result.get("id")

                st.success("Video berhasil diunggah ke YouTube.")

                st.markdown(
                    f"[Buka video di YouTube]"
                    f"(https://www.youtube.com/watch?v={video_id})"
                )

                if publish_mode == "Jadwalkan publikasi":
                    st.write(
                        "Jadwal tayang WIB:",
                        scheduled_local.strftime("%d-%m-%Y %H:%M")
                    )

            except Exception as exc:
                st.error("Upload gagal: " + str(exc))
                st.caption(
                    "Pastikan YouTube Data API v3 aktif di project Google "
                    "Cloud yang sama dengan OAuth Client."
                )

            finally:
                if temp_path and os.path.exists(temp_path):
                    os.remove(temp_path)

st.divider()
st.caption(
    "YouTube AutoPilot AI • Prototipe • Periksa konten dan izin sebelum publikasi."
)
