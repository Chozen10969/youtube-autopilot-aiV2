# Musik Anak Ceria — Studio Lagu dan Animasi

Studio produksi lagu anak Bahasa Indonesia dengan lirik orisinal, suara AI, musik pengiring, dan animasi kartun 2D.

## Mesin video gratis (default AutoPilot V2)

- Renderer lokal memakai Pillow untuk menggambar karakter dan adegan 2D, lalu FFmpeg untuk membuat MP4.
- Pemeran campuran konsisten: panda, anak kartun, dan kelinci.
- Gerakan sederhana berulang: badan memantul, tangan melambai, kaki bergerak, ekspresi/mulut berubah.
- Lirik tampil sebagai teks dan latar berganti secara berkala.
- Menghasilkan format YouTube 16:9 (960x540) dan Shorts 9:16 (540x960).
- Worker GitHub Actions menggunakan `AUTOPILOT_VIDEO_PROVIDER=local`; tidak memanggil Wan 2.2, fal.ai, atau API video berbayar.
- File MP4 dan MP3 disimpan privat di bucket Supabase `autopilot-videos` untuk ditinjau. Tidak ada upload YouTube otomatis dari worker render.

## Jalankan uji renderer tanpa API AI

1. Buka GitHub → Actions → **Kids Music AutoPilot**.
2. Pilih **Run workflow**.
3. Pilih mode **render-test**.
4. Jalankan workflow dan periksa langkah **Smoke test both video formats**.

Mode ini membuat audio uji lokal, merender dua format, dan memeriksa file MP4. Mode `full` tetap membuat job baru, memerlukan kredensial AI dan Supabase, lalu merender aset privat.

## Batasan

- Render video tidak memakai kredit video AI, tetapi memakai waktu komputasi GitHub Actions.
- Visual adalah animasi 2D berbasis bentuk/vektor yang digambar per frame, bukan video generatif 3D.
- Gerakan bersifat sederhana dan berulang, bukan lip-sync presisi atau koreografi kompleks.
- Edge TTS membacakan lirik; belum menghasilkan penyanyi yang benar-benar bernyanyi. Musik pengiring sintetis tetap sederhana.
- Periksa hasil dan deklarasi audiens sebelum mengunggah ke YouTube.

## Dependensi

Pillow untuk gambar, imageio-ffmpeg untuk FFmpeg, Edge TTS untuk suara, dan Supabase untuk penyimpanan. Tidak diperlukan `FAL_KEY` atau paket fal-client untuk jalur render lokal.
