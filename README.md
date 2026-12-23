# Jurnal Serem — YouTube Horror Studio

Studio produksi YouTube faceless untuk cerita horor, mistis, legenda urban, dan misteri Indonesia.

## Format konten
- Shorts: 30–120 detik untuk jangkauan dan pengenalan serial.
- Video panjang: 8–15 menit untuk cerita lengkap dan membangun jam tayang.
- Serial bersambung: karakter dan lokasi konsisten, tiap bagian punya hook dan cliffhanger.

## Alur produksi
1. Buat naskah dan storyboard melalui generator atau Smart Multi-AI.
2. Periksa judul, naskah, deskripsi, dan adegan.
3. Setujui konten sebelum render.
4. Render vertikal MP4 dengan narasi Bahasa Indonesia dan ilustrasi horor 2D.
5. Tinjau hasil, lalu upload atau jadwalkan ke YouTube.

## Visual dan audio
Renderer meminta ilustrasi horor 2D sinematik bernuansa Indonesia. Jika layanan gambar tidak tersedia, renderer memakai ilustrasi fallback lokal bernuansa malam/rumah tua. Adegan diberi gerakan kamera zoom yang halus agar tidak hanya menjadi gambar diam. Ini adalah gerakan kamera pada ilustrasi, bukan animasi karakter 2D frame-by-frame penuh. Narasi menggunakan Edge TTS Bahasa Indonesia.

## Strategi channel
- Sasaran eksperimen: 3–5 Shorts dan 1–2 video panjang per minggu.
- Bangun satu atau dua serial unggulan, misalnya misteri desa, rumah kontrakan, atau perjalanan malam.
- Gunakan cerita orisinal; jangan mengklaim fiksi sebagai kejadian nyata.
- Hindari gore ekstrem dan aset yang melanggar hak cipta.
- Pastikan setiap video memiliki nilai kreatif, bukan sekadar produksi massal template.

## AI provider
Router menggunakan urutan Claude (DataByte) → Gemini → OpenRouter. Simpan API key hanya di Streamlit Secrets atau GitHub Actions Secrets, jangan pernah di-commit ke repository.

## GitHub Actions
Workflow renderer memproses satu job berstatus generated, menyimpan MP4 ke Supabase Storage, lalu workflow publisher berjalan setelah renderer selesai dan mencoba mengunggah job berstatus rendered ke YouTube.

## Catatan
- Periksa hasil render dan metadata sebelum publikasi.
- Workflow success belum tentu berarti video sudah terunggah; pastikan log publisher menampilkan URL YouTube atau ID video.
- Gunakan izin YouTube dan setelan audiens yang sesuai dengan isi sebenarnya.
