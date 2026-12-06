import re
import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestRegressor

JENIS = [
    "Batik Cap",
    "Batik Tulis",
    "Sablon/Printing"
]

TAHAP = {
    "Batik Cap": [
        ("Persiapan Malam", "Kompor Malam", 800, 1.0, 1),
        ("Pengecapan", "Meja Cap", 0, 0.8, 2),
        ("Pewarnaan", "Pompa Air", 300, 0.7, 2),
        ("Pengeringan", "Oven Pengering", 1500, 0.6, 1),
        ("Penyelesaian Akhir", "Meja Lipat", 0, 0.5, 2)
    ],
    "Batik Tulis": [
        ("Persiapan Malam", "Kompor Malam", 800, 1.0, 1),
        ("Pencantingan", "Gawangan", 0, 2.0, 2),
        ("Pewarnaan", "Pompa Air", 300, 1.0, 2),
        ("Pengeringan", "Oven Pengering", 1500, 0.7, 1),
        ("Penyelesaian Akhir", "Meja Lipat", 0, 0.6, 2)
    ],
    "Sablon/Printing": [
        ("Persiapan Bahan", "Meja Kerja", 0, 0.5, 1),
        ("Penyablonan", "Meja Sablon", 0, 1.0, 2),
        ("Pengeringan", "Oven Pengering", 1500, 0.8, 1),
        ("Penyelesaian Akhir", "Meja Lipat", 0, 0.4, 1)
    ]
}

PROFIL_ALAT_FOTO = [
    {"nama": "Kompor Malam Listrik", "daya": 800, "tahap": "Persiapan Malam", "keterangan": "Pemanas malam batik standar bengkel"},
    {"nama": "Oven Pengering Kain", "daya": 1500, "tahap": "Pengeringan", "keterangan": "Pengering kain batik berdaya tinggi"},
    {"nama": "Pompa Air Pewarnaan", "daya": 300, "tahap": "Pewarnaan", "keterangan": "Pompa sirkulasi bak pewarnaan dan pencucian"},
    {"nama": "Setrika Uap Penyelesaian", "daya": 1000, "tahap": "Penyelesaian Akhir", "keterangan": "Setrika pelicin kain batik siap kemas"},
    {"nama": "Mesin Pemotong Kain", "daya": 250, "tahap": "Persiapan Bahan", "keterangan": "Pemotong pola kain lembaran"}
]


def _train():
    rng = np.random.default_rng(42)
    X, y = [], []
    factor = [1.0, 1.8, 0.75]

    for idx in range(3):
        for qty in range(10, 1001, 10):
            X.append([idx, qty])
            y.append(0.35 + factor[idx] * (qty / 100) * 1.2 + rng.normal(0, 0.08))

    model = RandomForestRegressor(n_estimators=80, random_state=42)
    return model.fit(np.array(X), np.array(y))


MODEL = _train()


def prediksi_durasi(jenis, kuantitas, daftar_alat=None):
    if jenis not in JENIS:
        raise ValueError(f"Jenis produksi '{jenis}' tidak tersedia.")

    idx = JENIS.index(jenis)
    scale = max(0.2, float(MODEL.predict(np.array([[idx, int(kuantitas)]]))[0]))

    daya_kustom = {}
    if daftar_alat:
        for item in daftar_alat:
            daya_kustom[item["nama"]] = int(item["daya"])

    hasil = []
    for name, machine, watt, base, workers in TAHAP[jenis]:
        durasi = max(0.5, round(base * scale, 2))
        watt_aktif = watt
        if machine == "Kompor Malam" and "Kompor Malam Listrik" in daya_kustom:
            watt_aktif = daya_kustom["Kompor Malam Listrik"]
        elif machine == "Oven Pengering" and "Oven Pengering Kain" in daya_kustom:
            watt_aktif = daya_kustom["Oven Pengering Kain"]
        elif machine == "Pompa Air" and "Pompa Air Pewarnaan" in daya_kustom:
            watt_aktif = daya_kustom["Pompa Air Pewarnaan"]
        hasil.append((name, machine, watt_aktif, durasi, workers))

    return hasil


def _konversi_kata_bilangan(teks):
    satuan = {
        "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
        "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
        "sepuluh": 10, "sebelas": 11, "seratus": 100
    }
    hasil_teks = teks.lower()
    for kata_puluh, nilai_puluh in satuan.items():
        if nilai_puluh in range(2, 10):
            for kata_sat, nilai_sat in satuan.items():
                if nilai_sat in range(1, 10):
                    hasil_teks = re.sub(
                        rf"\b{kata_puluh}\s+puluh\s+{kata_sat}\b",
                        str(nilai_puluh * 10 + nilai_sat),
                        hasil_teks
                    )
            hasil_teks = re.sub(
                rf"\b{kata_puluh}\s+puluh\b",
                str(nilai_puluh * 10),
                hasil_teks
            )
    for kata, nilai in satuan.items():
        hasil_teks = re.sub(rf"\b{kata}\b", str(nilai), hasil_teks)
    return hasil_teks


def ekstrak_pesanan_dari_teks(teks):
    teks_norm = _konversi_kata_bilangan(teks)
    hasil = []

    # Deteksi tenggat waktu (contoh: "3 hari lagi" atau "deadline 3 hari")
    deadline_days = 2
    m_hari = re.search(r"(\d+)\s*hari", teks_norm)
    if m_hari:
        deadline_days = max(1, int(m_hari.group(1)))

    # Deteksi harga jual per potong (contoh: "harga 75 ribu" atau "harga 75000")
    custom_price = None
    m_harga = re.search(r"harga(?:\s+jual)?(?:\s+per\s+potong)?\s*(?:rp\.?\s*)?(\d+(?:[.,]\d+)?)\s*(ribu|rb)?", teks_norm)
    if m_harga:
        angka_str = m_harga.group(1).replace(".", "").replace(",", "")
        angka_val = int(angka_str)
        if m_harga.group(2):
            angka_val *= 1000
        custom_price = angka_val

    pola = [
        (r"(\d+)\s*(?:potong|lembar|kain|meter)?\s*batik\s*cap", "Batik Cap", 75000),
        (r"(\d+)\s*(?:potong|lembar|kain|meter)?\s*batik\s*tulis", "Batik Tulis", 185000),
        (r"(\d+)\s*(?:potong|lembar|kain|meter)?\s*(?:sablon|printing)", "Sablon/Printing", 55000),
    ]

    for pattern, jenis, default_price in pola:
        matches = re.findall(pattern, teks_norm)
        for m in matches:
            qty = int(m)
            if qty > 0:
                hasil.append({
                    "Jenis": jenis,
                    "Kuantitas": qty,
                    "Satuan": "meter" if "meter" in teks_norm else "potong",
                    "Harga Jual": custom_price if custom_price is not None else default_price,
                    "Deadline Hari": deadline_days
                })

    return hasil


def analisis_foto_alat(uploaded_file):
    nama_berkas = getattr(uploaded_file, "name", "").lower()
    if "oven" in nama_berkas or "pengering" in nama_berkas:
        return PROFIL_ALAT_FOTO[1]
    if "pompa" in nama_berkas or "air" in nama_berkas:
        return PROFIL_ALAT_FOTO[2]
    if "setrika" in nama_berkas:
        return PROFIL_ALAT_FOTO[3]
    if "kompor" in nama_berkas or "malam" in nama_berkas:
        return PROFIL_ALAT_FOTO[0]

    try:
        gambar = Image.open(uploaded_file).convert("RGB").resize((64, 64))
        arr = np.array(gambar, dtype=float)
        kecerahan = float(arr.mean())
        dominan_merah = float(arr[:, :, 0].mean() - arr[:, :, 2].mean())
        if kecerahan > 155:
            return PROFIL_ALAT_FOTO[1]
        if dominan_merah > 12:
            return PROFIL_ALAT_FOTO[0]
        return PROFIL_ALAT_FOTO[2]
    except Exception:
        return PROFIL_ALAT_FOTO[0]
