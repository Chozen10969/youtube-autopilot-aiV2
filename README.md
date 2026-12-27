# Musik Anak Ceria — Studio Lagu dan Animasi

Aplikasi Streamlit untuk membuat konsep lagu anak Bahasa Indonesia, meninjau lirik, merender video sederhana, lalu mengunggahnya ke YouTube secara manual.

## Alur penggunaan
1. Buat lirik dan storyboard dengan AI.
2. Periksa dan edit judul, lirik, serta deskripsi.
3. Setujui lirik sebelum proses render.
4. Render video MP4 dengan suara AI, iringan sintetis, dan visual dekoratif bergerak.
5. Tonton hasilnya, unduh MP4, lalu gunakan bagian YouTube untuk upload atau menjadwalkan publikasi setelah menyatakan sudah memeriksa konten dan setelan audiens.

## Mesin animasi Wan 2.2 cloud
- Worker GitHub Actions dapat memakai Wan 2.2 A14B melalui fal.ai (`FAL_KEY` di GitHub Secrets).
- Video dibuat dari storyboard menjadi beberapa klip pendek, lalu disambung dan disesuaikan dengan audio.
- Output horizontal dan vertikal disimpan privat di Supabase untuk ditinjau.
- API Wan 2.2 fal.ai berbayar per detik; konfigurasi awal 480p dan maksimal 6 adegan. Endpoint model yang dipakai dijadwalkan dihapus 4 Januari 2027, sehingga perlu migrasi setelah tanggal tersebut.

## Kemampuan dan batasan saat ini
- AI menghasilkan lirik orisinal dan storyboard sederhana.
- Suara menggunakan Edge TTS Bahasa Indonesia yang membacakan lirik; belum menyanyikan lagu secara natural.
- Musik pengiring berupa melodi sintetis sederhana, bukan aransemen instrumen profesional.
- Visual saat ini berupa dekorasi 2D bergerak dan teks lirik, belum animasi karakter frame-by-frame.
- Upload YouTube dilakukan atas tindakan manual pengguna. Tidak ada workflow GitHub Actions otomatis untuk membuat atau mengunggah video.

## Konfigurasi
Simpan kredensial hanya pada Streamlit Secrets. Jangan pernah memasukkan API key, OAuth secret, atau Supabase service-role key ke file repository.

Bagian yang diperlukan antara lain:
- `[youtube]`: `client_id`, `client_secret`, `redirect_uri`
- `[ai]`: API key dan model untuk provider AI yang digunakan
- `[supabase]`: `url` dan `service_role_key` untuk penyimpanan token OAuth

Pastikan Redirect URI di Google Cloud sama persis dengan alamat aplikasi yang dikonfigurasi.

## Privasi dan audiens
Sebelum upload, periksa konten dan pilih deklarasi apakah video memang dibuat khusus untuk anak-anak. Pilihan ini harus mencerminkan isi video yang sebenarnya.
