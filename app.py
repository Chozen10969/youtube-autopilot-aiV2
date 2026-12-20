import streamlit as st
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as imageio
import numpy as np
import tempfile, json, math
from datetime import date, datetime

st.set_page_config(page_title="YouTube AutoPilot AI", page_icon="🎬", layout="wide")
st.title("🎬 YouTube AutoPilot AI")
st.caption("Versi 0.2 — generator konten harian, approval, dan render MP4 sederhana.")

st.info("Berjalan tanpa API key berbayar. Generator naskah menggunakan template lokal. Render menghasilkan video slide animasi sederhana; belum berupa animasi 3D AI atau audio/lagu. Upload YouTube tetap manual setelah pemeriksaan.")

if "projects" not in st.session_state:
    st.session_state.projects = []

TOPICS = ["Berhitung 1–10", "Warna", "Hewan", "Bentuk", "Alfabet", "Kebiasaan baik", "Kebersihan"]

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
        "Warna": ["Merah seperti apel", "Kuning seperti matahari", "Biru seperti langit", "Hijau seperti daun", "Ungu seperti bunga"],
        "Hewan": ["Kucing berkata meong", "Anjing berkata guk-guk", "Sapi berkata moo", "Bebek berkata kwek-kwek", "Burung bernyanyi cip-cip"],
        "Bentuk": ["Lingkaran seperti roda", "Persegi punya empat sisi sama", "Segitiga punya tiga sisi", "Persegi panjang seperti buku"],
        "Alfabet": ["A, B, C, ayo bernyanyi", "D, E, F, belajar lagi", "G, H, I, pintar setiap hari", "J, K, L, hore!"],
        "Kebiasaan baik": ["Ucapkan tolong saat meminta", "Ucapkan terima kasih", "Berbagi dengan teman", "Minta maaf jika bersalah"],
        "Kebersihan": ["Cuci tangan dengan sabun", "Buang sampah di tempatnya", "Sikat gigi pagi dan malam", "Mandi agar tubuh bersih"]
    }
    lyrics = {
        "Berhitung 1–10": "Satu, dua, tiga, mari berhitung bersama! Empat, lima, enam, kita belajar dengan riang! Tujuh, delapan, sembilan, sepuluh! Hore, kita berhasil!",
        "Warna": "Merah, kuning, biru, hijau, warna indah di sekitarku!",
        "Hewan": "Ayo kenali hewan, suara mereka menyenangkan!",
        "Bentuk": "Lingkaran, persegi, segitiga, bentuk di sekitar kita!",
        "Alfabet": "A B C D E F G, ayo belajar alfabet lagi!",
        "Kebiasaan baik": "Tolong, maaf, terima kasih, kata baik setiap hari!",
        "Kebersihan": "Bersih, sehat, hati gembira, jaga kebersihan bersama!"
    }
    lines = examples[topic]
    title = titles[topic] if idx == 0 else titles[topic].replace("!", " bersama!")
    intro = f"Halo teman-teman! Selamat datang di {channel}. Hari ini kita belajar {topic.lower()}. Yuk, mulai!"
    outro = "Hebat sekali! Terima kasih sudah belajar bersama. Sampai jumpa!"
    lyric = lyrics[topic]
    script = intro + "\n\n" + "\n".join(lines) + "\n\nLagu:\n" + lyric + "\n\n" + outro
    n = max(3, min(8, math.ceil(duration / 15)))
    storyboard = []
    for i in range(n):
        storyboard.append({
            "adegan": i + 1,
            "visual": f"Karakter orisinal ramah, latar {style}, objek edukasi: {topic.lower()}",
            "narasi": lines[i % len(lines)],
            "durasi_detik": max(3, duration // n)
        })
    desc = f"{title} — video edukasi anak tentang {topic.lower()}. Belajar sambil bernyanyi dan bermain bersama {channel}."
    tags = "#LaguAnak #BelajarAnak #EdukasiAnak #AnimasiAnak"
    return {
        "title": title, "description": desc, "tags": tags, "topic": topic,
        "duration": duration, "age": age, "style": style, "script": script,
        "lyric": lyric, "storyboard": storyboard, "status": "Menunggu persetujuan",
        "approved": False, "created": date.today().isoformat()
    }

with st.sidebar:
    st.header("Pengaturan channel")
    channel = st.text_input("Nama channel", "Dunia Ceria Anak")
    style = st.selectbox("Konsep visual", ["Konsep animasi 3D ceria", "Kartun warna-warni", "Edukatif sederhana"])
    st.caption("Gunakan karakter dan musik orisinal. Hindari meniru karakter, lagu, atau merek terkenal.")

tab1, tab2, tab3, tab4 = st.tabs(["🗓️ Generator Harian", "📋 Approval & Proyek", "🎞️ Render MP4", "📖 Panduan"])

with tab1:
    st.subheader("Rencana produksi harian")
    col1, col2, col3 = st.columns(3)
    with col1:
        target = st.selectbox("Jumlah konsep hari ini", [1, 2, 3], index=0)
    with col2:
        duration = st.selectbox("Durasi tiap video", [30, 60, 90, 120], index=2, format_func=lambda x: f"{x} detik")
    with col3:
        age = st.selectbox("Usia penonton", ["2–4 tahun", "4–6 tahun", "6–8 tahun"])
    chosen = st.multiselect("Pilih tema", TOPICS, default=TOPICS[:target])
    if st.button("✨ Buat rencana konten", type="primary", use_container_width=True):
        if not chosen:
            st.error("Pilih minimal satu tema.")
        else:
            created = 0
            for i, topic in enumerate(chosen[:target]):
                st.session_state.projects.insert(0, make_content(topic, channel, style, duration, age, i))
                created += 1
            st.success(f"{created} konsep konten berhasil dibuat. Semuanya masih menunggu persetujuan.")
            st.rerun()
    st.caption("Catatan: ini generator template lokal, bukan AI cloud. Target 1–3 adalah jumlah konsep yang direncanakan, bukan jaminan video selesai otomatis.")

with tab2:
    st.subheader("Periksa dan setujui konten")
    if not st.session_state.projects:
        st.warning("Belum ada konten. Buat rencana di tab Generator Harian.")
    else:
        st.write(f"Total proyek dalam sesi ini: **{len(st.session_state.projects)}**")
        for idx, p in enumerate(st.session_state.projects):
            with st.expander(f"{p['title']} · {p['status']} · {p['created']}", expanded=(idx == 0)):
                st.write(f"**Tema:** {p['topic']} | **Durasi:** {p['duration']} detik | **Usia:** {p['age']}")
                st.text_input("Judul", value=p["title"], key=f"title_{idx}")
                st.text_area("Deskripsi YouTube", value=p["description"], height=80, key=f"desc_{idx}")
                st.text_input("Tagar", value=p["tags"], key=f"tags_{idx}")
                st.text_area("Naskah", value=p["script"], height=180, key=f"script_{idx}")
                st.write("**Lirik konsep (belum berupa audio):**", p["lyric"])
                st.dataframe(p["storyboard"], use_container_width=True)
                a, b = st.columns(2)
                with a:
                    if st.button("✅ Setujui untuk render", key=f"approve_{idx}", use_container_width=True):
                        p["approved"] = True
                        p["status"] = "Disetujui untuk render"
                        st.rerun()
                with b:
                    if st.button("↩️ Kembalikan untuk revisi", key=f"revise_{idx}", use_container_width=True):
                        p["approved"] = False
                        p["status"] = "Perlu revisi"
                        st.rerun()
        export = json.dumps(st.session_state.projects, ensure_ascii=False, indent=2)
        st.download_button("⬇️ Simpan cadangan semua proyek (JSON)", export, file_name="autopilot-projects.json", mime="application/json")
        uploaded = st.file_uploader("Pulihkan proyek dari file JSON cadangan", type=["json"])
        if uploaded is not None:
            try:
                data = json.load(uploaded)
                if isinstance(data, list):
                    st.session_state.projects = data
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
        choices = [f"{i+1}. {p['title']} — {p['status']}" for i, p in enumerate(st.session_state.projects)]
        selected = st.selectbox("Pilih proyek", range(len(choices)), format_func=lambda i: choices[i])
        p = st.session_state.projects[selected]
        if not p["approved"]:
            st.warning("Proyek belum disetujui. Setujui di tab Approval & Proyek terlebih dahulu.")
        else:
            st.caption("Video berupa slide animasi teks dan bentuk bergerak. Belum termasuk karakter 3D, suara, atau musik.")
            if st.button("🎬 Render MP4", type="primary"):
                try:
                    W, H, fps = 1280, 720, 12
                    total_frames = min(900, p["duration"] * fps)
                    texts = [s["narasi"] for s in p["storyboard"]]
                    palette = [(37, 99, 160), (220, 135, 55), (55, 145, 115), (125, 90, 170), (200, 95, 125)]
                    out = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
                    out.close()
                    writer = imageio.get_writer(out.name, fps=fps, codec="libx264", quality=7, macro_block_size=16)
                    try:
                        for frame_no in range(total_frames):
                            scene = min(len(texts)-1, frame_no * len(texts) // total_frames)
                            t = frame_no / fps
                            im = Image.new("RGB", (W, H), palette[scene % len(palette)])
                            d = ImageDraw.Draw(im)
                            for j in range(12):
                                x = int((j * 117 + t * (25+j)) % (W+100)) - 50
                                y = int((j * 71 + (j % 3)*90) % H)
                                r = 18 + (j % 4)*8
                                d.ellipse((x-r, y-r, x+r, y+r), fill=(255,255,255))
                            try:
                                big = ImageFont.truetype("DejaVuSans-Bold.ttf", 58)
                                small = ImageFont.truetype("DejaVuSans.ttf", 30)
                            except:
                                big, small = ImageFont.load_default(), ImageFont.load_default()
                            d.rounded_rectangle((90, 190, 1190, 520), radius=45, fill=(255,255,255))
                            text = texts[scene]
                            box = d.multiline_textbbox((0,0), text, font=big, align="center")
                            tw, th = box[2]-box[0], box[3]-box[1]
                            d.multiline_text(((W-tw)//2, 350-th//2), text, font=big, fill=(30,45,70), align="center")
                            d.text((90, 75), p["title"][:55], font=small, fill=(255,255,255))
                            d.text((90, 630), channel + " • Belajar sambil bermain", font=small, fill=(255,255,255))
                            writer.append_data(np.asarray(im))
                    finally:
                        writer.close()
                    with open(out.name, "rb") as f:
                        video_bytes = f.read()
                    st.video(video_bytes)
                    st.download_button("⬇️ Unduh video MP4", video_bytes, file_name="video-anak.mp4", mime="video/mp4")
                    st.success("Render selesai. Tonton dan periksa hasil sebelum upload.")
                except Exception as e:
                    st.error(f"Render gagal: {e}")
                    st.info("Coba durasi lebih pendek atau ulangi render.")

with tab4:
    st.subheader("Panduan dan batasan")
    st.markdown("""
**Alur kerja**
1. Pilih jumlah konsep dan tema di Generator Harian.
2. Periksa judul, deskripsi, naskah, lirik, dan storyboard.
3. Setujui konten di tab Approval & Proyek.
4. Render video MP4.
5. Unduh dan periksa video.
6. Upload manual melalui [YouTube Studio](https://studio.youtube.com).

**Penting**
- Status dan proyek tersimpan di sesi browser Streamlit. Unduh cadangan JSON sebelum menutup atau me-refresh sesi.
- Tidak ada tugas otomatis yang berjalan saat aplikasi tidur.
- Generator teks menggunakan template lokal, bukan model AI eksternal.
- Audio/lagu dan animasi 3D sungguhan belum tersedia pada versi ini.
- Upload otomatis YouTube belum diaktifkan; perlu OAuth, konfigurasi API, dan persetujuan khusus.
- Tandai video sebagai “Dibuat untuk Anak-anak” jika memang ditujukan untuk anak.
""")

st.divider()
st.caption("YouTube AutoPilot AI v0.2 • Gratis untuk prototipe • Approval manual wajib")
# ===== KONEKSI DAN UPLOAD YOUTUBE =====
import os
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

st.divider()
st.header("📺 Upload ke YouTube")

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

try:
    client_config = {
        "web": {
            "client_id": st.secrets["youtube"]["client_id"],
            "client_secret": st.secrets["youtube"]["client_secret"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [st.secrets["youtube"]["redirect_uri"]]
        }
    }

    redirect_uri = st.secrets["youtube"]["redirect_uri"]

    if "yt_credentials" not in st.session_state:
        st.session_state.yt_credentials = None

    code = st.query_params.get("code")
    returned_state = st.query_params.get("state")
    st.write("DEBUG - Kode diterima:", bool(code))    st.write("DEBUG - State diterima:", bool(returned_state))

    if code and returned_state:
        if returned_state == st.session_state.get("yt_oauth_state"):
            flow = Flow.from_client_config(
                client_config,
                scopes=SCOPES,
                state=returned_state,
                redirect_uri=redirect_uri
            )
            flow.fetch_token(code=code)
            st.session_state.yt_credentials = flow.credentials.to_json()
            st.query_params.clear()
            st.success("Login Google berhasil!")
            st.rerun()
        else:
            st.error("Status login tidak cocok. Silakan login ulang.")

    if st.session_state.yt_credentials:
        credentials = Credentials.from_authorized_user_info(
            json.loads(st.session_state.yt_credentials),
            SCOPES
        )

        if credentials.expired and credentials.refresh_token:
            from google.auth.transport.requests import Request
            credentials.refresh(Request())
            st.session_state.yt_credentials = credentials.to_json()

        youtube = build("youtube", "v3", credentials=credentials)
        st.success("YouTube sudah terhubung!")

        video_file = st.file_uploader(
            "Pilih video MP4 untuk diupload",
            type=["mp4"]
        )
        video_title = st.text_input("Judul video")
        video_description = st.text_area("Deskripsi video")

        privacy = st.selectbox(
            "Privasi video",
            ["private", "unlisted", "public"]
        )
    from datetime import timezone
    from zoneinfo import ZoneInfo

    st.subheader("🗓️ Jadwal Publikasi YouTube")

    publish_date = st.date_input(
        "Tanggal tayang",
        value=date.today(),
        min_value=date.today()
    )

    publish_time = st.time_input(
        "Jam tayang WIB",
        value=datetime.strptime("09:00", "%H:%M").time()
    )

    st.info("Video akan diunggah sebagai Private dan dipublikasikan otomatis sesuai jadwal WIB.")

    if st.button("🚀 Upload dan Jadwalkan YouTube"):
        if video_file and video_title:
            jakarta = ZoneInfo("Asia/Jakarta")

            scheduled_local = datetime.combine(
                publish_date,
                publish_time
            ).replace(tzinfo=jakarta)

            now_local = datetime.now(jakarta)

            if scheduled_local <= now_local:
                st.error("Pilih jadwal yang masih akan datang.")
            else:
                publish_at = (
                    scheduled_local
                    .astimezone(timezone.utc)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z")
                )

                temp = tempfile.NamedTemporaryFile(
                    delete=False, suffix=".mp4"
                )
                temp.write(video_file.getvalue())
                temp.close()

                try:
                    request = youtube.videos().insert(
                        part="snippet,status",
                        body={
                            "snippet": {
                                "title": video_title,
                                "description": video_description,
                                "categoryId": "22"
                            },
                            "status": {
                                "privacyStatus": "private",
                                "publishAt": publish_at
                            }
                        },
                        media_body=MediaFileUpload(
                            temp.name,
                            mimetype="video/mp4",
                            resumable=True
                        )
                    )

                    result = request.execute()

                    st.success("Video berhasil diunggah dan dijadwalkan!")
                    st.write(
                        "https://www.youtube.com/watch?v="
                        + result["id"]
                    )
                    st.write(
                        "Jadwal tayang WIB:",
                        scheduled_local.strftime("%d-%m-%Y %H:%M")
                    )

                except Exception as e:
                    st.error(f"Upload gagal: {e}")

                finally:
                    os.remove(temp.name)
        else:
            st.warning("Pilih video dan isi judul terlebih dahulu.")


        if st.button("🚀 Upload ke YouTube"):
            if video_file and video_title:
                temp = tempfile.NamedTemporaryFile(
                    delete=False, suffix=".mp4"
                )
                temp.write(video_file.getvalue())
                temp.close()

                try:
                    request = youtube.videos().insert(
                        part="snippet,status",
                        body={
                            "snippet": {
                                "title": video_title,
                                "description": video_description,
                                "categoryId": "22"
                            },
                            "status": {
                                "privacyStatus": privacy
                            }
                        },
                        media_body=MediaFileUpload(
                            temp.name,
                            mimetype="video/mp4",
                            resumable=True
                        )
                    )
                    result = request.execute()
                    st.success("Video berhasil diupload!")
                    st.write(
                        "https://www.youtube.com/watch?v="
                        + result["id"]
                    )
                except Exception as e:
                    st.error(f"Upload gagal: {e}")
                finally:
                    os.remove(temp.name)
            else:
                st.warning("Pilih video dan isi judul terlebih dahulu.")

    else:
        st.info("Hubungkan akun Google terlebih dahulu.")

        if st.button("🔐 Login dengan Google"):
            flow = Flow.from_client_config(
                client_config,
                scopes=SCOPES,
                redirect_uri=redirect_uri
            )
            auth_url, state = flow.authorization_url(
                access_type="offline",
                prompt="consent"
            )
            st.session_state.yt_oauth_state = state
            st.markdown(f"[Klik di sini untuk login Google]({auth_url})")

except Exception as e:
    st.error(f"Konfigurasi YouTube belum siap: {e}")
