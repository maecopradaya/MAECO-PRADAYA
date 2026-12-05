"""
Model demonstrasi berbasis data sintetis.
Ganti dengan data aktual UMKM jika sudah tersedia.
"""

import re
import numpy as np
from sklearn.ensemble import RandomForestRegressor

JENIS = [
    "Batik Cap",
    "Batik Tulis",
    "Sablon/Printing"
]

TAHAP = {
    "Batik Cap": [
        ("Persiapan malam", "Kompor malam", 800, 1.0, 1),
        ("Pengecapan", "—", 0, 0.8, 2),
        ("Pewarnaan", "Pompa air", 300, 0.7, 2),
        ("Pengeringan/curing", "Oven curing", 1500, 0.6, 1),
        ("Finishing", "—", 0, 0.5, 2)
    ],
    "Batik Tulis": [
        ("Persiapan malam", "Kompor malam", 800, 1.0, 1),
        ("Pencantingan", "—", 0, 2.0, 2),
        ("Pewarnaan", "Pompa air", 300, 1.0, 2),
        ("Pengeringan/curing", "Oven curing", 1500, 0.7, 1),
        ("Finishing", "—", 0, 0.6, 2)
    ],
    "Sablon/Printing": [
        ("Persiapan bahan", "—", 0, 0.5, 1),
        ("Printing", "—", 0, 1.0, 2),
        ("Pengeringan/curing", "Oven curing", 1500, 0.8, 1),
        ("Finishing", "—", 0, 0.4, 1)
    ]
}


def _train():
    rng = np.random.default_rng(42)
    X = []
    y = []
    factor = [1.0, 1.8, 0.75]

    for idx in range(3):
        for qty in range(10, 1001, 10):
            X.append([idx, qty])
            y.append(
                0.35 +
                factor[idx] * (qty / 100) * 1.2 +
                rng.normal(0, 0.08)
            )

    model = RandomForestRegressor(n_estimators=80, random_state=42)
    return model.fit(np.array(X), np.array(y))


MODEL = _train()


def prediksi_durasi(jenis, kuantitas):
    if jenis not in JENIS:
        raise ValueError(f"Jenis produksi '{jenis}' tidak tersedia.")

    idx = JENIS.index(jenis)
    scale = max(
        0.2,
        float(MODEL.predict(np.array([[idx, int(kuantitas)]]))[0])
    )

    hasil = []
    for name, machine, watt, base, workers in TAHAP[jenis]:
        durasi = max(0.5, round(base * scale, 2))
        hasil.append((name, machine, watt, durasi, workers))

    return hasil


def ekstrak_pesanan_dari_teks(teks):
    """
    Parser cerdas ringan untuk mendemonstrasikan ekstraksi input teks/suara WhatsApp
    menjadi data pesanan terstruktur di antarmuka MAECO.
    """
    teks_lower = teks.lower()
    hasil = []

    pola = [
        (r"(\d+)\s*(?:potong|pcs|kain|meter)?\s*batik\s*cap", "Batik Cap", 75000),
        (r"(\d+)\s*(?:potong|pcs|kain|meter)?\s*batik\s*tulis", "Batik Tulis", 185000),
        (r"(\d+)\s*(?:potong|pcs|kain|meter)?\s*(?:sablon|printing)", "Sablon/Printing", 55000),
    ]

    for pattern, jenis, default_price in pola:
        matches = re.findall(pattern, teks_lower)
        for m in matches:
            qty = int(m)
            if qty > 0:
                hasil.append({
                    "Jenis": jenis,
                    "Kuantitas": qty,
                    "Satuan": "meter" if "meter" in teks_lower else "potong",
                    "Harga Jual": default_price
                })

    return hasil
