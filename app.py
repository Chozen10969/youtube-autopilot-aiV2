import os
import json
import re
from animasi import render_mp3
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
    page_title="Musik Anak | Studio Lagu dan Animasi",
    page_icon="🎬",
    layout="wide"
)

st.title("🎵 Musik Anak Ceria")
st.caption("Studio produksi lagu anak Bahasa Indonesia · lirik orisinal, vokal AI, musik pengiring, dan video animasi 2D.")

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
# GENERATOR MUSIK ANAK
# ============================================================
import asyncio
import wave
import struct
import edge_tts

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
        key = cfg.get(key_name, "")
        if provider == "claude" and not key:
            key = st.secrets.get("CLAUDE_API_KEY", "")
        result[f"{provider}_api_key"] = str(key).strip()
        result[f"{provider}_model"] = str(cfg.get(model_name, default_model)).strip()
    return result

TOPICS = [
    "Belajar angka 1 sampai 10", "Mengenal warna", "Alfabet dan huruf",
    "Hewan di kebun binatang", "Rajin sikat gigi", "Cuci tangan",
    "Sayang ibu dan ayah", "Bermain bersama teman", "Bangun pagi",
    "Buah dan sayuran", "Alam dan lingkungan", "Kendaraan"
]
VISUAL_STYLES = [
    "Animasi 2D pastel cerah dengan karakter hewan lucu",
    "Kartun 2D edukatif dengan bentuk sederhana dan warna ceria",
    "Dunia fantasi 2D dengan awan, pelangi, bintang, dan karakter orisinal",
    "Animasi 2D taman bermain dengan karakter anak dan hewan orisinal"
]

if "projects" not in st.session_state:
    st.session_state.projects = []

def make_song_project(topic, channel, style, duration, age):
    cfg = get_ai_config()
    env_names = {"claude":"CLAUDE_API_KEY","gemini":"GEMINI_API_KEY","openrouter":"OPENROUTER_API_KEY"}
    model_names = {"claude":"CLAUDE_MODEL","gemini":"GEMINI_MODEL","openrouter":"OPENROUTER_MODEL"}
    for provider in env_names:
        key = cfg[f"{provider}_api_key"]
        if key: os.environ[env_names[provider]] = key
        else: os.environ.pop(env_names[provider], None)
        os.environ[model_names[provider]] = cfg[f"{provider}_model"]

    prompt = f"""
Buat satu paket produksi LAGU ANAK ORISINAL dalam Bahasa Indonesia.
Topik: {topic}
Channel: {channel}
Gaya visual: {style}
Durasi target: {duration} detik
Target usia: {age}

Lagu harus ceria, mudah diingat, aman, edukatif, menggunakan kosakata sederhana,
memiliki bait dan chorus/reff berulang, rima alami, serta pesan positif.
Jangan meniru melodi, lirik, karakter, atau karya yang sudah ada.
Lirik harus bisa dibacakan/diucapkan dengan jelas oleh suara AI.
Buat 4-8 adegan visual animasi 2D yang menggambarkan isi lagu.
Kembalikan SATU objek JSON saja:
{{
 "title":"judul lagu",
 "description":"deskripsi YouTube",
 "tags":"#MusikAnak #LaguAnak",
 "script":"teks lirik lengkap untuk vokal AI",
 "lyric":"lirik lengkap dengan penanda [Bait 1], [Reff], [Bait 2]",
 "storyboard":[
   {{"visual":"deskripsi adegan animasi orisinal dan gerakannya","narasi":"baris lirik yang tampil pada adegan ini","durasi_detik":10}}
 ]
}}
Tidak boleh ada markdown atau teks di luar JSON.
"""
    data, provider, errors = generate_json(
        prompt, task="creative",
        required_keys=("title","script","lyric","storyboard"), timeout=90
    )
    title = str(data.get("title","")).strip()
    lyric = str(data.get("lyric","") or data.get("script","")).strip()
    if not title or not lyric:
        raise ValueError("AI tidak menghasilkan judul atau lirik lagu.")
    scenes = []
    for i, item in enumerate(data.get("storyboard", [])[:12]):
        if isinstance(item, dict):
            scenes.append({
                "adegan": i+1,
                "visual": str(item.get("visual","Animasi 2D ceria dengan karakter hewan orisinal")),
                "narasi": str(item.get("narasi","")),
                "durasi_detik": max(3,int(item.get("durasi_detik",10)))
            })
    if not scenes:
        chunks = [x.strip() for x in lyric.splitlines() if x.strip()]
        scenes = [{"adegan":i+1,"visual":f"{style}; gerakan lembut sesuai lirik","narasi":line,"durasi_detik":max(3,duration//max(1,len(chunks)))} for i,line in enumerate(chunks[:8])]
    return {
        "title":title[:100],
        "description":str(data.get("description",title)),
        "tags":str(data.get("tags","#MusikAnak #LaguAnak #LaguAnakIndonesia")),
        "topic":topic,"duration":duration,"age":age,"style":style,
        "script":str(data.get("script",lyric)),"lyric":lyric,
        "storyboard":scenes,"status":"Menunggu persetujuan",
        "approved":False,"created":date.today().isoformat(),
        "ai_provider":provider,"ai_fallback_errors":errors
    }

async def _save_indonesian_voice(text, path):
    voice = edge_tts.Communicate(text, "id-ID-GadisNeural", rate="+0%", pitch="+2Hz")
    await voice.save(path)

def create_simple_melody(path, duration, bpm=108):
    """Membuat iringan instrumental sintetis sederhana tanpa mengambil audio berhak cipta."""
    sample_rate = 22050
    total = int(sample_rate * duration)
    scale = [261.63,293.66,329.63,392.00,440.00,392.00,329.63,293.66]
    beat = 60.0 / bpm
    audio = np.zeros(total, dtype=np.float32)
    for i in range(int(duration / beat) + 1):
        start = int(i * beat * sample_rate)
        end = min(total, int((i+1) * beat * sample_rate))
        if end <= start: continue
        t = np.arange(end-start, dtype=np.float32) / sample_rate
        freq = scale[i % len(scale)]
        envelope = np.minimum(1.0, t*12) * np.maximum(0.0, 1.0-t/beat)
        tone = (np.sin(2*np.pi*freq*t) + 0.35*np.sin(2*np.pi*freq*2*t)) * envelope
        audio[start:end] += tone.astype(np.float32) * 0.16
    audio = np.clip(audio, -0.9, 0.9)
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(sample_rate)
        wav.writeframes((audio * 32767).astype("<i2").tobytes())

def render_song(project, channel):
    temp_paths = []
    try:
        duration = max(12, min(int(project["duration"]), 120))
        voice_file = tempfile.NamedTemporaryFile(delete=False,suffix=".mp3"); voice_file.close()
        music_file = tempfile.NamedTemporaryFile(delete=False,suffix=".wav"); music_file.close()
        silent_file = tempfile.NamedTemporaryFile(delete=False,suffix=".mp4"); silent_file.close()
        final_file = tempfile.NamedTemporaryFile(delete=False,suffix=".mp4"); final_file.close()
        temp_paths = [voice_file.name,music_file.name,silent_file.name,final_file.name]

        voice_text = project.get("lyric") or project.get("script") or ""
        # Hilangkan label bagian lirik agar TTS tidak membacakannya.
        voice_text = "\n".join(
            line for line in voice_text.splitlines()
            if not (line.strip().startswith("[") and line.strip().endswith("]"))
        ).strip()
        if not voice_text:
            raise ValueError("Lirik kosong setelah label bagian dihapus.")
        asyncio.run(_save_indonesian_voice(voice_text, voice_file.name))
        create_simple_melody(music_file.name, duration)

        width,height,fps = 1280,720,12
        frames = duration * fps
        lines = [x.strip() for x in voice_text.splitlines() if x.strip()]
        if not lines: lines = [project["title"]]
        palette = [(255,226,153),(177,229,255),(255,190,213),(195,242,185),(220,199,255)]
        writer = imageio.get_writer(silent_file.name,fps=fps,codec="libx264",quality=7,macro_block_size=16)
        try:
            try:
                title_font = ImageFont.truetype("DejaVuSans-Bold.ttf",42)
                lyric_font = ImageFont.truetype("DejaVuSans-Bold.ttf",36)
                small_font = ImageFont.truetype("DejaVuSans.ttf",22)
            except Exception:
                title_font=lyric_font=small_font=ImageFont.load_default()
            for frame in range(frames):
                sec = frame / fps
                idx = min(len(lines)-1,int(sec / duration * len(lines)))
                bg = palette[idx % len(palette)]
                img = Image.new("RGB",(width,height),bg)
                draw = ImageDraw.Draw(img)
                # Gerakan dekorasi 2D agar video tidak berupa gambar diam.
                for j in range(18):
                    x = int((j*91 + sec*(22+j%5)*(-1 if j%2 else 1)) % (width+120))-60
                    y = int((j*53 + 90*np.sin(sec*1.4+j)) % height)
                    r = 12 + (j%4)*8
                    draw.ellipse((x-r,y-r,x+r,y+r),fill=(255,255,255))
                bob = int(10*np.sin(sec*3))
                draw.rounded_rectangle((100,190+bob,1180,535+bob),radius=55,fill=(255,255,255))
                title = project["title"][:55]
                draw.text((55,45),title,font=title_font,fill=(65,70,100))
                text = lines[idx][:100]
                box = draw.multiline_textbbox((0,0),text,font=lyric_font,align="center")
                tw,th=box[2]-box[0],box[3]-box[1]
                draw.multiline_text(((width-tw)//2,(height-th)//2+bob),text,font=lyric_font,fill=(55,65,90),align="center")
                draw.text((55,660),channel+" • Musik Anak",font=small_font,fill=(65,70,100))
                writer.append_data(np.asarray(img))
        finally:
            writer.close()

        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        cmd = [ffmpeg,"-y","-i",silent_file.name,"-i",voice_file.name,"-i",music_file.name,
               "-filter_complex","[1:a]volume=1.0[v];[2:a]volume=0.24[m];[v][m]amix=inputs=2:duration=longest:dropout_transition=2[a]",
               "-map","0:v:0","-map","[a]","-t",str(duration),"-c:v","copy","-c:a","aac","-b:a","160k","-movflags","+faststart",final_file.name]
        subprocess.run(cmd,check=True,capture_output=True,text=True)
        with open(final_file.name,"rb") as f: return f.read()
    finally:
        for path in temp_paths:
            if os.path.exists(path): os.remove(path)

# ============================================================
# ANTARMUKA MUSIK ANAK
# ============================================================
with st.sidebar:
    st.header("Pengaturan lagu")
    channel = st.text_input("Nama channel", "Musik Anak Ceria")
    style = st.selectbox("Gaya animasi", VISUAL_STYLES)
    age = st.selectbox("Target usia", ["Balita (2–4 tahun)","Anak-anak (5–8 tahun)","Anak-anak (9–12 tahun)"])
    st.caption("Lagu dan karakter dibuat orisinal. Periksa hasil sebelum dipublikasikan.")

tab1, tab2, tab3, tab4 = st.tabs(["🎼 Buat Lagu","📋 Lirik & Persetujuan","🎬 Render Musik + Animasi","📘 Panduan"])

with tab1:
    st.subheader("Buat lagu anak dengan AI")
    topic = st.selectbox("Tema lagu", TOPICS)
    duration = st.select_slider("Durasi lagu", options=[30,45,60,90,120], value=60, format_func=lambda x:f"{x} detik")
    if st.button("✨ Buat lirik dan konsep lagu",type="primary",use_container_width=True):
        try:
            with st.spinner("AI sedang menulis lagu anak dan storyboard..."):
                project = make_song_project(topic,channel,style,duration,age)
            st.session_state.projects.insert(0,project)
            st.success(f"Lagu berhasil dibuat menggunakan {project.get('ai_provider','AI')}.")
            st.rerun()
        except Exception as exc:
            st.error("Pembuatan lagu gagal: "+str(exc))

with tab2:
    st.subheader("Periksa lirik sebelum render")
    if not st.session_state.projects:
        st.info("Belum ada lagu. Buat lagu terlebih dahulu.")
    else:
        for idx, project in enumerate(st.session_state.projects):
            with st.expander(f"{project['title']} · {project['status']}",expanded=(idx==0)):
                st.write("Tema:",project["topic"],"· Durasi:",project["duration"],"detik")
                edited_title = st.text_input("Judul lagu",project["title"],key=f"song_title_{idx}")
                edited_lyric = st.text_area("Lirik lagu",project["lyric"],height=260,key=f"song_lyric_{idx}")
                edited_description = st.text_area("Deskripsi YouTube",project["description"],height=90,key=f"song_desc_{idx}")
                st.write("Storyboard animasi")
                for scene in project["storyboard"]:
                    st.markdown(f"**Adegan {scene['adegan']}** — {scene['visual']}")
                    if scene["narasi"]: st.caption(scene["narasi"])
                if st.button("Setujui lagu ini",key=f"approve_song_{idx}",type="primary"):
                    project["title"]=edited_title.strip() or project["title"]
                    project["lyric"]=edited_lyric
                    project["script"]=edited_lyric
                    project["description"]=edited_description
                    if not edited_lyric.strip():
                        st.error("Lirik tidak boleh kosong.")
                        st.stop()
                    project["approved"]=True
                    project["status"]="Disetujui"
                    st.success("Lagu disetujui.")
                    st.rerun()

with tab3:
    st.subheader("Render vokal AI, musik pengiring, dan animasi")
    if not st.session_state.projects:
        st.info("Belum ada lagu untuk dirender.")
    else:
        options = [f"{i+1}. {p['title']} — {p['status']}" for i,p in enumerate(st.session_state.projects)]
        selected = st.selectbox("Pilih lagu",range(len(options)),format_func=lambda i:options[i])
        project = st.session_state.projects[selected]
        if not project["approved"]:
            st.warning("Setujui lirik terlebih dahulu pada tab Lirik & Persetujuan.")
        else:
            st.caption("Lirik untuk disalin ke aplikasi pembuat lagu:")
            st.code(project["lyric"], language=None)
            mp3 = st.file_uploader(
                "Unggah lagu MP3 (maksimal 4 menit)", type=["mp3"],
                key=f"mp3_{selected}_{project['title']}")
            if mp3:
                st.audio(mp3)
                st.info("Video memakai lagu Anda dan animasi tiga karakter kartun.")
            else:
                st.info("Tanpa MP3, video memakai suara AI yang membacakan lirik (bukan bernyanyi).")
            if st.button("🎬 Buat video lagu anak",type="primary",use_container_width=True):
                try:
                    with st.spinner("Membuat video 1280×720, bisa beberapa menit..."):
                        if mp3:
                            lines = [x.strip() for x in project["lyric"].splitlines()
                                     if x.strip() and not x.strip().startswith("[")]
                            video_bytes = render_mp3(mp3.getvalue(), lines, project["title"])
                        else:
                            video_bytes = render_song(project,channel)
                    st.video(video_bytes)
                    st.download_button("⬇️ Unduh video MP4",video_bytes,file_name="musik-anak-ceria.mp4",mime="video/mp4",use_container_width=True)
                    st.success("Video selesai. Periksa audio dan visual sebelum upload.")
                except Exception as exc:
                    st.error("Render musik anak gagal: "+str(exc))

with tab4:
    st.subheader("Panduan produksi")
    st.markdown("""
1. Pilih tema dan buat lagu menggunakan AI.
2. Periksa serta edit lirik, judul, dan deskripsi.
3. Setujui lagu sebelum render.
4. Render menghasilkan MP4 landscape 1280×720 pada 12 fps, dengan vokal AI wanita Indonesia, iringan instrumental sintetis sederhana, dan dekorasi animasi 2D bergerak.
5. Unduh MP4, lalu unggah melalui bagian YouTube di bawah.

**Catatan kemampuan:** suara AI saat ini membacakan lirik, bukan menyanyikan melodi secara natural. Musik pengiring adalah melodi sintetis sederhana, bukan rekaman instrumen profesional. Karakter animasi penuh frame-by-frame belum tersedia.
""")


# ============================================================
# KONEKSI OAUTH DAN UPLOAD YOUTUBE
# ============================================================
st.divider()
st.header("📺 Upload dan Jadwalkan YouTube")


client_config = None
client_secret = None
redirect_uri = None
youtube = None
youtube_config_ready = False

try:
    client_config, client_secret, redirect_uri = get_youtube_config()
    youtube_config_ready = True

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

    if not youtube_config_ready:
        st.warning("Lengkapi konfigurasi [youtube] di Streamlit Secrets sebelum menghubungkan akun.")
    elif st.button(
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

    audience_choice = st.selectbox(
        "Apakah video ini memang dibuat khusus untuk anak-anak?",
        ["Ya, dibuat khusus untuk anak-anak", "Tidak, bukan khusus untuk anak-anak"],
        index=0
    )
    reviewed_upload = st.checkbox(
        "Saya sudah menonton dan memeriksa video, audio, judul, deskripsi, serta setelan audiens."
    )

    upload_clicked = st.button(
        "🚀 Upload ke YouTube",
        type="primary",
        use_container_width=True
    )

    if upload_clicked:
        if not reviewed_upload:
            st.warning("Centang persetujuan setelah Anda memeriksa video sebelum upload.")
        elif video_file is None or not video_title.strip():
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
                        "status": {
                            **status,
                            "selfDeclaredMadeForKids": (
                                audience_choice == "Ya, dibuat khusus untuk anak-anak"
                            )
                        }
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