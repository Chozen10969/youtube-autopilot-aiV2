# Musik Anak AutoPilot — GitHub Actions

Workflow ini membuat lirik dan storyboard lagu anak berbahasa Indonesia, lalu menyimpan aset tinjauan privat ke bucket Supabase Storage autopilot-videos. Workflow tidak menerbitkan video ke YouTube.

## GitHub Actions secrets
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- FREELLMAPI_API_KEY (opsional; token terpadu dari dashboard FreeLLMAPI)
- FREELLMAPI_BASE_URL (opsional; URL server FreeLLMAPI yang dapat dijangkau GitHub Actions, wajib berakhir dengan `/v1` atau akan ditambahkan otomatis)
- CLAUDE_API_KEY (DataByte AI Gateway; fallback langsung)
- GEMINI_API_KEY (fallback opsional)
- OPENROUTER_API_KEY (fallback opsional)

FreeLLMAPI dipanggil melalui endpoint OpenAI-compatible `/v1/chat/completions` dengan model `auto` secara default. FreeLLMAPI menjadi provider pertama, lalu fallback langsung Claude (DataByte) → Gemini → OpenRouter. Untuk GitHub Actions, `FREELLMAPI_BASE_URL` harus berupa alamat server yang dapat dijangkau runner (misalnya host publik HTTPS). Jangan gunakan `localhost` atau IP lokal HP Android karena runner GitHub tidak dapat mengaksesnya. Simpan token terpadu di `FREELLMAPI_API_KEY`; jangan masukkan key ke kode.

## Jadwal
Lima slot per hari: 08.00, 11.00, 14.00, 17.00, dan 20.00 WIB. Cron GitHub dapat berjalan terlambat saat antrean platform padat. Workflow juga bisa dijalankan manual.

## Hasil render
Setiap job menghasilkan:
- jobs/{job_id}/kids-lyric-demo.mp3 — pratinjau suara bahasa Indonesia.
- jobs/{job_id}/kids-review-16x9.mp4 — video horizontal YouTube (960×540).
- jobs/{job_id}/kids-review-9x16.mp4 — video vertikal Shorts (540×960).
- jobs/{job_id}/kids-review.mp4 — alias lama untuk video horizontal.

Kedua video menggunakan audio yang sama, tiga karakter kartun 2D orisinal, latar warna-warni yang berganti, kartu lirik, dan gerakan karakter yang mengikuti tempo/BPM lagu. Semua file tetap privat dan status job menjadi needs_review.

## Batasan audio — penting
Edge TTS gratis (id-ID-GadisNeural) disetel dengan kecepatan dan nada yang lebih ceria, tetapi tetap membaca lirik; bukan bernyanyi dan tidak membuat aransemen musik. Vokal nyanyian sungguhan memerlukan model atau layanan pembuat musik/nyanyian tersendiri. Jangan menyebut pratinjau ini sebagai lagu vokal bernyanyi. Runner GitHub Actions yang digunakan tidak menyediakan GPU khusus; menjalankan model singing penuh di runner ini tidak diasumsikan gratis atau andal.

## Publikasi
Workflow ini hanya membuat draf untuk ditinjau. Tidak ada upload YouTube otomatis. Periksa audio dan kedua rasio video sebelum langkah publikasi terpisah.
