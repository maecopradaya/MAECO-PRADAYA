def hitung_ekonomi(
    pesanan,
    hasil,
    tarif_kwh,
    jumlah_pekerja,
    upah_per_pekerja=100000,
    biaya_bahan_per_unit=25000
):
    revenue = (
        int((pesanan["Kuantitas"] * pesanan["Harga Jual"]).sum())
        if not pesanan.empty else 0
    )

    total_qty = int(pesanan["Kuantitas"].sum()) if not pesanan.empty else 0

    energy = (
        float((hasil["Daya (Watt)"] * hasil["Durasi Terjadwal (Jam)"]).sum() / 1000)
        if hasil is not None and not hasil.empty else 0.0
    )

    electricity = energy * int(tarif_kwh)
    wages = int(jumlah_pekerja) * int(upah_per_pekerja)
    materials = total_qty * int(biaya_bahan_per_unit)

    profit = revenue - electricity - wages - materials
    margin_pct = (profit / revenue * 100) if revenue > 0 else 0.0
    listrik_per_unit = (electricity / total_qty) if total_qty > 0 else 0.0
    modal_per_unit = ((electricity + wages + materials) / total_qty) if total_qty > 0 else 0.0

    return {
        "Pendapatan": revenue,
        "Total Unit": total_qty,
        "Energi (kWh)": energy,
        "Biaya Listrik": electricity,
        "Upah Harian": wages,
        "Biaya Bahan": materials,
        "Estimasi Profit": profit,
        "Margin (%)": margin_pct,
        "Listrik per Unit": listrik_per_unit,
        "Modal per Unit": modal_per_unit
    }
