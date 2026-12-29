import os
import json
import hmac
import hashlib
import secrets
import tempfile
import subprocess
import asyncio
import textwrap
from pathlib import Path
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st
import edge_tts
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from youtube_token_store import save_refresh_token
from multi_ai_router import generate_json

st.set_page_config(page_title="Minecraft AutoPilot Studio", page_icon="⛏️", layout="wide")
st.title("⛏️ Minecraft AutoPilot Studio")
st.caption("Studio cerita Minecraft: AI storyboard, gameplay, narasi Indonesia, subtitle, MP4, dan publikasi YouTube.")

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
REDIRECT_URI_EXPECTED = "https://youtube-autopilot-aiv2-bohwtccwgfdksftfcjvwfz.streamlit.app/"
os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "0"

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

# ============================================================
# GENERATOR CERITA MINECRAFT
# ============================================================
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
    "Petualangan hari pertama di dunia Minecraft",
    "Mencari kayu dan membuat rumah pertama",
    "Bertahan hidup saat malam pertama",
    "Menjelajahi gua dan mencari besi",
    "Mencari desa dan bertemu villager",
    "Membangun markas rahasia",
    "Petualangan di Nether",
    "Mencari harta karun dan menjelajahi lautan",
    "Melawan monster dan menyelamatkan desa",
    "Tantangan 100 hari survival"
]
STYLES = [
    "Minecraft survival gameplay sinematik, aksi cepat dan lucu",
    "Petualangan survival yang menegangkan tetapi ramah keluarga",
    "Minecraft cinematic dengan eksplorasi, build, dan kejutan",
    "Komedi Minecraft dengan kejadian tak terduga"
]

if "mc_projects" not in st.session_state:
    st.session_state.mc_projects = []

def make_minecraft_project(topic, channel, style, duration, tone):
    cfg = get_ai_config()
    env_names = {"claude":"CLAUDE_API_KEY", "gemini":"GEMINI_API_KEY", "openrouter":"OPENROUTER_API_KEY"}
    model_names = {"claude":"CLAUDE_MODEL", "gemini":"GEMINI_MODEL", "openrouter":"OPENROUTER_MODEL"}
    for provider in env_names:
        key = cfg[f"{provider}_api_key"]
        if key:
            os.environ[env_names[provider]] = key
        else:
            os.environ.pop(env_names[provider], None)
        os.environ[model_names[provider]] = cfg[f"{provider}_model"]

    scene_count = max(2, min(8, round(duration / 10)))
    prompt = f"""
Buat paket produksi video YouTube Minecraft berbahasa Indonesia.
Topik: {topic}
Channel: {channel}
Gaya: {style}
Durasi target: {duration} detik
Nada cerita: {tone}
Buat cerita yang menarik sejak 2 detik pertama, punya tujuan, konflik/kejutan,
aksi Minecraft yang masuk akal, dan akhir yang membuat penonton ingin lanjut.
Jangan mengklaim footage yang tidak ada. Jangan menyalin cerita kreator lain.
Buat tepat {scene_count} adegan, sekitar 10 detik per adegan.
Setiap adegan harus menjelaskan visual gameplay yang perlu direkam dan narasi
voice-over singkat yang nyaman didengar. Narasi harus berbahasa Indonesia.
Kembalikan satu JSON saja:
{{
 "title":"judul menarik maksimal 100 karakter",
 "description":"deskripsi YouTube beserta ajakan komentar",
 "tags":"#Minecraft #MinecraftIndonesia #Shorts",
 "hook":"kalimat pembuka yang kuat",
 "storyboard":[
  {{"visual":"aksi gameplay Minecraft yang terlihat di layar","narasi":"voice-over Indonesia","durasi_detik":10}}
 ]
}}
Jangan keluarkan markdown atau teks di luar JSON.
"""
    data, provider, errors = generate_json(
        prompt, task="creative",
        required_keys=("title", "description", "storyboard"), timeout=90
    )
    title = str(data.get("title", "")).strip()
    raw_scenes = data.get("storyboard") or []
    scenes = []
    for i, item in enumerate(raw_scenes[:scene_count]):
        if isinstance(item, dict):
            narration = str(item.get("narasi", "")).strip()
            visual = str(item.get("visual", "")).strip()
            if narration and visual:
                scenes.append({
                    "adegan": i + 1,
                    "visual": visual,
                    "narasi": narration,
                    "durasi_detik": max(5, min(20, int(item.get("durasi_detik", 10))))
                })
    if not title or not scenes:
        raise ValueError("AI tidak menghasilkan judul atau storyboard yang lengkap.")
    return {
        "title": title[:100],
        "description": str(data.get("description", "")),
        "tags": str(data.get("tags", "#Minecraft #MinecraftIndonesia #Shorts")),
        "hook": str(data.get("hook", "")),
        "topic": topic,
        "duration": duration,
        "style": style,
        "tone": tone,
        "storyboard": scenes,
        "status": "Menunggu persetujuan",
        "approved": False,
        "created": date.today().isoformat(),
        "ai_provider": provider,
        "ai_fallback_errors": errors
    }

def get_font(size, bold=False):
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()

def make_caption_png(text, path, width=720, height=1280):
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = get_font(34, True)
    lines = textwrap.wrap(text, width=31)[:3]
    y = height - 245
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font, stroke_width=2)
        x = (width - (box[2] - box[0])) // 2
        draw.text((x, y), line, font=font, fill="white",
                  stroke_width=3, stroke_fill=(0, 0, 0, 255))
        y += 48
    image.save(path)

async def make_voice(text, path, voice="id-ID-ArdiNeural"):
    await edge_tts.Communicate(
        text=text, voice=voice, rate="+8%", pitch="+8Hz"
    ).save(str(path))

def run_ffmpeg(args):
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([exe, "-y", *args], check=True, capture_output=True, text=True)

def render_minecraft_video(project, gameplay_bytes, music_bytes=None, voice="id-ID-ArdiNeural"):
    if not gameplay_bytes:
        raise ValueError("Unggah rekaman gameplay Minecraft terlebih dahulu.")
    with tempfile.TemporaryDirectory(prefix="minecraft-autopilot-") as tmp:
        work = Path(tmp)
        gameplay = work / "gameplay.mp4"
        gameplay.write_bytes(gameplay_bytes)
        music = None
        if music_bytes:
            music = work / "music.mp3"
            music.write_bytes(music_bytes)

        segments = []
        scenes = project["storyboard"]
        for index, scene in enumerate(scenes, start=1):
            narration = scene["narasi"].strip()
            if not narration:
                continue
            voice_path = work / f"voice_{index:02d}.mp3"
            caption_path = work / f"caption_{index:02d}.png"
            output_path = work / f"segment_{index:02d}.mp4"
            asyncio.run(make_voice(narration, voice_path, voice))
            make_caption_png(narration, caption_path)

            if music:
                args = [
                    "-stream_loop", "-1", "-i", str(gameplay),
                    "-i", str(voice_path),
                    "-stream_loop", "-1", "-i", str(music),
                    "-loop", "1", "-i", str(caption_path),
                    "-filter_complex",
                    "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=24,setsar=1[base];"
                    "[base][3:v]overlay=0:0[v];"
                    "[1:a]volume=1.0[voice];[2:a]volume=0.16[music];"
                    "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[a]",
                    "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
                    str(output_path)
                ]
            else:
                args = [
                    "-stream_loop", "-1", "-i", str(gameplay),
                    "-i", str(voice_path),
                    "-loop", "1", "-i", str(caption_path),
                    "-filter_complex",
                    "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=24,setsar=1[base];"
                    "[base][2:v]overlay=0:0[v]",
                    "-map", "[v]", "-map", "1:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
                    str(output_path)
                ]
            run_ffmpeg(args)
            segments.append(output_path)

        if not segments:
            raise ValueError("Tidak ada adegan dengan narasi untuk dirender.")
        concat_file = work / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{p.as_posix()}'\n" for p in segments),
            encoding="utf-8"
        )
        final_path = work / "minecraft-autopilot.mp4"
        run_ffmpeg([
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", "-movflags", "+faststart", str(final_path)
        ])
        return final_path.read_bytes()

# ============================================================
# ANTARMUKA MINECRAFT
# ============================================================
with st.sidebar:
    st.subheader("Navigasi")
    st.page_link("app.py", label="Minecraft Studio", icon="⛏️")
    st.button("✂️ Buka Vyro Clipper", key="open_vyro_clipper",
              use_container_width=True,
              on_click=lambda: st.switch_page("pages/2_✂️_Vyro_Clipper.py"))
    st.divider()
    st.header("Pengaturan video")
    channel = st.text_input("Nama channel", "Minecraft Indonesia")
    style = st.selectbox("Gaya video", STYLES)
    tone = st.selectbox("Gaya narasi", ["Seru dan energik", "Lucu dan santai", "Misterius dan menegangkan", "Petualangan epik"])
    voice = st.selectbox("Suara narator", ["id-ID-ArdiNeural", "id-ID-GadisNeural"])
    st.caption("Gunakan rekaman gameplay milik sendiri atau yang Anda punya izin untuk digunakan.")

tab1, tab2, tab3, tab4 = st.tabs([
    "🧠 Buat Cerita", "📝 Cerita & Persetujuan", "🎬 Render Video", "📘 Panduan"
])

with tab1:
    st.subheader("Buat cerita Minecraft dengan AI")
    topic = st.selectbox("Tema petualangan", TOPICS)
    duration = st.select_slider("Durasi video", options=[20, 30, 40, 50, 60], value=30,
                                format_func=lambda x: f"{x} detik")
    if st.button("✨ Buat cerita dan storyboard", type="primary", use_container_width=True):
        try:
            with st.spinner("AI sedang menyusun petualangan Minecraft..."):
                project = make_minecraft_project(topic, channel, style, duration, tone)
            st.session_state.mc_projects.insert(0, project)
            st.success(f"Cerita dibuat menggunakan {project.get('ai_provider', 'AI')}.")
            st.rerun()
        except Exception as exc:
            st.error("Pembuatan cerita gagal: " + str(exc))

with tab2:
    st.subheader("Edit dan setujui cerita")
    if not st.session_state.mc_projects:
        st.info("Belum ada cerita. Buat cerita terlebih dahulu.")
    else:
        for idx, project in enumerate(st.session_state.mc_projects):
            with st.expander(f"{project['title']} · {project['status']}", expanded=(idx == 0)):
                st.write("Tema:", project["topic"], "· Durasi target:", project["duration"], "detik")
                title = st.text_input("Judul video", project["title"], key=f"mc_title_{idx}")
                description = st.text_area("Deskripsi YouTube", project["description"], height=110, key=f"mc_desc_{idx}")
                hook = st.text_input("Hook pembuka", project.get("hook", ""), key=f"mc_hook_{idx}")
                st.markdown("**Storyboard dan narasi**")
                for scene_index, scene in enumerate(project["storyboard"]):
                    st.markdown(f"**Adegan {scene['adegan']} — {scene['durasi_detik']} detik**")
                    st.text_area("Visual gameplay", scene["visual"], key=f"mc_visual_{idx}_{scene_index}", height=70)
                    st.text_area("Narasi", scene["narasi"], key=f"mc_narration_{idx}_{scene_index}", height=75)
                if st.button("Setujui cerita", key=f"mc_approve_{idx}", type="primary"):
                    project["title"] = title.strip() or project["title"]
                    project["description"] = description
                    project["hook"] = hook
                    for scene_index, scene in enumerate(project["storyboard"]):
                        scene["visual"] = st.session_state.get(f"mc_visual_{idx}_{scene_index}", scene["visual"])
                        scene["narasi"] = st.session_state.get(f"mc_narration_{idx}_{scene_index}", scene["narasi"])
                    if not all(s["narasi"].strip() and s["visual"].strip() for s in project["storyboard"]):
                        st.error("Visual dan narasi setiap adegan wajib diisi.")
                        st.stop()
                    project["approved"] = True
                    project["status"] = "Disetujui"
                    st.success("Cerita disetujui.")
                    st.rerun()

with tab3:
    st.subheader("Render gameplay menjadi video Minecraft")
    if not st.session_state.mc_projects:
        st.info("Buat cerita terlebih dahulu.")
    else:
        choices = [f"{i+1}. {p['title']} — {p['status']}" for i, p in enumerate(st.session_state.mc_projects)]
        selected = st.selectbox("Pilih cerita", range(len(choices)), format_func=lambda i: choices[i])
        project = st.session_state.mc_projects[selected]
        if not project["approved"]:
            st.warning("Setujui cerita terlebih dahulu pada tab Cerita & Persetujuan.")
        else:
            st.caption("Unggah rekaman gameplay Minecraft. Satu rekaman dapat dipakai untuk seluruh adegan.")
            gameplay = st.file_uploader("Rekaman gameplay MP4", type=["mp4", "mov", "mkv"], key=f"mc_gameplay_{selected}")
            music = st.file_uploader("Musik latar MP3 (opsional)", type=["mp3"], key=f"mc_music_{selected}")
            if gameplay:
                st.video(gameplay)
            if st.button("🎬 Render video Minecraft", type="primary", use_container_width=True):
                if not gameplay:
                    st.warning("Unggah rekaman gameplay terlebih dahulu.")
                else:
                    try:
                        with st.spinner("Membuat narasi, subtitle, dan MP4 vertikal..."):
                            video_bytes = render_minecraft_video(
                                project, gameplay.getvalue(),
                                music.getvalue() if music else None, voice
                            )
                        st.video(video_bytes)
                        st.download_button(
                            "⬇️ Unduh video MP4", video_bytes,
                            file_name="minecraft-autopilot.mp4",
                            mime="video/mp4", use_container_width=True
                        )
                        st.success("Video selesai. Tonton dan periksa sebelum upload.")
                    except Exception as exc:
                        st.error("Render Minecraft gagal: " + str(exc))

with tab4:
    st.subheader("Panduan produksi Minecraft")
    st.markdown("""
1. Pilih tema petualangan dan buat cerita dengan AI.
2. Periksa judul, deskripsi, hook, visual, serta narasi setiap adegan.
3. Setujui cerita setelah semua adegan benar.
4. Rekam gameplay Minecraft di Android atau PC, lalu unggah file MP4 di tab Render Video.
5. Opsional: unggah musik latar yang Anda punya hak untuk gunakan.
6. Render membuat video vertikal 9:16, narasi Indonesia, subtitle, dan audio gabungan.
7. Unduh MP4 atau lanjutkan ke bagian Upload YouTube.

**Catatan:** renderer menggunakan rekaman gameplay yang Anda unggah. Ia tidak memainkan Minecraft atau merekam gameplay secara otomatis. Jika rekaman terlalu pendek, bagian videonya dapat berulang. Durasi akhir mengikuti panjang narasi TTS tiap adegan.
""")

st.divider()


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