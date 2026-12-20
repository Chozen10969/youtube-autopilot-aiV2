import os
import json
import math
import hmac
import hashlib
import secrets

from datetime import date, datetime, timezone, timedelta
import tempfile
import asyncio
import subprocess
import wave
import imageio_ffmpeg
import edge_tts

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
from supabase import create_client

# ============================================================
# KONFIGURASI DASAR
# ============================================================
st.set_page_config(
    page_title="YouTube AutoPilot AI",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 YouTube AutoPilot AI")
st.caption(
    "Generator konten, approval, render MP4, dan upload/jadwal YouTube."
)

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

REDIRECT_URI_EXPECTED = (
    "https://youtube-autopilot-aiv2-bohwtccwgfdksftfcjvwfz.streamlit.app/"
)


# ============================================================
# DATABASE SUPABASE UNTUK OAUTH
# ============================================================

@st.cache_resource
def get_oauth_database():
    return create_client(
        st.secrets["supabase"]["url"],
        st.secrets["supabase"]["service_role_key"]
    )


def save_oauth_transaction(state, verifier):
    if not state or not verifier:
        raise RuntimeError(
            "OAuth State atau PKCE Code Verifier kosong."
        )

    db = get_oauth_database()

    expired_before = (
        datetime.now(timezone.utc) - timedelta(minutes=10)
    ).isoformat()

    db.table("youtube_oauth_states").delete().lt(
        "created_at", expired_before
    ).execute()

    db.table("youtube_oauth_states").insert({
        "state": state,
        "code_verifier": verifier
    }).execute()

def take_oauth_transaction(state):
    if not state:
        return None

    db = get_oauth_database()

    expired_before = (
        datetime.now(timezone.utc) - timedelta(minutes=10)
    ).isoformat()

    result = (
        db.table("youtube_oauth_states")
        .select("code_verifier")
        .eq("state", state)
        .gte("created_at", expired_before)
        .limit(1)
        .execute()
    )

    db.table("youtube_oauth_states").delete().eq(
        "state", state
    ).execute()

    if not result.data:
        return None

    return result.data[0]["code_verifier"] 

# ============================================================
# FUNGSI OAUTH
# ============================================================
# Fungsi untuk membaca konfigurasi OAuth dari Streamlit Secrets.

def get_youtube_config():
    required = ("client_id", "client_secret", "redirect_uri")

    if "youtube" not in st.secrets:
        raise RuntimeError(
            "Bagian [youtube] belum ada di Streamlit Secrets."
        )

    cfg = st.secrets["youtube"]

    missing = [key for key in required if not cfg.get(key)]
    if missing:
        raise RuntimeError(
            "Streamlit Secrets belum lengkap: " + ", ".join(missing)
        )

    redirect_uri = str(cfg["redirect_uri"]).strip()

    if redirect_uri != REDIRECT_URI_EXPECTED:
        st.warning(
            "Redirect URI di Secrets berbeda dari alamat aplikasi "
            "yang diharapkan. Pastikan sama persis dengan URI "
            "yang didaftarkan di Google Cloud."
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

    if not returned_state:
        st.error(
            "OAuth State tidak diterima dari Google. Silakan login ulang."
        )
        st.query_params.clear()
        return

    try:
        code_verifier = take_oauth_transaction(
            str(returned_state)
        )

        if not code_verifier:
            st.error(
                "OAuth State tidak ditemukan di Supabase atau sudah "
                "kedaluwarsa. Silakan mulai login Google kembali."
            )
            st.query_params.clear()
            return

        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            state=str(returned_state),
            redirect_uri=redirect_uri,
            autogenerate_code_verifier=False
        )

        flow.code_verifier = code_verifier

        flow.fetch_token(code=str(code))

        credentials = flow.credentials

        if not credentials.valid:
            raise RuntimeError(
                "Google belum memberikan kredensial yang valid."
            )

        st.session_state["yt_credentials"] = (
            credentials.to_json()
        )
        st.session_state["yt_connected"] = True

        st.query_params.clear()

        st.success("Login Google berhasil!")

        st.rerun()

    except Exception as exc:
        st.error(
            "Gagal menyelesaikan login Google: " + str(exc)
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
# MESIN SUARA AI DAN MUSIK LATAR
# ============================================================

async def generate_ai_voice(text, output_path):
    communicate = edge_tts.Communicate(
        text=text,
        voice="id-ID-GadisNeural",
        rate="+12%",
        pitch="+18%"
    )

    await communicate.save(output_path)


def create_background_music(output_path, duration):
    sample_rate = 44100
    total_samples = int(sample_rate * duration)

    melody = [
        523.25, 587.33, 659.25, 783.99,
        659.25, 587.33, 523.25, 659.25
    ]

    with wave.open(output_path, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)

        for start in range(0, total_samples, 2048):
            count = min(2048, total_samples - start)
            samples = np.zeros(count, dtype=np.float32)

            for i in range(count):
                position = start + i
                current_time = position / sample_rate

                note_index = int(current_time * 2) % len(melody)
                frequency = melody[note_index]

                envelope = min(
                    1.0,
                    current_time * 2,
                    (duration - current_time) * 2
                )

                samples[i] = (
                    0.12
                    * envelope
                    * np.sin(2 * np.pi * frequency * current_time)
                )

            pcm = np.int16(
                np.clip(samples, -1, 1) * 32767
            )

            audio.writeframes(pcm.tobytes())


def combine_video_audio(video_path, voice_path, music_path, output_path):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    command = [
        ffmpeg,
        "-y",
        "-i", video_path,
        "-i", voice_path,
        "-i", music_path,
        "-filter_complex",
        "[1:a]volume=1.0[voice];"
        "[2:a]volume=0.12[music];"
        "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[audio]",
        "-map", "0:v:0",
        "-map", "[audio]",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        output_path
    ]

    subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True
    )

# ============================================================
# DATA PROYEK DAN GENERATOR
# ============================================================
if "projects" not in st.session_state:
    st.session_state.projects = []

TOPICS = [
    "Berhitung 1–10", "Warna", "Hewan", "Bentuk",
    "Alfabet", "Kebiasaan baik", "Kebersihan"
]


def make_content(topic, channel, style, duration, age, idx=0):
    titles = {
        "Berhitung 1–10": "Ayo Berhitung 1 sampai 10!",
        "Warna": "Belajar Mengenal Warna",
        "Hewan": "Mengenal Hewan yang Lucu",
        "Bentuk": "Ayo Kenali Bentuk Geometri",
        "Alfabet": "Bernyanyi Mengenal Alfabet",
        "Kebiasaan baik": "Ayo Belajar Kebiasaan Baik",
        "Kebersihan": "Ayo Jaga Kebersihan"
    }
    examples = {
        "Berhitung 1–10": [f"Angka {i}, ayo sebut bersama!" for i in range(1, 11)],
        "Warna": [
            "Merah seperti apel", "Kuning seperti matahari",
            "Biru seperti langit", "Hijau seperti daun",
            "Ungu seperti bunga"
        ],
        "Hewan": [
            "Kucing berkata meong", "Anjing berkata guk-guk",
            "Sapi berkata moo", "Bebek berkata kwek-kwek",
            "Burung bernyanyi cip-cip"
        ],
        "Bentuk": [
            "Lingkaran seperti roda", "Persegi punya empat sisi sama",
            "Segitiga punya tiga sisi",
            "Persegi panjang seperti buku"
        ],
        "Alfabet": [
            "A, B, C, ayo bernyanyi", "D, E, F, belajar lagi",
            "G, H, I, pintar setiap hari", "J, K, L, hore!"
        ],
        "Kebiasaan baik": [
            "Ucapkan tolong saat meminta", "Ucapkan terima kasih",
            "Berbagi dengan teman", "Minta maaf jika bersalah"
        ],
        "Kebersihan": [
            "Cuci tangan dengan sabun", "Buang sampah di tempatnya",
            "Sikat gigi pagi dan malam", "Mandi agar tubuh bersih"
        ]
    }
    lyrics = {
        "Berhitung 1–10": (
            "Satu, dua, tiga, mari berhitung bersama! Empat, lima, enam, "
            "kita belajar dengan riang! Tujuh, delapan, sembilan, sepuluh! "
            "Hore, kita berhasil!"
        ),
        "Warna": "Merah, kuning, biru, hijau, warna indah di sekitarku!",
        "Hewan": "Ayo kenali hewan, suara mereka menyenangkan!",
        "Bentuk": "Lingkaran, persegi, segitiga, bentuk di sekitar kita!",
        "Alfabet": "A B C D E F G, ayo belajar alfabet lagi!",
        "Kebiasaan baik": "Tolong, maaf, terima kasih, kata baik setiap hari!",
        "Kebersihan": "Bersih, sehat, hati gembira, jaga kebersihan bersama!"
    }

    lines = examples[topic]
    title = titles[topic] if idx == 0 else titles[topic] + " Bersama!"
    intro = (
        f"Halo teman-teman! Selamat datang di {channel}. "
        f"Hari ini kita belajar {topic.lower()}. Yuk, mulai!"
    )
    outro = "Hebat sekali! Terima kasih sudah belajar bersama. Sampai jumpa!"
    lyric = lyrics[topic]
    script = (
        intro + "\n\n" + "\n".join(lines)
        + "\n\nLagu:\n" + lyric + "\n\n" + outro
    )
    scene_count = max(3, min(8, math.ceil(duration / 15)))
    storyboard = []
    for i in range(scene_count):
        storyboard.append({
            "adegan": i + 1,
            "visual": (
                f"Karakter orisinal ramah, latar {style}, "
                f"objek edukasi: {topic.lower()}"
            ),
            "narasi": lines[i % len(lines)],
            "durasi_detik": max(3, duration // scene_count)
        })

    return {
        "title": title,
        "description": (
            f"{title} — video edukasi anak tentang {topic.lower()}. "
            f"Belajar sambil bermain bersama {channel}."
        ),
        "tags": "#LaguAnak #BelajarAnak #EdukasiAnak #AnimasiAnak",
        "topic": topic,
        "duration": duration,
        "age": age,
        "style": style,
        "script": script,
        "lyric": lyric,
        "storyboard": storyboard,
        "status": "Menunggu persetujuan",
        "approved": False,
        "created": date.today().isoformat()
    }


# ============================================================
# ANTARMUKA PRODUKSI KONTEN
# ============================================================
with st.sidebar:
    st.header("Pengaturan channel")
    channel = st.text_input("Nama channel", "Dunia Ceria Anak")
    style = st.selectbox(
        "Konsep visual",
        [
            "Konsep animasi 3D ceria",
            "Kartun warna-warni",
            "Edukatif sederhana"
        ]
    )
    st.caption(
        "Gunakan karakter dan musik orisinal. Hindari meniru karakter, "
        "lagu, atau merek terkenal."
    )

tab1, tab2, tab3, tab4 = st.tabs([
    "🗓️ Generator Harian",
    "📋 Approval & Proyek",
    "🎞️ Render MP4",
    "📖 Panduan"
])

with tab1:
    st.subheader("Rencana produksi harian")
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
            "Usia penonton",
            ["2–4 tahun", "4–6 tahun", "6–8 tahun"]
        )

    chosen = st.multiselect(
        "Pilih tema",
        TOPICS,
        default=TOPICS[:target]
    )

    if st.button(
        "✨ Buat rencana konten",
        type="primary",
        use_container_width=True
    ):
        if not chosen:
            st.error("Pilih minimal satu tema.")
        else:
            for index, topic in enumerate(chosen[:target]):
                st.session_state.projects.insert(
                    0,
                    make_content(
                        topic, channel, style, duration, age, index
                    )
                )
            st.success("Konsep konten berhasil dibuat.")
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
                st.write("**Lirik konsep (belum berupa audio):**", project["lyric"])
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

with tab3:
    st.subheader("Render video MP4 sederhana")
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
                "Video berupa slide animasi teks dan bentuk bergerak. "
                "Belum termasuk karakter 3D, suara, atau musik."
            )
            
            if st.button("🎬 Render MP4", type="primary"):
                output_path = None
                voice_path = None
                music_path = None
                final_video_path = None

                try:
                    width, height, fps = 1280, 720, 12
                    total_frames = min(
                        900, project["duration"] * fps
                    )

                    texts = [
                        scene["narasi"]
                        for scene in project["storyboard"]
                    ]

                    palette = [
                        (37, 99, 160),
                        (220, 135, 55),
                        (55, 145, 115),
                        (125, 90, 170),
                        (200, 95, 125)
                    ]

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

                                y = int(
                                    (j * 71 + (j % 3) * 90) % height
                                )

                                radius = 18 + (j % 4) * 8

                                draw.ellipse(
                                    (
                                        x - radius, y - radius,
                                        x + radius, y + radius
                                    ),
                                    fill=(255, 255, 255)
                                )

                            draw.rounded_rectangle(
                                (90, 190, 1190, 520),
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
                                    350 - text_height // 2
                                ),
                                scene_text,
                                font=big_font,
                                fill=(30, 45, 70),
                                align="center"
                            )

                            draw.text(
                                (90, 75),
                                project["title"][:55],
                                font=small_font,
                                fill=(255, 255, 255)
                            )

                            draw.text(
                                (90, 630),
                                channel + " • Belajar sambil bermain",
                                font=small_font,
                                fill=(255, 255, 255)
                            )

                            writer.append_data(np.asarray(image))

                    finally:
                        writer.close()

                    # Membuat file sementara untuk audio
                    voice_file = tempfile.NamedTemporaryFile(
                        delete=False, suffix=".mp3"
                    )
                    voice_path = voice_file.name
                    voice_file.close()

                    music_file = tempfile.NamedTemporaryFile(
                        delete=False, suffix=".wav"
                    )
                    music_path = music_file.name
                    music_file.close()

                    final_file = tempfile.NamedTemporaryFile(
                        delete=False, suffix=".mp4"
                    )
                    final_video_path = final_file.name
                    final_file.close()

                    # Gunakan narasi dari storyboard
                    narration = " ".join(texts)

                    with st.spinner("Membuat suara narator AI..."):
                        asyncio.run(
                            generate_ai_voice(narration, voice_path)
                        )

                    with st.spinner("Membuat musik latar..."):
                        create_background_music(
                            music_path,
                            project["duration"]
                        )

                    with st.spinner("Menggabungkan suara dan video..."):
                        combine_video_audio(
                            output_path,
                            voice_path,
                            music_path,
                            final_video_path
                        )

                    with open(final_video_path, "rb") as video_file:

with tab3:
    st.subheader("Render video MP4 dengan suara AI")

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
                "Proyek belum disetujui. "
                "Setujui terlebih dahulu di tab Approval & Proyek."
            )

        else:
            st.caption(
                "Video dilengkapi slide animasi, "
                "narasi suara AI bahasa Indonesia, dan musik latar."
            )

            if st.button("🎬 Render MP4", type="primary"):

                output_path = None
                voice_path = None
                music_path = None
                final_video_path = None

                try:
                    width, height, fps = 1280, 720, 12

                    total_frames = min(
                        900,
                        project["duration"] * fps
                    )

                    texts = [
                        scene["narasi"]
                        for scene in project["storyboard"]
                    ]

                    if not texts:
                        raise ValueError(
                            "Storyboard belum memiliki narasi."
                        )

                    palette = [
                        (37, 99, 160),
                        (220, 135, 55),
                        (55, 145, 115),
                        (125, 90, 170),
                        (200, 95, 125)
                    ]

                    # Membuat file video sementara
                    output = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".mp4"
                    )

                    output_path = output.name
                    output.close()

                    # Membuat video tanpa audio terlebih dahulu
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
                                "DejaVuSans-Bold.ttf",
                                58
                            )

                            small_font = ImageFont.truetype(
                                "DejaVuSans.ttf",
                                30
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
                                palette[
                                    scene_index % len(palette)
                                ]
                            )

                            draw = ImageDraw.Draw(image)

                            # Animasi lingkaran
                            for j in range(12):
                                x = int(
                                    (
                                        j * 117
                                        + elapsed * (25 + j)
                                    ) % (width + 100)
                                ) - 50

                                y = int(
                                    (j * 71 + (j % 3) * 90)
                                    % height
                                )

                                radius = 18 + (j % 4) * 8

                                draw.ellipse(
                                    (
                                        x - radius,
                                        y - radius,
                                        x + radius,
                                        y + radius
                                    ),
                                    fill=(255, 255, 255)
                                )

                            # Kotak teks
                            draw.rounded_rectangle(
                                (90, 190, 1190, 520),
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
                                    350 - text_height // 2
                                ),
                                scene_text,
                                font=big_font,
                                fill=(30, 45, 70),
                                align="center"
                            )

                            draw.text(
                                (90, 75),
                                project["title"][:55],
                                font=small_font,
                                fill=(255, 255, 255)
                            )

                            draw.text(
                                (90, 630),
                                channel + " • Belajar sambil bermain",
                                font=small_font,
                                fill=(255, 255, 255)
                            )

                            writer.append_data(
                                np.asarray(image)
                            )

                    finally:
                        writer.close()

                    # Membuat file audio sementara
                    voice_file = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".mp3"
                    )
                    voice_path = voice_file.name
                    voice_file.close()

                    music_file = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".wav"
                    )
                    music_path = music_file.name
                    music_file.close()

                    final_file = tempfile.NamedTemporaryFile(
                        delete=False,
                        suffix=".mp4"
                    )
                    final_video_path = final_file.name
                    final_file.close()

                    # Mengambil narasi dari storyboard
                    narration = " ".join(texts)

                    # Membuat suara AI
                    with st.spinner(
                        "Membuat suara narator AI..."
                    ):
                        asyncio.run(
                            generate_ai_voice(
                                narration,
                                voice_path
                            )
                        )

                    # Membuat musik latar
                    with st.spinner(
                        "Membuat musik latar..."
                    ):
                        create_background_music(
                            music_path,
                            project["duration"]
                        )

                    # Menggabungkan video dan audio
                    with st.spinner(
                        "Menggabungkan suara dan video..."
                    ):
                        combine_video_audio(
                            output_path,
                            voice_path,
                            music_path,
                            final_video_path
                        )

                    # Membaca hasil akhir
                    with open(
                        final_video_path,
                        "rb"
                    ) as video_file:
                        video_bytes = video_file.read()

                    st.video(video_bytes)

                    st.download_button(
                        "⬇️ Unduh video MP4 bersuara",
                        video_bytes,
                        file_name="video-anak-bersuara.mp4",
                        mime="video/mp4"
                    )

                    st.success(
                        "Render video dengan suara berhasil!"
                    )

                except Exception as exc:
                    st.error(
                        "Render gagal: " + str(exc)
                    )

                finally:
                    # Menghapus semua file sementara
                    for temp_file in [
                        voice_path,
                        music_path,
                        final_video_path,
                        output_path
                    ]:
                        if (
                            temp_file
                            and os.path.exists(temp_file)
                        ):
                            os.remove(temp_file)


with tab4:
    st.subheader("Panduan dan batasan")
    st.markdown("""
**Alur kerja**
1. Buat konsep konten di Generator Harian.
2. Periksa dan setujui konten.
3. Render video MP4.
4. Hubungkan akun Google pada bagian Upload YouTube di bawah.
5. Upload video atau jadwalkan publikasi.

**Catatan**
- Proyek masih tersimpan di sesi browser. Unduh cadangan JSON secara berkala.
- Generator naskah memakai template lokal.
- Render MP4 berupa slide sederhana, bukan animasi 3D atau audio.
- Tandai video sebagai “Dibuat untuk Anak-anak” jika memang ditujukan untuk anak.
""")


# ============================================================
# KONEKSI OAUTH DAN UPLOAD YOUTUBE
# ============================================================
st.divider()
st.header("📺 Upload dan Jadwalkan YouTube")

try:
    client_config, client_secret, redirect_uri = get_youtube_config()

    # Proses callback Google
    process_oauth_callback(
        client_config,
        client_secret,
        redirect_uri
    )

    # Periksa koneksi YouTube
    youtube = get_youtube_service()
    
    if youtube is None:
        st.info("Akun YouTube belum terhubung pada sesi browser ini.")

        if st.button(
            "🔐 Hubungkan Google",
            type="primary",
            use_container_width=True
        ):
            try:
                flow = Flow.from_client_config(
                    client_config,
                    scopes=SCOPES,
                    redirect_uri=redirect_uri,
                    autogenerate_code_verifier=True
                )

                authorization_url, oauth_state = (
                    flow.authorization_url(
                        access_type="offline",
                        prompt="consent",
                        include_granted_scopes="true"
                    )
                )

                # Simpan State dan PKCE Verifier ke Supabase
                save_oauth_transaction(
                    oauth_state,
                    flow.code_verifier
                )

                st.link_button(
                    "Lanjutkan ke halaman izin Google",
                    authorization_url,
                    use_container_width=True
                )

            except Exception as exc:
                st.error(
                    "Tidak dapat memulai login Google: " + str(exc)
                )
    
    else:
        st.success("YouTube sudah terhubung pada sesi ini.")

        if st.button("Putuskan koneksi pada sesi ini"):
            st.session_state.pop("yt_credentials", None)
            st.session_state["yt_connected"] = False
            st.rerun()

        # Formulir upload
        video_file = st.file_uploader(
            "Pilih video MP4 untuk diupload",
            type=["mp4"],
            key="yt_video_file"
        )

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


        # Tombol upload
        upload_clicked = st.button(
            "🚀 Upload ke YouTube",
            type="primary",
            use_container_width=True
        )

        if upload_clicked:
            if video_file is None or not video_title.strip():
                st.warning(
                    "Pilih video MP4 dan isi judul terlebih dahulu."
                )

            elif (
                publish_mode == "Jadwalkan publikasi"
                and publish_at is None
            ):
                st.error(
                    "Jadwal belum valid. Pilih waktu di masa depan."
                )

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

except Exception as exc:
    st.error("Konfigurasi YouTube belum siap: " + str(exc))
    st.info(
        "Periksa Streamlit Secrets. Jangan pernah menaruh Client Secret "
        "langsung di dalam app.py."
    )

st.divider()

st.caption(
    "YouTube AutoPilot AI • Prototipe • Periksa konten dan izin sebelum publikasi."
)
