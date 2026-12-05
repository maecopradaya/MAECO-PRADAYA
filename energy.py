import pandas as pd


def hitung_batas_watt(kapasitas_va, faktor_daya, margin_aman=0.90):
    return int(kapasitas_va * faktor_daya * margin_aman)


def buat_profil_beban(hasil, jam_mulai, jam_selesai):
    if hasil is None or hasil.empty:
        return pd.DataFrame(columns=["Waktu", "Daya (Watt)"])
    start = jam_mulai.hour * 60 + jam_mulai.minute
    finish = jam_selesai.hour * 60 + jam_selesai.minute
    rows = []
    for minute in range(start, finish, 30):
        active = hasil[(hasil["Mulai Menit"] <= minute) & (hasil["Selesai Menit"] > minute)]
        rows.append({
            "Waktu": f"{minute // 60:02d}:{minute % 60:02d}",
            "Daya (Watt)": int(active["Daya (Watt)"].sum())
        })
    return pd.DataFrame(rows)


def buat_profil_baseline_tanpa_optimasi(df_ops, jam_mulai, jam_selesai):
    """
    Simulasi kondisi bengkel konvensional (tanpa penjadwalan MAECO):
    pekerja cenderung menyalakan pemanas/mesin secara paralel di awal shift.
    """
    if df_ops is None or df_ops.empty:
        return pd.DataFrame(columns=["Waktu", "Daya Baseline (Watt)"])

    start = jam_mulai.hour * 60 + jam_mulai.minute
    finish = jam_selesai.hour * 60 + jam_selesai.minute

    sim_rows = []
    for _, r in df_ops.iterrows():
        watt = int(r["Daya (Watt)"])
        if watt > 0:
            dur_min = max(30, int(round(float(r["Durasi (Jam)"]) * 60)))
            sim_rows.append((start, start + dur_min, watt))

    rows = []
    for minute in range(start, finish, 30):
        total_w = sum(w for s, e, w in sim_rows if s <= minute < e)
        rows.append({
            "Waktu": f"{minute // 60:02d}:{minute % 60:02d}",
            "Daya Baseline (Watt)": int(total_w)
        })
    return pd.DataFrame(rows)
