# Musik Anak AutoPilot — GitHub Actions

Workflow ini membuat lirik dan storyboard lagu anak berbahasa Indonesia, lalu menyimpan aset tinjauan privat ke bucket Supabase Storage autopilot-videos. Workflow tidak menerbitkan video ke YouTube.

## GitHub Actions secrets
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- CLAUDE_API_KEY (DataByte AI Gateway; prioritas)
- GEMINI_API_KEY (fallback opsional)
- OPENROUTER_API_KEY (fallback opsional)
- FAL_KEY (wajib untuk render Wan 2.2 cloud)

DataByte dipanggil melalui endpoint kompatibel OpenAI https://ai.databyte.co.id/gateway/v1/chat/completions dengan model anthropic/claude-sonnet-5.5. Jangan gunakan URL localhost OmniRoute di GitHub Actions karena runner tidak dapat mengakses localhost HP Android.

## Jadwal
Lima slot per hari: 08.00, 11.00, 14.00, 17.00, dan 20.00 WIB. Cron GitHub dapat berjalan terlambat saat antrean platform padat. Workflow juga bisa dijalankan manual.

## Wan 2.2 cloud video
Renderer menggunakan fal.ai dengan endpoint Wan 2.2 A14B Text-to-Video. Tambahkan secret GitHub bernama FAL_KEY dari dashboard fal.ai. Kunci hanya disimpan di GitHub Secrets, jangan dimasukkan ke source code atau Streamlit Secrets.
- Mode default: WAN22_RESOLUTION=480p, WAN22_MAX_SCENES=6.
- Setiap adegan dibuat sekitar 5 detik, lalu klip disambung dan diulang seperlunya agar mengikuti durasi audio.
- Estimasi biaya publik: sekitar US$0,04/detik pada 480p atau US$0,08/detik pada 720p. Enam adegan sekitar 30 detik berarti kira-kira US$1,20 per job pada 480p, sebelum pajak/biaya lain. Periksa saldo dan harga akun fal sebelum menjalankan workflow.
- Penting: halaman resmi fal menyatakan endpoint Wan 2.2 A14B ini dijadwalkan dihapus pada 4 Januari 2027. Endpoint disimpan dalam WAN22_ENDPOINT agar bisa diganti, tetapi setelah tanggal itu perlu migrasi ke model pengganti jika endpoint sudah tidak tersedia.

## Hasil render
Setiap job menghasilkan:
- jobs/{job_id}/kids-lyric-demo.mp3 — pratinjau suara bahasa Indonesia.
- jobs/{job_id}/kids-review-16x9.mp4 — video horizontal YouTube (960×540).
- jobs/{job_id}/kids-review-9x16.mp4 — video vertikal Shorts (540×960).
- jobs/{job_id}/kids-review.mp4 — alias lama untuk video horizontal.

Kedua rasio memakai adegan animasi yang dibuat Wan 2.2, dengan audio pratinjau yang sama. Semua file tetap privat dan status job menjadi needs_review. Versi vertikal dibuat dengan crop dari master horizontal; periksa framing karakter sebelum dipakai.

## Batasan audio — penting
Edge TTS gratis (id-ID-GadisNeural) disetel dengan kecepatan dan nada yang lebih ceria, tetapi tetap membaca lirik; bukan bernyanyi dan tidak membuat aransemen musik. Vokal nyanyian sungguhan memerlukan model atau layanan pembuat musik/nyanyian tersendiri. Jangan menyebut pratinjau ini sebagai lagu vokal bernyanyi. Runner GitHub Actions yang digunakan tidak menyediakan GPU khusus; menjalankan model singing penuh di runner ini tidak diasumsikan gratis atau andal.

## Publikasi
Workflow ini hanya membuat draf untuk ditinjau. Tidak ada upload YouTube otomatis. Periksa audio dan kedua rasio video sebelum langkah publikasi terpisah.
