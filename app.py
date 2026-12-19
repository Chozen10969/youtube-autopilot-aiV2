import streamlit as st
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as imageio
import numpy as np
import tempfile, os, json, csv, math
from datetime import date

st.set_page_config(page_title="YouTube AutoPilot AI", page_icon="🎬", layout="wide")

st.title("🎬 YouTube AutoPilot AI")
st.caption("Studio sederhana untuk merencanakan, menulis, menyusun storyboard, dan merender video anak. Gratis tanpa API key.")

st.info("Versi awal ini berjalan tanpa API berbayar. Naskah dibuat dari template lokal; render menghasilkan video teks/slide animasi sederhana, bukan animasi 3D AI sungguhan. Upload YouTube masih manual.")

if "projects" not in st.session_state:
    st.session_state.projects = []

with st.sidebar:
    st.header("Pengaturan channel")
    channel = st.text_input("Nama channel", "Dunia Ceria Anak")
    style = st.selectbox("Gaya visual", ["3D ceria (konsep)", "Kartun warna-warni", "Edukatif sederhana"])
    daily_target = st.selectbox("Target produksi", [1, 2, 3], index=0)
    st.caption("Target adalah rencana, bukan jaminan kuota render.")

tab1, tab2, tab3, tab4 = st.tabs(["💡 Buat konten", "📚 Proyek", "🎞️ Render MP4", "📖 Panduan"])

with tab1:
    st.subheader("Buat ide dan naskah video")
    c1, c2 = st.columns(2)
    with c1:
        topic = st.selectbox("Tema", ["Berhitung 1–10", "Warna", "Hewan", "Bentuk", "Alfabet", "Kebiasaan baik", "Kebersihan"])
        age = st.selectbox("Usia penonton", ["2–4 tahun", "4–6 tahun", "6–8 tahun"])
    with c2:
        duration = st.selectbox("Durasi video", [30, 60, 90, 120], index=2, format_func=lambda x: f"{x} detik")
        language = st.selectbox("Bahasa", ["Indonesia", "English"])

    title_map = {
        "Berhitung 1–10": "Ayo Berhitung 1 sampai 10!",
        "Warna": "Belajar Mengenal Warna",
        "Hewan": "Mengenal Hewan yang Lucu",
        "Bentuk": "Ayo Kenali Bentuk Geometri",
        "Alfabet": "Bernyanyi Mengenal Alfabet",
        "Kebiasaan baik": "Ayo Belajar Kebiasaan Baik",
        "Kebersihan": "Ayo Jaga Kebersihan"
    }
    if language == "Indonesia":
        title = title_map[topic]
        intro = f"Halo teman-teman! Selamat datang di {channel}. Hari ini kita belajar {topic.lower()}. Yuk, mulai!"
        outro = "Hebat sekali! Terima kasih sudah belajar bersama. Sampai jumpa!"
        if topic == "Berhitung 1–10":
            lines = [f"Angka {i}, ayo sebut bersama!" for i in range(1, 11)]
            lyric = "Satu, dua, tiga, mari berhitung bersama! Empat, lima, enam, kita belajar dengan riang! Tujuh, delapan, sembilan, sepuluh! Hore, kita berhasil!"
        elif topic == "Warna":
            items = ["Merah seperti apel", "Kuning seperti matahari", "Biru seperti langit", "Hijau seperti daun", "Ungu seperti bunga"]
            lines = items
            lyric = "Merah, kuning, biru, hijau, warna indah di sekitarku!"
        elif topic == "Hewan":
            items = ["Kucing berkata meong", "Anjing berkata guk-guk", "Sapi berkata moo", "Bebek berkata kwek-kwek", "Burung bernyanyi cip-cip"]
            lines = items
            lyric = "Ayo kenali hewan, suara mereka menyenangkan!"
        elif topic == "Bentuk":
            lines = ["Lingkaran seperti roda", "Persegi punya empat sisi sama", "Segitiga punya tiga sisi", "Persegi panjang seperti buku"]
            lyric = "Lingkaran, persegi, segitiga, bentuk-bentuk di sekitar kita!"
        elif topic == "Alfabet":
            lines = ["A, B, C, ayo bernyanyi", "D, E, F, belajar lagi", "G, H, I, pintar setiap hari", "J, K, L, hore!"]
            lyric = "A B C D E F G, ayo belajar alfabet lagi!"
        elif topic == "Kebiasaan baik":
            lines = ["Ucapkan tolong saat meminta", "Ucapkan terima kasih", "Berbagi dengan teman", "Minta maaf jika bersalah"]
            lyric = "Tolong, maaf, terima kasih, kata baik setiap hari!"
        else:
            lines = ["Cuci tangan dengan sabun", "Buang sampah di tempatnya", "Sikat gigi pagi dan malam", "Mandi agar tubuh bersih"]
            lyric = "Bersih, sehat, hati gembira, jaga kebersihan bersama!"
    else:
        title = f"Let's Learn: {topic}"
        intro = f"Hello friends! Welcome to {channel}. Today let's learn together!"
        outro = "Great job! Thanks for learning with us. See you next time!"
        lines = ["Let's learn together!", "Look, listen, and say it!", "You are doing great!"]
        lyric = "Learn and play, every day! Clap your hands and sing hooray!"

    if st.button("✨ Buat naskah & storyboard", type="primary", use_container_width=True):
        script = intro + "\n\n" + "\n".join(lines) + "\n\n" + "Lagu: " + lyric + "\n\n" + outro
        count = max(3, min(8, math.ceil(duration / 15)))
        storyboard = []
        for i in range(count):
            text = lines[i % len(lines)]
            storyboard.append({"scene": i+1, "visual": f"Karakter anak/mascot ramah, latar {style.lower()}, objek: {topic.lower()}", "narration": text, "seconds": max(3, duration // count)})
        project = {
            "title": title, "topic": topic, "duration": duration, "age": age,
            "style": style, "script": script, "lyric": lyric,
            "storyboard": storyboard, "status": "Menunggu review", "approved": False
        }
        st.session_state.projects.insert(0, project)
        st.success("Konten berhasil dibuat. Buka tab Proyek untuk meninjau.")
        st.write("**Judul:**", title)
        st.text_area("Naskah", script, height=220)
        st.write("**Lirik lagu (teks konsep, belum menjadi audio):**")
        st.write(lyric)
        st.write("**Storyboard:**")
        st.dataframe(storyboard, use_container_width=True)

with tab2:
    st.subheader("Daftar proyek & persetujuan")
    if not st.session_state.projects:
        st.warning("Belum ada proyek. Buat konten terlebih dahulu di tab pertama.")
    for idx, p in enumerate(st.session_state.projects):
        with st.expander(f"{p['title']} — {p['status']}", expanded=(idx == 0)):
            st.write(f"Topik: {p['topic']} · Durasi: {p['duration']} detik · Usia: {p['age']}")
            st.text_area("Naskah", p["script"], height=160, key=f"script_{idx}")
            st.dataframe(p["storyboard"], use_container_width=True)
            a, b = st.columns(2)
            with a:
                if st.button("✅ Setujui konten", key=f"approve_{idx}", use_container_width=True):
                    p["approved"] = True
                    p["status"] = "Disetujui untuk render"
                    st.rerun()
            with b:
                if st.button("↩️ Kembalikan untuk revisi", key=f"revise_{idx}", use_container_width=True):
                    p["approved"] = False
                    p["status"] = "Perlu revisi"
                    st.rerun()
            st.download_button("⬇️ Unduh naskah TXT", p["script"], file_name="naskah_video.txt", key=f"txt_{idx}")

with tab3:
    st.subheader("Render video MP4 sederhana")
    if not st.session_state.projects:
        st.warning("Buat proyek terlebih dahulu.")
    else:
        choices = [f"{i+1}. {p['title']} ({p['status']})" for i, p in enumerate(st.session_state.projects)]
        selected = st.selectbox("Pilih proyek", range(len(choices)), format_func=lambda i: choices[i])
        p = st.session_state.projects[selected]
        st.write("Status:", p["status"])
        if not p["approved"]:
            st.warning("Konten belum disetujui. Setujui dulu di tab Proyek.")
        else:
            fps = 12
            seconds_per_scene = max(2, p["duration"] // max(1, len(p["storyboard"])))
            total_frames = min(900, p["duration"] * fps)
            st.caption("Render memakai slide bergerak dengan teks dan warna. Tidak memakai foto, suara, atau model 3D eksternal.")
            if st.button("🎬 Render MP4", type="primary"):
                try:
                    W, H = 1280, 720
                    colors = [(35, 92, 170), (235, 140, 55), (75, 155, 115), (135, 95, 180), (210, 100, 125)]
                    frames = []
                    scene_texts = [x["narration"] for x in p["storyboard"]]
                    for frame_no in range(total_frames):
                        scene_idx = min(len(scene_texts)-1, frame_no // max(1, total_frames // len(scene_texts)))
                        t = frame_no / fps
                        im = Image.new("RGB", (W, H), colors[scene_idx % len(colors)])
                        d = ImageDraw.Draw(im)
                        # simple animated bubbles
                        for j in range(12):
                            x = int((j * 117 + t * (25 + j)) % (W + 100)) - 50
                            y = int((j * 71 + (j % 3) * 90) % H)
                            r = 18 + (j % 4) * 8
                            d.ellipse((x-r, y-r, x+r, y+r), fill=(255, 255, 255))
                        try:
                            font_big = ImageFont.truetype("DejaVuSans-Bold.ttf", 58)
                            font_small = ImageFont.truetype("DejaVuSans.ttf", 32)
                        except:
                            font_big = ImageFont.load_default()
                            font_small = ImageFont.load_default()
                        d.rounded_rectangle((90, 190, 1190, 520), radius=45, fill=(255,255,255))
                        text = scene_texts[scene_idx]
                        bbox = d.multiline_textbbox((0,0), text, font=font_big, align="center")
                        tw, th = bbox[2]-bbox[0], bbox[3]-bbox[1]
                        d.multiline_text(((W-tw)//2, 320-th//2), text, font=font_big, fill=(30,45,70), align="center")
                        d.text((90, 80), p["title"][:55], font=font_small, fill=(255,255,255))
                        d.text((90, 620), f"{channel}  •  Belajar sambil bermain", font=font_small, fill=(255,255,255))
                        frames.append(np.array(im))
                    out = tempfile.NamedTemporaryFile(delete=False, suffix=".mp4")
                    out.close()
                    writer = imageio.get_writer(out.name, fps=fps, codec="libx264", quality=7, macro_block_size=16)
                    for fr in frames:
                        writer.append_data(fr)
                    writer.close()
                    with open(out.name, "rb") as f:
                        st.download_button("⬇️ Unduh video MP4", f.read(), file_name="video-anak.mp4", mime="video/mp4")
                    st.video(out.name)
                    st.success("Render selesai. Periksa video sebelum digunakan.")
                except Exception as e:
                    st.error(f"Render gagal: {e}")
                    st.info("Coba lagi dengan durasi lebih pendek atau gunakan browser Chrome terbaru.")

with tab4:
    st.subheader("Panduan penggunaan")
    st.markdown("""
1. Buat konten di tab **Buat konten**.
2. Periksa naskah dan storyboard di tab **Proyek**.
3. Tekan **Setujui konten** jika sudah sesuai.
4. Buka tab **Render MP4** dan buat video.
5. Unduh MP4, lalu unggah sendiri melalui YouTube Studio.
6. Untuk channel anak, pilih pengaturan **Dibuat untuk Anak-anak** jika memang ditujukan untuk anak.

**Batas versi gratis ini**
- Tidak memanggil API AI eksternal; naskah dibuat dari template lokal.
- Belum menghasilkan suara/lagu audio.
- Visual MP4 berupa slide animasi teks, bukan karakter 3D sungguhan.
- Belum mengunggah otomatis ke YouTube. Upload otomatis memerlukan OAuth/API dan pengaturan keamanan tambahan.
- Streamlit Community Cloud dan layanan gratis lain memiliki batas sumber daya serta dapat tidur saat tidak digunakan.
""")
    st.markdown("[Buka YouTube Studio](https://studio.youtube.com)")

st.divider()
st.caption("YouTube AutoPilot AI • Prototipe gratis • Selalu tinjau konten sebelum dipublikasikan.")
