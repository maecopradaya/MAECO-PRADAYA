import math
import pandas as pd


def fmt_jam(total_menit):
    total_menit = int(total_menit) % 1440
    jam = total_menit // 60
    menit = total_menit % 60
    return f"{jam:02d}:{menit:02d}"


def buat_jadwal_produksi(
    df_ops,
    batas_watt,
    sumber_daya,
    jam_mulai,
    jam_selesai,
    slot_menit=30
):
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return None, "Sistem penjadwalan belum siap. Silakan hubungi pengelola sistem."

    if df_ops.empty:
        return None, "Belum ada pesanan yang dimasukkan."

    start_min = jam_mulai.hour * 60 + jam_mulai.minute
    end_min = jam_selesai.hour * 60 + jam_selesai.minute

    if end_min <= start_min or (end_min - start_min) % slot_menit != 0:
        return None, "Jam buka dan jam tutup bengkel harus kelipatan 30 menit (contoh: 08:00 hingga 16:00)."

    slots = (end_min - start_min) // slot_menit
    data = df_ops.reset_index(drop=True)

    model = cp_model.CpModel()
    starts, ends, intervals, power_demands, durations = [], [], [], [], []

    machine_intervals = {
        "Kompor Malam": [],
        "Pompa Air": [],
        "Oven Pengering": []
    }

    worker_intervals = []
    worker_demands = []
    previous_end = {}

    for i, row in data.iterrows():
        duration = max(1, math.ceil(float(row["Durasi (Jam)"]) * 60 / slot_menit))
        if duration > slots:
            return None, f"Waktu pengerjaan '{row['Tahap']}' melebihi jam kerja bengkel. Kurangi jumlah pesanan atau tambah jam kerja."

        s = model.NewIntVar(0, slots - duration, f"start_{i}")
        e = model.NewIntVar(duration, slots, f"end_{i}")
        interval = model.NewIntervalVar(s, duration, e, f"interval_{i}")

        starts.append(s)
        ends.append(e)
        intervals.append(interval)
        durations.append(duration)

        watt = int(row["Daya (Watt)"])
        if watt > batas_watt:
            return None, f"Alat '{row['Mesin']}' ({watt} Watt) melebihi batas aman listrik bengkel ({batas_watt} Watt). Tingkatkan pilihan daya listrik pada menu Bengkel."

        power_demands.append(watt)

        machine = row["Mesin"]
        if machine in machine_intervals:
            machine_intervals[machine].append(interval)

        worker_intervals.append(interval)
        worker_demands.append(int(row["Pekerja"]))

        code = row["Kode"]
        if code in previous_end:
            model.Add(s >= previous_end[code])

        previous_end[code] = e

    model.AddCumulative(intervals, power_demands, int(batas_watt))
    model.AddCumulative(worker_intervals, worker_demands, max(1, int(sumber_daya["pekerja"])))

    capacities = {
        "Kompor Malam": int(sumber_daya["kompor"]),
        "Pompa Air": int(sumber_daya["pompa"]),
        "Oven Pengering": int(sumber_daya["oven"])
    }

    for machine, items in machine_intervals.items():
        if items:
            if capacities[machine] < 1:
                return None, f"Tidak tersedia {machine.lower()} yang siap digunakan. Tambahkan jumlah alat pada menu Bengkel."
            model.AddCumulative(items, [1] * len(items), capacities[machine])

    makespan = model.NewIntVar(0, slots, "makespan")
    for e in ends:
        model.Add(makespan >= e)
    model.Minimize(makespan)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, "Jam kerja bengkel tidak mencukupi untuk seluruh pesanan. Tambah jam tutup bengkel atau kurangi jumlah pesanan."

    rows = []
    for i, row in data.iterrows():
        a = start_min + solver.Value(starts[i]) * slot_menit
        b = start_min + solver.Value(ends[i]) * slot_menit
        rows.append({
            **row.to_dict(),
            "Mulai": fmt_jam(a),
            "Selesai": fmt_jam(b),
            "Mulai Menit": a,
            "Selesai Menit": b,
            "Durasi Terjadwal (Jam)": durations[i] * slot_menit / 60
        })

    result = pd.DataFrame(rows).sort_values(["Mulai Menit", "Kode"]).reset_index(drop=True)
    return result, "Jadwal produksi hari ini telah tersusun dan aman dari pemutusan daya listrik."
