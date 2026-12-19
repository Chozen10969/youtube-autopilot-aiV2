# YouTube AutoPilot AI (Android-friendly)

Prototipe Streamlit tanpa API key berbayar.

## Isi
- Generator naskah dan storyboard berbasis template lokal
- Status review/approval
- Render MP4 sederhana dengan slide bergerak dan teks
- Unduh naskah dan MP4

## Batasan
Versi ini belum membuat animasi 3D sungguhan, belum menghasilkan audio/lagu, dan belum upload otomatis ke YouTube. Upload dilakukan manual setelah review. Jangan masukkan API key atau password ke kode publik.

## Deploy gratis
1. Buat repository GitHub bernama `youtube-autopilot-ai`.
2. Unggah `app.py`, `requirements.txt`, dan `.gitignore` ke root repository.
3. Buka https://share.streamlit.io dan login dengan GitHub.
4. Pilih repository, branch `main`, file utama `app.py`.
5. Deploy. Tunggu proses instalasi selesai.

## Jalankan lokal
`pip install -r requirements.txt`
`streamlit run app.py`
