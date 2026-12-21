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
        st.session_state.pop("yt_oauth_code_verifier", None)
        st.error(
            "Google membatalkan proses izin: "
            + str(oauth_error)
        )
        st.query_params.clear()
        return

    if not code:
        return

    if not returned_state or not verify_oauth_state(
        str(returned_state), client_secret
    ):
        st.session_state.pop("yt_oauth_code_verifier", None)
        st.error(
            "Validasi keamanan login gagal. Mulai login baru dari tombol "
            "Hubungkan Google."
        )
        st.query_params.clear()
        return

    code_verifier = st.session_state.pop("yt_oauth_code_verifier", None)
    if not code_verifier:
        st.error(
            "Sesi login Google sudah berakhir. Mulai login baru dari tombol "
            "Hubungkan Google."
        )
        st.query_params.clear()
        return

    try:
        # State bertanda tangan sudah divalidasi sendiri di atas.
        # Tukar authorization code secara langsung agar OAuthlib tidak
        # membandingkan state callback dengan state sesi browser yang hilang.
        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            code_verifier=code_verifier,
            redirect_uri=redirect_uri
        )
        flow.fetch_token(code=str(code))

        st.session_state["yt_credentials"] = flow.credentials.to_json()
        st.session_state["yt_connected"] = True
        st.query_params.clear()
        st.success("Login Google berhasil. Kredensial aktif pada sesi ini.")
        st.rerun()
    except Exception as exc:
        st.query_params.clear()
        st.error("Gagal menyelesaikan login Google: " + str(exc))
        st.caption(
            "Periksa Client ID, Client Secret, jenis OAuth Web application, "
            "Redirect URI, dan status Test users."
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
# AI MULTI-AGENT: OPENAI + GEMINI
# ============================================================
def get_ai_config():
    cfg = st.secrets.get("ai", {})
    return {
        "openai_api_key": str(cfg.get("openai_api_key", "")).strip(),
        "gemini_api_key": str(cfg.get("gemini_api_key", "")).strip(),
        "openai_model": str(cfg.get("openai_model", "gpt-4.1-mini")).strip(),
        "gemini_model": str(cfg.get("gemini_model", "gemini-2.5-flash")).strip(),
    }


def extract_json_object(text):
    text = str(text).strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]
        if text.endswith("```"):
            text = text[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Respons AI tidak berisi objek JSON yang valid.")
    return json.loads(text[start:end + 1])


def call_openai_agent(api_key, model, prompt):
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Kamu adalah AI agent profesional untuk produksi "
                        "YouTube edukasi anak. Hasil harus orisinal, aman, "
                        "sesuai usia, dan berupa JSON valid."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
        },
        timeout=90,
    )
    if not response.ok:
        raise RuntimeError(
            f"OpenAI API ({response.status_code}): "
            + response.text[:700]
        )
    return extract_json_object(
        response.json()["choices"][0]["message"]["content"]
    )


def call_gemini_agent(api_key, model, prompt):
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    response = requests.post(
        url,
        headers={"Content-Type": "application/json"},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json",
            },
        },
        timeout=90,
    )
    if not response.ok:
        raise RuntimeError(
            f"Gemini API ({response.status_code}): "
            + response.text[:700]
        )
    data = response.json()
    candidate = data["candidates"][0]["content"]["parts"][0]["text"]
    return extract_json_object(candidate)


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
        "ai_agents": ["OpenAI", "Google Gemini"],
    }


def run_youtube_multi_agent(topic, channel, style, duration, age):
    cfg = get_ai_config()
    if not cfg["openai_api_key"] or not cfg["gemini_api_key"]:
        raise RuntimeError(
            "Kedua API key wajib diisi pada Streamlit Secrets bagian [ai]."
        )

    prompt = f"""
Buat paket produksi video YouTube edukasi anak berbahasa Indonesia.
Topik: {topic}
Nama channel: {channel}
Gaya visual: {style}
Durasi target: {duration} detik
Usia penonton: {age}

Buat naskah orisinal, ramah anak, faktual untuk materi sederhana, tanpa
klaim berbahaya. Gunakan karakter kartun 3D orisinal, satu karakter utama
yang bergerak pada setiap adegan. Jangan meniru karakter, lagu, merek,
atau karya berhak cipta yang sudah dikenal.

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
Buat 3 sampai 8 adegan. Total durasi mendekati durasi target.
Jangan sertakan markdown atau teks di luar JSON.
"""

    openai_result = call_openai_agent(
        cfg["openai_api_key"], cfg["openai_model"], prompt
    )
    gemini_result = call_gemini_agent(
        cfg["gemini_api_key"], cfg["gemini_model"], prompt
    )

    # Manager menggunakan kedua keluaran: OpenAI menyusun draf akhir,
    # sementara Gemini menjadi pemeriksaan alternatif dan cadangan.
    manager_prompt = f"""
Kamu adalah AI Master Manager. Satukan dua hasil agen berikut menjadi
paket konten final terbaik. Pertahankan fakta yang aman dan sesuai usia,
hapus pengulangan, dan pastikan storyboard konsisten dengan naskah.
Konteks: {topic}; channel {channel}; durasi {duration} detik; usia {age}.
HASIL OPENAI:
{json.dumps(openai_result, ensure_ascii=False)}
HASIL GEMINI:
{json.dumps(gemini_result, ensure_ascii=False)}
Kembalikan hanya JSON dengan kunci title, description, tags, script,
lyric, storyboard. Struktur storyboard: visual, narasi, durasi_detik.
"""
    try:
        final_result = call_openai_agent(
            cfg["openai_api_key"], cfg["openai_model"], manager_prompt
        )
    except Exception:
        # Jika tahap sintesis gagal, hasil OpenAI tetap dapat dipakai;
        # kedua mesin sudah dijalankan dan hasil Gemini tetap diperiksa.
        final_result = openai_result

    return normalize_ai_project(
        final_result, topic, channel, style, duration, age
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

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "🗓️ Generator Harian",
    "📋 Approval & Proyek",
    "🎞️ Render MP4",
    "📖 Panduan",
    "🤖 AI Multi-Agent"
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
                try:
                    width, height, fps = 1280, 720, 12
                    total_frames = min(900, project["duration"] * fps)
                    texts = [
                        scene["narasi"] for scene in project["storyboard"]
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

                    with open(output_path, "rb") as video_file:
                        video_bytes = video_file.read()

                    st.video(video_bytes)
                    st.download_button(
                        "⬇️ Unduh video MP4",
                        video_bytes,
                        file_name="video-anak.mp4",
                        mime="video/mp4"
                    )
                    st.success("Render selesai. Periksa video sebelum upload.")
                except Exception as exc:
                    st.error("Render gagal: " + str(exc))
                finally:
                    if output_path and os.path.exists(output_path):
                        os.remove(output_path)

with tab5:
    st.subheader("🤖 Produksi konten dengan OpenAI + Gemini")
    st.caption(
        "Research/Content/SEO agents menghasilkan dua draf; AI Manager "
        "menyatukan hasil menjadi satu proyek untuk diperiksa."
    )
    ai_topic = st.selectbox("Topik AI Agent", TOPICS, key="agent_topic")
    ai_duration = st.selectbox(
        "Durasi video AI", [30, 60, 90, 120], index=2,
        format_func=lambda x: f"{x} detik", key="agent_duration"
    )
    ai_age = st.selectbox(
        "Usia penonton AI",
        ["2–4 tahun", "4–6 tahun", "6–8 tahun"],
        key="agent_age"
    )
    if st.button(
        "🚀 Jalankan seluruh AI Agent",
        type="primary",
        use_container_width=True,
    ):
        try:
            with st.spinner(
                "OpenAI dan Gemini sedang bekerja; AI Manager menyusun hasil..."
            ):
                ai_project = run_youtube_multi_agent(
                    ai_topic, channel, style, ai_duration, ai_age
                )
            st.session_state.projects.insert(0, ai_project)
            st.success(
                "Kedua mesin AI selesai. Proyek ditambahkan ke Approval & Proyek."
            )
            st.rerun()
        except Exception as exc:
            st.error("AI Agent gagal: " + str(exc))

    with st.expander("Status konfigurasi API"):
        ai_cfg = get_ai_config()
        st.write({
            "OpenAI API key tersedia": bool(ai_cfg["openai_api_key"]),
            "Gemini API key tersedia": bool(ai_cfg["gemini_api_key"]),
            "OpenAI model": ai_cfg["openai_model"],
            "Gemini model": ai_cfg["gemini_model"],
        })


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
- Generator lokal memakai template; tab AI Multi-Agent menggunakan OpenAI dan Gemini.
- Render saat ini masih berupa slide sederhana, belum merender karakter 3D atau audio.
- AI Agent membuat storyboard/deskripsi visual; belum menghasilkan aset animasi 3D secara langsung.
- Tandai video sebagai “Dibuat untuk Anak-anak” jika memang ditujukan untuk anak.
""")


# ============================================================
# KONEKSI OAUTH DAN UPLOAD YOUTUBE
# ============================================================
st.divider()
st.header("📺 Upload dan Jadwalkan YouTube")

try:
    client_config, client_secret, redirect_uri = get_youtube_config()

    # Callback diproses sebelum tombol login dan sebelum UI upload.
    process_oauth_callback(
        client_config,
        client_secret,
        redirect_uri
    )

    youtube = get_youtube_service()

    if youtube is None:
        st.info("Akun YouTube belum terhubung pada sesi browser ini.")
        if st.button(
            "🔐 Hubungkan Google",
            type="primary",
            use_container_width=True
        ):
            oauth_state = make_oauth_state(client_secret)
            code_verifier = secrets.token_urlsafe(64)
            st.session_state["yt_oauth_code_verifier"] = code_verifier
            flow = Flow.from_client_config(
                client_config,
                scopes=SCOPES,
                state=oauth_state,
                code_verifier=code_verifier,
                redirect_uri=redirect_uri
            )
            authorization_url, _ = flow.authorization_url(
                access_type="offline",
                prompt="consent",
                include_granted_scopes="true"
            )
            # Buka URL otorisasi melalui link yang bisa ditekan.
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
