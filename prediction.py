import re
import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestRegressor
import os
import json
import requests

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
    """
    Membaca foto label alat listrik menggunakan Gemini Vision.
    """

    import os
    import json
    import base64
    import requests
    from io import BytesIO

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "API Key Gemini belum dipasang. "
            "Atur GEMINI_API_KEY terlebih dahulu."
        )

    # Samakan dengan model yang berhasil pada test_gemini.py
    model = "gemini-3.5-flash-lite"

    # Membaca foto
    uploaded_file.seek(0)
    image_bytes = uploaded_file.getvalue()

    if not image_bytes:
        raise ValueError("Foto yang diunggah kosong.")

    # Kompresi gambar, samakan dengan pengujian
    try:
        gambar = Image.open(BytesIO(image_bytes)).convert("RGB")
        gambar.thumbnail((768, 768))

        buffer = BytesIO()
        gambar.save(
            buffer,
            format="JPEG",
            quality=65,
            optimize=True
        )

        image_bytes = buffer.getvalue()

    except Exception:
        raise ValueError("Format foto tidak dapat dibaca.")

    image_base64 = base64.b64encode(
        image_bytes
    ).decode("utf-8")

    # Instruksi AI
    prompt = """
Kamu adalah AI pembaca label spesifikasi alat listrik.

Baca informasi pada label di gambar.

Identifikasi:
1. Nama alat.
2. Daya dalam Watt.
3. Tegangan dalam Volt.
4. Arus dalam Ampere.
5. Tahap produksi batik yang sesuai.
6. Keterangan singkat alat.

Aturan:
- Gunakan angka yang benar-benar terlihat pada label.
- Jangan mengarang nilai spesifikasi.
- Jika nilai tidak terbaca, isi null.
- Nama alat yang tidak diketahui isi "Alat tidak teridentifikasi".
- Tegangan dan arus harus berupa angka saja.
- Daya harus berupa angka saja.

Pilih salah satu tahap berikut:
Persiapan Malam, Pengecapan, Pencantingan,
Pewarnaan, Pengeringan, Persiapan Bahan,
Penyelesaian Akhir.

Balas hanya dengan JSON:
{
    "nama": "Nama alat",
    "daya": 500,
    "tegangan": 220,
    "arus": 3.5,
    "tahap": "Persiapan Malam",
    "keterangan": "Keterangan alat"
}
"""

    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{model}:generateContent"
    )

    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {
                    "inline_data": {
                        "mime_type": "image/jpeg",
                        "data": image_base64
                    }
                }
            ]
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 300
        }
    }

    # Mengirim foto ke Gemini
    try:
        response = requests.post(
            url,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key
            },
            json=payload,
            timeout=(15, 60)
        )

    except requests.exceptions.Timeout:
        raise ValueError(
            "Gemini membutuhkan waktu terlalu lama. "
            "Silakan coba kembali."
        )

    except requests.exceptions.ConnectionError:
        raise ValueError(
            "Tidak dapat terhubung ke server Gemini. "
            "Periksa koneksi internet."
        )

    except requests.exceptions.RequestException as e:
        raise ValueError(
            f"Terjadi masalah saat menghubungi Gemini: {str(e)}"
        )

    if response.status_code != 200:
        raise ValueError(
            f"Gagal menghubungi Gemini: {response.text[:500]}"
        )

    # Mengambil hasil AI
    try:
        hasil_api = response.json()
        teks = hasil_api["candidates"][0]["content"]["parts"][0]["text"]
        hasil = json.loads(teks)

    except (
        KeyError,
        IndexError,
        TypeError,
        json.JSONDecodeError
    ):
        raise ValueError(
            "AI tidak berhasil membaca spesifikasi pada foto."
        )

    # Mengolah angka hasil pembacaan AI
    def konversi_angka(nilai):
        if nilai is None:
            return None

        try:
            angka = float(str(nilai).replace(",", "."))
            return angka if angka > 0 else None
        except (ValueError, TypeError):
            return None

    nama = str(
        hasil.get("nama") or "Alat tidak teridentifikasi"
    ).strip()

    daya = konversi_angka(hasil.get("daya"))
    tegangan = konversi_angka(hasil.get("tegangan"))
    arus = konversi_angka(hasil.get("arus"))

    if daya is not None:
        daya = int(daya) if daya.is_integer() else daya

    tahap_tersedia = [
        "Persiapan Malam",
        "Pengecapan",
        "Pencantingan",
        "Pewarnaan",
        "Pengeringan",
        "Persiapan Bahan",
        "Penyelesaian Akhir"
    ]

    tahap_ai = str(
        hasil.get("tahap") or ""
    ).strip()

    tahap = (
        tahap_ai
        if tahap_ai in tahap_tersedia
        else "Belum ditentukan"
    )

    return {
        "nama": nama,
        "daya": daya,
        "tegangan": tegangan,
        "arus": arus,
        "tahap": tahap,
        "keterangan": hasil.get("keterangan")
        or "Hasil pembacaan AI"
    }
