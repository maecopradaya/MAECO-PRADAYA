MAECO - SMART BATIK PRODUCTION OPTIMIZER (UPGRADED DASHBOARD)

PEMBARUAN UTAMA:
1. Folder konfigurasi tema diperbaiki menjadi '.streamlit/config.toml' agar palet warna otomatis aktif saat deploy di Streamlit Cloud.
2. Executive Dashboard dilengkapi 4 kartu KPI elevated, grafik perbandingan Beban Terjadwal vs. Tanpa Optimasi (Before/After), distribusi energi per mesin, Gantt Chart interaktif, serta panel status MAECO Smart Power Box & pratinjau pesan WhatsApp Gateway.
3. Halaman Input Produksi dilengkapi Simulasi AI Parser (ekstraksi pesan teks/WA menjadi data pesanan otomatis).
4. Halaman Jadwal & Energi dilengkapi tombol ekspor JSON siap kirim ke ESP32 Smart Power Box.

CARA MENJALANKAN LOKAL:
1. Ekstrak ZIP ini.
2. Buka terminal di folder proyek.
3. Jalankan: pip install -r requirements.txt
4. Jalankan: streamlit run app.py
