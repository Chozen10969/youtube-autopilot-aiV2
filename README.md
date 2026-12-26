# Musik Anak Ceria — Studio Lagu dan Animasi

Aplikasi Streamlit untuk membuat konsep lagu anak Bahasa Indonesia, meninjau lirik, merender video sederhana, lalu mengunggahnya ke YouTube secara manual.

## Alur penggunaan
1. Buat lirik dan storyboard dengan AI.
2. Periksa dan edit judul, lirik, serta deskripsi.
3. Setujui lirik sebelum proses render.
4. Render video MP4 dengan suara AI, iringan sintetis, dan visual dekoratif bergerak.
5. Tonton hasilnya, unduh MP4, lalu gunakan bagian YouTube untuk upload atau menjadwalkan publikasi setelah menyatakan sudah memeriksa konten dan setelan audiens.

## Kemampuan dan batasan saat ini
- AI menghasilkan lirik orisinal dan storyboard sederhana.
- Suara menggunakan Edge TTS Bahasa Indonesia yang membacakan lirik; belum menyanyikan lagu secara natural.
- Musik pengiring berupa melodi sintetis sederhana, bukan aransemen instrumen profesional.
- Visual saat ini berupa dekorasi 2D bergerak dan teks lirik, belum animasi karakter frame-by-frame.
- Upload YouTube dilakukan atas tindakan manual pengguna. Tidak ada workflow GitHub Actions otomatis untuk membuat atau mengunggah video.

## AI provider
- FreeLLMAPI (opsional) menjadi provider pertama melalui endpoint OpenAI-compatible yang dapat dijangkau GitHub Actions.
- Fallback langsung: Claude (DataByte) → Gemini → OpenRouter.
- Untuk FreeLLMAPI, atur `FREELLMAPI_API_KEY` dan `FREELLMAPI_BASE_URL` di GitHub Actions Secrets. URL harus dapat dijangkau runner; `localhost` HP tidak dapat digunakan.

## Konfigurasi
Simpan kredensial hanya pada Streamlit Secrets. Jangan pernah memasukkan API key, OAuth secret, atau Supabase service-role key ke file repository.

Bagian yang diperlukan antara lain:
- `[youtube]`: `client_id`, `client_secret`, `redirect_uri`
- `[ai]`: API key dan model untuk provider AI yang digunakan
- `[supabase]`: `url` dan `service_role_key` untuk penyimpanan token OAuth

Pastikan Redirect URI di Google Cloud sama persis dengan alamat aplikasi yang dikonfigurasi.

## Privasi dan audiens
Sebelum upload, periksa konten dan pilih deklarasi apakah video memang dibuat khusus untuk anak-anak. Pilihan ini harus mencerminkan isi video yang sebenarnya.
