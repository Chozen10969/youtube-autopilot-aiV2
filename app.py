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
Setiap adegan harus menjelaskan ilustrasi dunia Minecraft bergaya voxel yang dapat dibuat otomatis tanpa gameplay asli, serta narasi voice-over singkat yang nyaman didengar. Narasi harus berbahasa Indonesia.
Kembalikan satu JSON saja:
{{
 "title":"judul menarik maksimal 100 karakter",
 "description":"deskripsi YouTube beserta ajakan komentar",
 "tags":"#Minecraft #MinecraftIndonesia #Shorts",
 "hook":"kalimat pembuka yang kuat",
 "storyboard":[
  {{"visual":"deskripsi ilustrasi Minecraft voxel yang akan dibuat otomatis","narasi":"voice-over Indonesia","durasi_detik":10}}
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

def make_block_scene(scene, index, path, tone="Seru dan energik"):
    """Create an original Minecraft-inspired voxel illustration with Pillow; no gameplay upload or paid image API."""
    width, height = 720, 1280
    visual = str(scene.get("visual", "")).lower()
    topic = str(scene.get("narasi", "")).lower() + " " + visual
    if any(word in topic for word in ("nether", "lava", "neraka", "iblis")):
        sky, far, ground, accent = (54, 22, 42), (104, 39, 48), (75, 35, 31), (245, 105, 35)
    elif any(word in topic for word in ("gua", "cave", "besi", "diamond", "tambang")):
        sky, far, ground, accent = (24, 31, 48), (48, 57, 72), (39, 43, 53), (85, 190, 220)
    elif any(word in topic for word in ("laut", "ocean", "kapal", "air", "ikan")):
        sky, far, ground, accent = (90, 177, 220), (55, 128, 174), (35, 95, 135), (245, 205, 85)
    elif any(word in topic for word in ("malam", "monster", "zombie", "creeper", "seram")):
        sky, far, ground, accent = (20, 27, 58), (40, 53, 86), (38, 65, 49), (120, 210, 110)
    else:
        sky, far, ground, accent = (105, 190, 245), (85, 155, 95), (78, 133, 65), (245, 205, 90)

    img = Image.new("RGB", (width, height), sky)
    d = ImageDraw.Draw(img)
    # Blocky sky, clouds and sun/moon
    d.rectangle((0, 0, width, 780), fill=sky)
    d.rectangle((500, 125, 610, 235), fill=accent)
    for x, y in [(70, 170), (390, 260), (555, 350)]:
        d.rectangle((x, y, x+125, y+34), fill=(235, 245, 250))
        d.rectangle((x+28, y-22, x+95, y+45), fill=(235, 245, 250))
    # Layered voxel hills
    d.rectangle((0, 690, width, 930), fill=far)
    for x, top in [(-40, 650), (130, 585), (330, 660), (510, 570), (650, 635)]:
        d.rectangle((x, top, x+220, 1000), fill=far)
        d.rectangle((x, top, x+220, top+45), fill=ground)
    d.rectangle((0, 850, width, height), fill=ground)
    # Blocky grass and dirt tiles
    for x in range(0, width, 90):
        d.rectangle((x, 850 + (x//90 % 2)*22, x+88, 900 + (x//90 % 2)*22), fill=(95, 166, 73))
        d.rectangle((x, 900 + (x//90 % 2)*22, x+88, 1040), fill=(112, 77, 48))
    # A simple block-built tree / village structure
    if any(word in topic for word in ("desa", "villager", "rumah", "rumah pertama", "membangun", "markas")):
        for tx in (85, 560):
            d.rectangle((tx+45, 620, tx+95, 910), fill=(105, 72, 43))
            d.rectangle((tx, 535, tx+145, 680), fill=(47, 126, 60))
            d.rectangle((tx+25, 485, tx+120, 620), fill=(58, 145, 67))
        d.rectangle((265, 655, 475, 900), fill=(153, 105, 65))
        d.polygon([(245, 665), (365, 535), (495, 665)], fill=(105, 54, 48))
        d.rectangle((340, 760, 400, 900), fill=(75, 48, 35))
    else:
        for tx in (65, 570):
            d.rectangle((tx+48, 640, tx+90, 900), fill=(105, 72, 43))
            d.rectangle((tx, 555, tx+180, 705), fill=(45, 125, 58))
            d.rectangle((tx+28, 500, tx+150, 650), fill=(54, 145, 67))
    # Main block character: square head, torso, arms and legs
    cx = 355 + (index % 3 - 1) * 48
    d.rectangle((cx-74, 700, cx+74, 850), fill=(38, 105, 185))
    d.rectangle((cx-58, 590, cx+58, 710), fill=(190, 137, 92))
    d.rectangle((cx-58, 590, cx+58, 620), fill=(92, 58, 35))
    d.rectangle((cx-35, 640, cx-18, 657), fill=(25, 35, 45))
    d.rectangle((cx+18, 640, cx+35, 657), fill=(25, 35, 45))
    d.rectangle((cx-110, 720, cx-74, 825), fill=(190, 137, 92))
    d.rectangle((cx+74, 720, cx+110, 825), fill=(190, 137, 92))
    d.rectangle((cx-70, 850, cx-8, 1010), fill=(45, 55, 105))
    d.rectangle((cx+8, 850, cx+70, 1010), fill=(45, 55, 105))
    # Scene-specific block object / creature
    if any(word in topic for word in ("creeper", "zombie", "monster", "melawan", "diserang")):
        ex = 525
        d.rectangle((ex-48, 720, ex+48, 900), fill=(55, 155, 75))
        d.rectangle((ex-42, 665, ex+42, 755), fill=(65, 175, 85))
        d.rectangle((ex-25, 695, ex-10, 710), fill=(15, 25, 15))
        d.rectangle((ex+10, 695, ex+25, 710), fill=(15, 25, 15))
        d.rectangle((ex-15, 720, ex+15, 760), fill=(20, 35, 20))
    else:
        # Pickaxe / sword as a chunky diagonal tool
        d.rectangle((cx+100, 670, cx+122, 855), fill=(105, 72, 43))
        d.rectangle((cx+82, 660, cx+155, 682), fill=(170, 185, 195))
        d.rectangle((cx+82, 638, cx+104, 680), fill=(170, 185, 195))
    # Foreground pixel blocks add depth
    for bx, by, color in [(20, 1060, (63, 115, 57)), (600, 1100, (63, 115, 57)), (500, 980, (112, 77, 48))]:
        d.rectangle((bx, by, bx+90, by+90), fill=color)
        d.rectangle((bx, by, bx+90, by+20), fill=(100, 170, 75))
    # Title-like small scene label
    label = f"PETUALANGAN MINECRAFT  •  ADEGAN {index}"
    font = get_font(25, True)
    d.rounded_rectangle((28, 40, 690, 100), radius=14, fill=(0, 0, 0))
    d.text((48, 55), label, font=font, fill=(255, 255, 255))
    img.save(path, quality=92)


def render_minecraft_video(project, music_bytes=None, voice="id-ID-ArdiNeural"):
    """Render each storyboard scene into a moving voxel illustration, narration and subtitles."""
    with tempfile.TemporaryDirectory(prefix="minecraft-autopilot-") as tmp:
        work = Path(tmp)
        music = None
        if music_bytes:
            music = work / "music.mp3"
            music.write_bytes(music_bytes)

        segments = []
        for index, scene in enumerate(project["storyboard"], start=1):
            narration = scene["narasi"].strip()
            if not narration:
                continue
            voice_path = work / f"voice_{index:02d}.mp3"
            scene_path = work / f"scene_{index:02d}.png"
            caption_path = work / f"caption_{index:02d}.png"
            output_path = work / f"segment_{index:02d}.mp4"
            asyncio.run(make_voice(narration, voice_path, voice))
            make_block_scene(scene, index, scene_path, project.get("tone", "Seru dan energik"))
            make_caption_png(narration, caption_path)

            video_filter = (
                "[0:v]scale=900:1600:force_original_aspect_ratio=increase,"
                "crop=900:1600,zoompan=z='min(zoom+0.0007,1.08)':"
                "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                "d=1:s=720x1280:fps=24,setsar=1[base];"
                "[base][2:v]overlay=0:0[v]"
            )
            if music:
                args = [
                    "-loop", "1", "-framerate", "24", "-i", str(scene_path),
                    "-i", str(voice_path),
                    "-stream_loop", "-1", "-i", str(music),
                    "-loop", "1", "-framerate", "24", "-i", str(caption_path),
                    "-filter_complex",
                    "[0:v]scale=900:1600:force_original_aspect_ratio=increase,crop=900:1600,"
                    "zoompan=z='min(zoom+0.0007,1.08)':x='iw/2-(iw/zoom/2)':"
                    "y='ih/2-(ih/zoom/2)':d=1:s=720x1280:fps=24,setsar=1[base];"
                    "[base][3:v]overlay=0:0[v];"
                    "[1:a]volume=1.0[voice];[2:a]volume=0.14[music];"
                    "[voice][music]amix=inputs=2:duration=first:dropout_transition=2[a]",
                    "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
                    str(output_path)
                ]
            else:
                args = [
                    "-loop", "1", "-framerate", "24", "-i", str(scene_path),
                    "-i", str(voice_path),
                    "-loop", "1", "-framerate", "24", "-i", str(caption_path),
                    "-filter_complex", video_filter,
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
    st.caption("Video dibuat otomatis dari ilustrasi voxel Minecraft, tanpa perlu rekaman gameplay.")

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
    st.subheader("Render video Minecraft otomatis")
    st.caption("Tidak perlu rekaman gameplay. Setiap adegan dibuat dari ilustrasi voxel otomatis dengan gerakan kamera, narasi, dan subtitle.")
    if not st.session_state.mc_projects:
        st.info("Buat cerita terlebih dahulu.")
    else:
        choices = [f"{i+1}. {p['title']} — {p['status']}" for i, p in enumerate(st.session_state.mc_projects)]
        selected = st.selectbox("Pilih cerita", range(len(choices)), format_func=lambda i: choices[i])
        project = st.session_state.mc_projects[selected]
        if not project["approved"]:
            st.warning("Setujui cerita terlebih dahulu pada tab Cerita & Persetujuan.")
        else:
            music = st.file_uploader("Musik latar MP3 (opsional)", type=["mp3"], key=f"mc_music_{selected}")
            if st.button("🎬 Buat video Minecraft otomatis", type="primary", use_container_width=True):
                try:
                    with st.spinner("Membuat ilustrasi tiap adegan, narasi, subtitle, dan MP4 vertikal..."):
                        video_bytes = render_minecraft_video(
                            project, music.getvalue() if music else None, voice
                        )
                    st.video(video_bytes)
                    st.download_button(
                        "⬇️ Unduh video MP4", video_bytes,
                        file_name="minecraft-autopilot.mp4",
                        mime="video/mp4", use_container_width=True
                    )
                    st.success("Video selesai. Periksa hasilnya sebelum upload ke YouTube.")
                except Exception as exc:
                    st.error("Render Minecraft gagal: " + str(exc))

with tab4:
    st.subheader("Panduan produksi Minecraft")
    st.markdown("""
1. Pilih tema petualangan dan buat cerita dengan AI.
2. Periksa judul, deskripsi, hook, visual, serta narasi setiap adegan.
3. Setujui cerita setelah semua adegan benar.
4. Setujui cerita setelah semua adegan benar.
5. Opsional: unggah musik latar yang Anda punya hak untuk gunakan.
6. Tekan Buat video Minecraft otomatis. Aplikasi membuat ilustrasi voxel berbeda untuk setiap adegan, lalu memberi gerakan kamera, narasi Indonesia, dan subtitle.
7. Tonton hasilnya, unduh MP4, lalu unggah atau jadwalkan ke YouTube.

**Catatan:** visual dibuat otomatis dengan ilustrasi blok Minecraft bergaya voxel dan animasi kamera sederhana. Ini bukan rekaman gameplay asli atau animasi 3D penuh. Renderer tidak membutuhkan rekaman video dari pengguna.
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