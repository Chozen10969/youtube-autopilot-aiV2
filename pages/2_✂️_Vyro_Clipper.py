"""Vyro Clipper — assisted, rights-aware short-form clipping workspace."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

import streamlit as st
import imageio_ffmpeg

st.set_page_config(page_title="Vyro Clipper | AutoPilot AI", page_icon="✂️", layout="wide")
st.title("✂️ Vyro Clipper")
st.caption("Buat potongan video vertikal dari materi kampanye yang memang boleh Anda gunakan.")

st.info(
    "Mode awal ini adalah clipping berbantuan: Anda memilih momen, aplikasi memotong dan "
    "mengubah format video. Aplikasi tidak mengambil video dari URL, tidak mengunggah otomatis "
    "ke akun sosial, dan tidak mengirim submission ke Vyro."
)

with st.sidebar:
    st.subheader("Alur kerja")
    st.markdown("1. Pilih kampanye dan baca brief.\n2. Unggah file sumber yang diizinkan.\n"
                "3. Tentukan bagian video.\n4. Render MP4.\n5. Tinjau lalu unggah sendiri.")
    st.caption("Musik Anak tetap tersedia sebagai halaman terpisah.")

st.subheader("1. Informasi kampanye")
campaign = st.text_input("Nama kampanye", placeholder="Contoh: MrBeast / Beast Games")
brief = st.text_area("Aturan kampanye / brief", placeholder="Tempel aturan durasi, hook, disclosure, watermark, dan larangan dari kampanye.")
source_url = st.text_input("URL sumber / asal materi (opsional)", placeholder="Tautan resmi materi yang Anda diizinkan gunakan")
post_title = st.text_input("Judul / hook untuk posting", placeholder="Tulis hook singkat yang sesuai brief")
post_caption = st.text_area("Caption dan disclosure", placeholder="Tambahkan disclosure yang diminta kampanye, misalnya #ad jika diwajibkan.")

st.subheader("2. Materi video")
uploaded = st.file_uploader("Unggah file video sumber", type=["mp4", "mov", "m4v", "webm"])
authorized = st.checkbox("Saya memiliki izin atau hak penggunaan materi ini dan telah membaca brief kampanye.")
if uploaded:
    st.video(uploaded)
    suffix = Path(uploaded.name).suffix.lower() or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as source:
        source.write(uploaded.getvalue())
        source_path = source.name
    try:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        probe = subprocess.run([ffmpeg, "-i", source_path], capture_output=True, text=True)
        match = re.search(r"Duration:\\s*(\\d+):(\\d+):(\\d+(?:\\.\\d+)?)", probe.stderr)
        duration_total = 0.0
        if match:
            h, m, sec = match.groups()
            duration_total = int(h) * 3600 + int(m) * 60 + float(sec)
        if duration_total:
            st.caption(f"Durasi sumber: {duration_total:.1f} detik")
        else:
            st.warning("Durasi video tidak terbaca. Pastikan file dapat diputar.")
        st.subheader("3. Atur potongan")
        col1, col2, col3 = st.columns(3)
        with col1:
            start = st.number_input("Mulai pada detik", min_value=0.0, max_value=max(0.0, duration_total - 1.0), value=0.0, step=1.0)
        with col2:
            max_clip = min(180.0, max(1.0, duration_total - start))
            clip_len = st.number_input("Durasi klip (detik)", min_value=1.0, max_value=max_clip, value=min(30.0, max_clip), step=1.0)
        with col3:
            ratio = st.selectbox("Format", ["Vertikal 9:16 (Shorts/Reels/TikTok)", "Persegi 1:1", "Horizontal 16:9"])
        if ratio.startswith("Vertikal"):
            width, height = 1080, 1920
        elif ratio.startswith("Persegi"):
            width, height = 1080, 1080
        else:
            width, height = 1920, 1080

        st.caption("Pemotongan memakai crop tengah otomatis. Periksa posisi wajah/teks pada hasil; editor manual lanjutan akan ditambahkan pada tahap berikutnya.")
        if st.button("✂️ Buat klip MP4", type="primary", use_container_width=True, disabled=not authorized or not campaign.strip() or not duration_total):
            output_path = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as output:
                    output_path = output.name
                vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
                cmd = [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", str(start), "-i", source_path, "-t", str(clip_len),
                    "-map", "0:v:0", "-map", "0:a?",
                    "-vf", vf, "-r", "30",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", output_path
                ]
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode != 0:
                    raise RuntimeError(result.stderr[-1800:] or "FFmpeg gagal.")
                video_bytes = Path(output_path).read_bytes()
                st.success("Klip berhasil dibuat. Tonton dan periksa sebelum diposting.")
                st.video(video_bytes)
                safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", campaign.strip()).strip("-").lower() or "campaign"
                st.download_button("⬇️ Unduh klip MP4", video_bytes, file_name=f"{safe_name}-clip.mp4", mime="video/mp4", use_container_width=True)
                notes = (
                    f"Campaign: {campaign}\nSource: {source_url}\nStart: {start}s\nDuration: {clip_len}s\n"
                    f"Format: {ratio}\nTitle: {post_title}\nCaption: {post_caption}\n\nCampaign brief:\n{brief}\n"
                )
                st.download_button("⬇️ Unduh catatan posting", notes, file_name=f"{safe_name}-posting-notes.txt", mime="text/plain", use_container_width=True)
            except Exception as exc:
                st.error(f"Render klip gagal: {exc}")
            finally:
                if output_path and os.path.exists(output_path):
                    os.remove(output_path)
        elif not authorized:
            st.warning("Centang konfirmasi hak penggunaan materi sebelum merender.")
        elif not campaign.strip():
            st.warning("Isi nama kampanye terlebih dahulu.")
    finally:
        if os.path.exists(source_path):
            os.remove(source_path)
else:
    st.caption("Unggah video sumber kampanye untuk memulai.")

st.divider()
st.subheader("4. Kirim ke Vyro")
st.markdown(
    "Setelah klip diperiksa, unggah secara native ke platform yang diizinkan kampanye. "
    "Kemudian buka Vyro, masuk ke kampanye yang sudah Anda ikuti, pilih **Submit post**, "
    "tempel tautan posting, dan unggah source file jika diminta."
)
st.link_button("Buka Vyro Creator", "https://vyro.com/creators", use_container_width=True)
st.warning(
    "Belum ada API publik Vyro yang dapat kami gunakan untuk mengambil kampanye atau mengirim submission otomatis. "
    "Jangan gunakan bot untuk memalsukan views, engagement, atau identitas akun. Ikuti brief dan aturan disclosure."
)
st.caption("Catatan: kelayakan, negara yang didukung, verifikasi identitas, dan metode pembayaran ditentukan oleh Vyro. Persyaratan kreator menyebut usia minimum 18 tahun.")
