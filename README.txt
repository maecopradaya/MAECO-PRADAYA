MAECO - SISTEM PENGATUR PRODUKSI DAN DAYA LISTRIK BENGKEL BATIK

FITUR UTAMA:
1. Sistem autentikasi (Masuk & Daftar Akun Bengkel Baru) berbasis database SQLite (maeco.db) dengan enkripsi kata sandi PBKDF2-SHA256.
2. Penyimpanan data terpisah per akun bengkel (pesanan, alat listrik, kapasitas daya PLN, dan riwayat tagihan).
3. Tampilan responsif untuk telepon seluler dengan bilah pilihan di bagian bawah layar.
4. Pencatatan pesanan melalui rekaman suara dan pesan suara WhatsApp.
5. Identifikasi daya listrik peralatan bengkel melalui kamera atau unggahan foto.
6. Alarm pengingat pergantian alat dengan uji bunyi dan ekspor ke kalender ponsel.
7. Riwayat tagihan listrik bulanan dan akumulasi penghematan biaya.
8. Kartu kerja harian berukuran A4 siap cetak untuk ditempel pada ruang produksi.

AKUN DEMO BAWAAN:
Username   : demo
Kata Sandi : maeco123

CARA MENJALANKAN:
pip install -r requirements.txt
streamlit run app.py
