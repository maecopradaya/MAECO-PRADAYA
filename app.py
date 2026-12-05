import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from datetime import date, datetime, time, timedelta
from pathlib import Path

from prediction import prediksi_durasi, ekstrak_pesanan_dari_teks
from scheduler import buat_jadwal_produksi
from energy import hitung_batas_watt, buat_profil_beban, buat_profil_baseline_tanpa_optimasi
from finance import hitung_ekonomi


# =====================================================
# KONFIGURASI HALAMAN
# =====================================================

st.set_page_config(
    page_title="MAECO | Smart Batik Production Optimizer",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

css = Path(__file__).with_name("style.css")
if css.exists():
    st.markdown(f"<style>{css.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# =====================================================
# SESSION STATE & DATA AWAL
# =====================================================

if "pesanan" not in st.session_state:
    st.session_state.pesanan = pd.DataFrame([
        {
            "Kode": "ORD-001",
            "Jenis": "Batik Cap",
            "Kuantitas": 80,
            "Satuan": "potong",
            "Deadline": date.today() + timedelta(days=2),
            "Harga Jual": 75000
        },
        {
            "Kode": "ORD-002",
            "Jenis": "Batik Tulis",
            "Kuantitas": 25,
            "Satuan": "potong",
            "Deadline": date.today() + timedelta(days=3),
            "Harga Jual": 185000
        }
    ])

if "sumber_daya" not in st.session_state:
    st.session_state.sumber_daya = {
        "pekerja": 5,
        "kompor": 1,
        "pompa": 1,
        "oven": 1
    }

if "hasil_jadwal" not in st.session_state:
    st.session_state.hasil_jadwal = None

if "pesan_jadwal" not in st.session_state:
    st.session_state.pesan_jadwal = ""


# =====================================================
# SIDEBAR KONTROL
# =====================================================

with st.sidebar:
    st.markdown("# ⚡ MAECO")
    st.caption("SMART BATIK PRODUCTION OPTIMIZER")

    page = st.radio(
        "NAVIGASI UTAMA",
        [
            "📊 Executive Dashboard",
            "📝 Input Produksi & AI",
            "⚡ Jadwal & Energi",
            "🧪 Simulasi Skenario"
        ]
    )

    st.divider()
    st.markdown("### 🔌 Parameter Kelistrikan")

    va = st.selectbox(
        "Kapasitas MCB Bengkel (VA)",
        options=[900, 1300, 2200, 3500, 4400, 5500, 7700, 11000],
        index=2
    )

    pf = st.slider(
        "Faktor Daya (cos φ)",
        0.70,
        1.00,
        0.85,
        0.05
    )

    col_t1, col_t2 = st.columns(2)
    work_start = col_t1.time_input("Jam Mulai", time(8, 0))
    work_end = col_t2.time_input("Jam Selesai", time(16, 0))

    tariff = st.number_input(
        "Tarif Listrik (Rp/kWh)",
        min_value=0,
        max_value=10000,
        value=1445,
        step=50
    )

    st.divider()
    st.markdown("### 💰 Parameter Biaya Produksi")

    upah_per_pekerja = st.number_input(
        "Upah Pekerja / Hari (Rp)",
        min_value=0,
        max_value=5000000,
        value=100000,
        step=5000
    )

    biaya_bahan_unit = st.number_input(
        "Estimasi Bahan / Kain (Rp)",
        min_value=0,
        max_value=1000000,
        value=25000,
        step=2500,
        help="Estimasi kain mori, malam, dan pewarna per potong untuk menghitung margin bersih."
    )


# =====================================================
# HELPER FUNGSI & AUTO-COMPUTE AWAL
# =====================================================

safe_watt = hitung_batas_watt(va, pf)
orders = st.session_state.pesanan.copy()
resources = st.session_state.sumber_daya


def operations_from_orders(order_df):
    rows = []
    for _, order in order_df.iterrows():
        tahapan = prediksi_durasi(order["Jenis"], order["Kuantitas"])
        for stage, machine, watt, hours, workers in tahapan:
            rows.append({
                "Kode": order["Kode"],
                "Jenis": order["Jenis"],
                "Tahap": stage,
                "Mesin": machine,
                "Daya (Watt)": watt,
                "Durasi (Jam)": hours,
                "Pekerja": workers
            })
    return pd.DataFrame(rows)


def hitung_dan_simpan_jadwal():
    if orders.empty or work_end <= work_start:
        st.session_state.hasil_jadwal = None
        return
    ops_df = operations_from_orders(orders)
    res, msg = buat_jadwal_produksi(
        ops_df,
        safe_watt,
        resources,
        work_start,
        work_end,
        30
    )
    st.session_state.hasil_jadwal = res
    st.session_state.pesan_jadwal = msg


if st.session_state.hasil_jadwal is None and not orders.empty:
    hitung_dan_simpan_jadwal()


def get_economics(result):
    return hitung_ekonomi(
        orders,
        result,
        tariff,
        resources["pekerja"],
        upah_per_pekerja,
        biaya_bahan_unit
    )


def resource_inputs():
    st.markdown("#### 🛠️ Ketersediaan Sumber Daya Bengkel")
    a, b, c, d = st.columns(4)
    resources["pekerja"] = a.number_input("👷 Pekerja hadir", 1, 100, int(resources["pekerja"]))
    resources["kompor"] = b.number_input("🔥 Kompor malam", 0, 20, int(resources["kompor"]))
    resources["pompa"] = c.number_input("💧 Pompa air", 0, 20, int(resources["pompa"]))
    resources["oven"] = d.number_input("♨️ Oven curing", 0, 20, int(resources["oven"]))
    st.session_state.sumber_daya = resources


# =====================================================
# HERO HEADER DINAMIS
# =====================================================

result = st.session_state.hasil_jadwal
ops_current = operations_from_orders(orders) if not orders.empty else pd.DataFrame()

if result is not None and not result.empty:
    profile = buat_profil_beban(result, work_start, work_end)
    baseline_profile = buat_profil_baseline_tanpa_optimasi(ops_current, work_start, work_end)
    peak = int(profile["Daya (Watt)"].max()) if not profile.empty else 0
    baseline_peak = int(baseline_profile["Daya Baseline (Watt)"].max()) if not baseline_profile.empty else peak
    economics = get_economics(result)
    utilisasi_pct = round((peak / safe_watt) * 100, 1) if safe_watt > 0 else 0
    status_label = "AMAN • TEROPTIMASI" if peak <= safe_watt else "MELEBIHI BATAS"
else:
    profile = pd.DataFrame()
    baseline_profile = pd.DataFrame()
    peak = 0
    baseline_peak = 0
    economics = get_economics(None)
    utilisasi_pct = 0
    status_label = "PERLU PENYESUAIAN"

st.markdown(
    f"""
    <div class="hero-banner">
        <div class="hero-left">
            <div class="hero-badge">MILP OPTIMIZER • AI MULTIMODAL • SMART POWER BOX READY</div>
            <h1>MAECO — Smart Batik Production Optimizer</h1>
            <p>
                Sistem penjadwalan cerdas berbasis <b>Mixed-Integer Linear Programming (MILP)</b> untuk mencegah
                <i>MCB trip</i> pada proses termal batik sekaligus memaksimalkan margin laba per kain.
            </p>
        </div>
        <div class="hero-status-box">
            <div class="hero-status-label">Batas Aman MCB ({va:,} VA)</div>
            <div class="hero-status-val">{safe_watt:,} Watt</div>
            <div class="hero-status-sub">Status Sistem: <b>{status_label}</b></div>
        </div>
    </div>
    """,
    unsafe_allow_html=True
)


# =====================================================
# HALAMAN 1: EXECUTIVE DASHBOARD
# =====================================================

if page == "📊 Executive Dashboard":

    top_l, top_r = st.columns([3, 1])
    with top_l:
        st.markdown("### Ringkasan Eksekutif & Telemetri Produksi")
    with top_r:
        if st.button("🔄 Hitung Ulang Optimasi", type="primary", use_container_width=True):
            hitung_dan_simpan_jadwal()
            st.rerun()

    if result is None or result.empty:
        st.error(
            f"⚠️ Jadwal tidak dapat disusun dengan kapasitas MCB {va:,} VA ({safe_watt:,} W). "
            f"Detail: {st.session_state.pesan_jadwal}. Coba naikkan kapasitas MCB di sidebar atau kurangi beban paralel."
        )
    else:
        k1, k2, k3, k4 = st.columns(4)

        hemat_peak = max(0, baseline_peak - peak)
        hemat_peak_pct = round((hemat_peak / baseline_peak) * 100, 1) if baseline_peak > 0 else 0

        with k1:
            accent = "kpi-accent-green" if peak <= safe_watt else "kpi-accent-red"
            pill_cls = "pill-green" if peak <= safe_watt else "pill-red"
            pill_txt = f"Terpakai {utilisasi_pct}% dari {safe_watt:,} W"
            st.markdown(
                f"""
                <div class="kpi-card {accent}">
                    <div class="kpi-title">Beban Puncak Terjadwal</div>
                    <div class="kpi-value">{peak:,} W</div>
                    <span class="kpi-pill {pill_cls}">{pill_txt}</span>
                    <div class="kpi-sub">0x Risiko MCB Trip • Batas {va:,} VA</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with k2:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-gold">
                    <div class="kpi-title">Reduksi Lonjakan Daya</div>
                    <div class="kpi-value">-{hemat_peak:,} W</div>
                    <span class="kpi-pill pill-amber">Turun {hemat_peak_pct}% vs Tanpa Jadwal</span>
                    <div class="kpi-sub">Tanpa MAECO puncak mencapai {baseline_peak:,} W</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with k3:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-blue">
                    <div class="kpi-title">Konsumsi & Biaya Listrik</div>
                    <div class="kpi-value">{economics['Energi (kWh)']:.2f} kWh</div>
                    <span class="kpi-pill pill-blue">Rp {economics['Biaya Listrik']:,.0f} / Siklus</span>
                    <div class="kpi-sub">Rata-rata Rp {economics['Listrik per Unit']:,.0f} per potong kain</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with k4:
            profit_val = economics["Estimasi Profit"]
            margin_val = economics["Margin (%)"]
            p_accent = "kpi-accent-green" if profit_val >= 0 else "kpi-accent-red"
            p_pill = "pill-green" if profit_val >= 0 else "pill-red"
            st.markdown(
                f"""
                <div class="kpi-card {p_accent}">
                    <div class="kpi-title">Estimasi Laba Bersih</div>
                    <div class="kpi-value">Rp {profit_val:,.0f}</div>
                    <span class="kpi-pill {p_pill}">Margin {margin_val:.1f}% • {economics['Total Unit']} Kain</span>
                    <div class="kpi-sub">Omzet Rp {economics['Pendapatan']:,.0f} (setelah listrik, gaji & bahan)</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)

        # BARIS 2: GRAFIK PERBANDINGAN BEBAN DAYA & DISTRIBUSI BIAYA MESIN
        chart_left, chart_right = st.columns([1.65, 1])

        with chart_left:
            st.markdown(
                """
                <div class="panel-card">
                    <div class="panel-header">⚡ Profil Beban Listrik: Jadwal MAECO vs. Tanpa Optimasi</div>
                    <div class="panel-sub">Membandingkan beban daya per 30 menit terhadap batas aman MCB bengkel.</div>
                """,
                unsafe_allow_html=True
            )

            fig_load = go.Figure()

            if not baseline_profile.empty:
                fig_load.add_trace(go.Scatter(
                    x=baseline_profile["Waktu"],
                    y=baseline_profile["Daya Baseline (Watt)"],
                    mode="lines+markers",
                    name="Tanpa MAECO (Paralel)",
                    line=dict(color="#F59E0B", width=2.5, dash="dot"),
                    marker=dict(size=6)
                ))

            fig_load.add_trace(go.Scatter(
                x=profile["Waktu"],
                y=profile["Daya (Watt)"],
                mode="lines+markers",
                name="Terjadwal MAECO (MILP)",
                fill="tozeroy",
                fillcolor="rgba(16, 185, 129, 0.18)",
                line=dict(color="#0F766E", width=3),
                marker=dict(size=7)
            ))

            fig_load.add_hline(
                y=safe_watt,
                line_dash="dash",
                line_color="#EF4444",
                line_width=2,
                annotation_text=f"Batas Aman MCB ({safe_watt:,} W)",
                annotation_position="top right",
                annotation_font_color="#DC2626"
            )

            fig_load.update_layout(
                template="plotly_white",
                height=330,
                margin=dict(l=10, r=10, t=20, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                yaxis_title="Daya (Watt)",
                xaxis_title="Jam Operasional"
            )
            st.plotly_chart(fig_load, use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)

        with chart_right:
            st.markdown(
                """
                <div class="panel-card">
                    <div class="panel-header">🔋 Porsi Konsumsi Energi per Mesin</div>
                    <div class="panel-sub">Identifikasi perangkat termal penyedot kWh terbesar.</div>
                """,
                unsafe_allow_html=True
            )

            mesin_df = result[result["Daya (Watt)"] > 0].copy()
            if not mesin_df.empty:
                mesin_df["kWh"] = (mesin_df["Daya (Watt)"] * mesin_df["Durasi Terjadwal (Jam)"]) / 1000
                agg_mesin = mesin_df.groupby("Mesin", as_index=False)["kWh"].sum()

                fig_donut = px.pie(
                    agg_mesin,
                    values="kWh",
                    names="Mesin",
                    hole=0.56,
                    color_discrete_sequence=["#0F2E23", "#10B981", "#F59E0B", "#0284C7"]
                )
                fig_donut.update_traces(
                    textposition="inside",
                    textinfo="percent+label",
                    hovertemplate="<b>%{label}</b><br>Energi: %{value:.2f} kWh<extra></extra>"
                )
                fig_donut.update_layout(
                    template="plotly_white",
                    height=330,
                    margin=dict(l=10, r=10, t=20, b=10),
                    showlegend=False
                )
                st.plotly_chart(fig_donut, use_container_width=True)
            else:
                st.info("Tidak ada mesin berdaya listrik aktif pada jadwal ini.")
            st.markdown("</div>", unsafe_allow_html=True)

        # BARIS 3: GANTT CHART PRODUKSI & TELEMETRI SMART POWER BOX / WHATSAPP
        gantt_col, iot_col = st.columns([1.65, 1])

        with gantt_col:
            st.markdown(
                """
                <div class="panel-card">
                    <div class="panel-header">📅 Linimasa Operasi Mesin & Tahapan Produksi (Gantt Chart)</div>
                    <div class="panel-sub">Urutan kerja otomatis agar mesin berdaya tinggi tidak saling bertabrakan.</div>
                """,
                unsafe_allow_html=True
            )

            plot_df = result.copy()
            base_dt = datetime.combine(date.today(), time.min)
            plot_df["Start"] = plot_df["Mulai Menit"].apply(lambda x: base_dt + timedelta(minutes=int(x)))
            plot_df["Finish"] = plot_df["Selesai Menit"].apply(lambda x: base_dt + timedelta(minutes=int(x)))
            plot_df["Label"] = plot_df["Kode"] + " • " + plot_df["Tahap"]

            fig_gantt = px.timeline(
                plot_df,
                x_start="Start",
                x_end="Finish",
                y="Label",
                color="Mesin",
                hover_data=["Jenis", "Daya (Watt)", "Pekerja", "Mulai", "Selesai"],
                color_discrete_map={
                    "Oven curing": "#D97706",
                    "Kompor malam": "#0F766E",
                    "Pompa air": "#0284C7",
                    "—": "#64748B"
                },
                template="plotly_white"
            )
            fig_gantt.update_yaxes(autorange="reversed", title="")
            fig_gantt.update_xaxes(tickformat="%H:%M", title="")
            fig_gantt.update_layout(
                height=340,
                margin=dict(l=10, r=10, t=15, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0)
            )
            st.plotly_chart(fig_gantt, use_container_width=True)
            st.markdown("</div>", unsafe_allow_html=True)

        with iot_col:
            active_machines = result[result["Daya (Watt)"] > 0]
            if not active_machines.empty:
                first_op = active_machines.iloc[0]
                next_machine = first_op["Mesin"]
                next_watt = int(first_op["Daya (Watt)"])
                next_end = first_op["Selesai"]
                next_code = first_op["Kode"]
            else:
                next_machine, next_watt, next_end, next_code = "Standby", 0, "16:00", "-"

            ampere_est = round(next_watt / 220.0, 2)

            st.markdown(
                f"""
                <div class="panel-card">
                    <div class="panel-header">🔌 Status MAECO Smart Power Box & Bot WA</div>
                    <div class="panel-sub">Sinkronisasi jadwal ke ESP32 + Smart Breaker & notifikasi otomatis.</div>
                    <div class="iot-row">
                        <span class="iot-label">Perangkat Terhubung</span>
                        <span class="iot-val" style="color:#059669;">● BOX-01 (RTC Offline Sync)</span>
                    </div>
                    <div class="iot-row">
                        <span class="iot-label">Sensor PZEM-004T (Simulasi)</span>
                        <span class="iot-val">221.4 V • {ampere_est} A • {next_watt} W</span>
                    </div>
                    <div class="iot-row">
                        <span class="iot-label">Jadwal Auto Cut-Off Aktif</span>
                        <span class="iot-val">{next_machine} ({next_end} WIB)</span>
                    </div>
                    <div class="wa-bubble">
                        <b>📲 Pratinjau WhatsApp Gateway MAECO:</b><br>
                        "Halo Mitra Batik! Pengingat otomatis 5 menit sebelum pemutusan daya:
                        <b>{next_machine}</b> ({next_code}) akan diputus otomatis oleh <i>Smart Power Box</i>
                        pada pukul <b>{next_end} WIB</b>. Estimasi laba siklus hari ini:
                        <b>Rp {economics['Estimasi Profit']:,.0f}</b>."
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with st.expander("📋 Lihat Daftar Pesanan Aktif & Rincian Biaya", expanded=False):
            c_ord, c_fin = st.columns([1.4, 1])
            with c_ord:
                st.markdown("**Antrean Pesanan Terdaftar**")
                st.dataframe(orders, use_container_width=True, hide_index=True)
            with c_fin:
                st.markdown("**Struktur Ekonomi Produksi**")
                fin_df = pd.DataFrame([
                    {"Komponen": "Pendapatan Kotor", "Nilai (Rp)": f"Rp {economics['Pendapatan']:,.0f}"},
                    {"Komponen": "Biaya Listrik Terjadwal", "Nilai (Rp)": f"- Rp {economics['Biaya Listrik']:,.0f}"},
                    {"Komponen": "Upah Tenaga Kerja", "Nilai (Rp)": f"- Rp {economics['Upah Harian']:,.0f}"},
                    {"Komponen": "Estimasi Bahan Baku", "Nilai (Rp)": f"- Rp {economics['Biaya Bahan']:,.0f}"},
                    {"Komponen": "Estimasi Laba Bersih", "Nilai (Rp)": f"Rp {economics['Estimasi Profit']:,.0f}"},
                ])
                st.dataframe(fin_df, use_container_width=True, hide_index=True)


# =====================================================
# HALAMAN 2: INPUT PRODUKSI & SIMULASI AI MULTIMODAL
# =====================================================

elif page == "📝 Input Produksi & AI":

    st.markdown("### 📝 Input Pesanan & Simulasi Ekstraksi AI Multimodal")

    with st.container():
        st.markdown(
            """
            <div class="panel-card">
                <div class="panel-header">🤖 Simulasi Ekstraksi Pesan WhatsApp / Suara Perajin (AI Parser)</div>
                <div class="panel-sub">Ketik kalimat pesanan seperti pesan WhatsApp perajin untuk mengekstrak jadwal otomatis.</div>
            </div>
            """,
            unsafe_allow_html=True
        )
        ai_col1, ai_col2 = st.columns([3.2, 1])
        wa_text = ai_col1.text_input(
            "Contoh pesan WhatsApp masuk:",
            value="Mas, tolong jadwalkan 60 potong batik cap dan 20 potong batik tulis untuk dikirim lusa",
            label_visibility="collapsed"
        )
        if ai_col2.button("✨ Ekstrak via AI", type="primary", use_container_width=True):
            parsed = ekstrak_pesanan_dari_teks(wa_text)
            if not parsed:
                st.warning("Format belum dikenali. Sebutkan jumlah dan jenis (misal: '50 potong batik cap').")
            else:
                new_rows = []
                existing_count = len(st.session_state.pesanan)
                for idx_p, item in enumerate(parsed, start=1):
                    new_code = f"ORD-{existing_count + idx_p:03d}"
                    while new_code in st.session_state.pesanan["Kode"].tolist():
                        existing_count += 1
                        new_code = f"ORD-{existing_count + idx_p:03d}"
                    new_rows.append({
                        "Kode": new_code,
                        "Jenis": item["Jenis"],
                        "Kuantitas": item["Kuantitas"],
                        "Satuan": item["Satuan"],
                        "Deadline": date.today() + timedelta(days=2),
                        "Harga Jual": item["Harga Jual"]
                    })
                st.session_state.pesanan = pd.concat(
                    [st.session_state.pesanan, pd.DataFrame(new_rows)],
                    ignore_index=True
                )
                st.session_state.hasil_jadwal = None
                st.success(f"Berhasil mengekstrak {len(new_rows)} pesanan dari pesan WhatsApp!")
                st.rerun()

    st.divider()
    st.markdown("#### ➕ Input Manual Pesanan Baru")

    with st.form("new_order", clear_on_submit=True):
        a, b, c = st.columns(3)
        next_num = len(st.session_state.pesanan) + 1
        code = a.text_input("Kode pesanan", value=f"ORD-{next_num:03d}")
        kind = b.selectbox("Jenis produksi", ["Batik Cap", "Batik Tulis", "Sablon/Printing"])
        qty = c.number_input("Kuantitas", 1, 100000, 50)

        d, e, f = st.columns(3)
        unit = d.selectbox("Satuan", ["potong", "meter"])
        deadline = e.date_input("Deadline", date.today() + timedelta(days=2))
        price = f.number_input("Harga jual per satuan (Rp)", 0, 100000000, 75000, 5000)

        submitted = st.form_submit_button("Tambah ke Antrean Produksi", type="primary", use_container_width=True)

        if submitted:
            if not code.strip():
                st.error("Kode pesanan wajib diisi.")
            elif code.strip() in st.session_state.pesanan["Kode"].tolist():
                st.error("Kode pesanan sudah digunakan.")
            else:
                new = pd.DataFrame([{
                    "Kode": code.strip(),
                    "Jenis": kind,
                    "Kuantitas": int(qty),
                    "Satuan": unit,
                    "Deadline": deadline,
                    "Harga Jual": int(price)
                }])
                st.session_state.pesanan = pd.concat([st.session_state.pesanan, new], ignore_index=True)
                st.session_state.hasil_jadwal = None
                st.success("Pesanan berhasil ditambahkan.")
                st.rerun()

    st.markdown("#### 📦 Daftar Pesanan Terdaftar")
    st.dataframe(st.session_state.pesanan, use_container_width=True, hide_index=True)

    del_c1, del_c2 = st.columns([3, 1])
    delete = del_c1.selectbox(
        "Pilih kode pesanan untuk dihapus",
        ["—"] + st.session_state.pesanan["Kode"].tolist(),
        label_visibility="collapsed"
    )
    if del_c2.button("🗑️ Hapus Pesanan", use_container_width=True) and delete != "—":
        st.session_state.pesanan = (
            st.session_state.pesanan[st.session_state.pesanan["Kode"] != delete].reset_index(drop=True)
        )
        st.session_state.hasil_jadwal = None
        st.rerun()

    st.divider()
    resource_inputs()


# =====================================================
# HALAMAN 3: JADWAL & ENERGI
# =====================================================

elif page == "⚡ Jadwal & Energi":

    st.markdown("### ⚡ Pusat Optimasi Jadwal & Beban Daya")
    resource_inputs()

    if st.button("⚡ Jalankan Optimasi MILP Sekarang", type="primary", use_container_width=True):
        if orders.empty:
            st.error("Masukkan minimal satu pesanan terlebih dahulu.")
        elif work_end <= work_start:
            st.error("Jam selesai harus setelah jam mulai.")
        else:
            hitung_dan_simpan_jadwal()
            if st.session_state.hasil_jadwal is None:
                st.error(st.session_state.pesan_jadwal)
            else:
                st.success(st.session_state.pesan_jadwal)
                st.rerun()

    result = st.session_state.hasil_jadwal

    if result is not None and not result.empty:
        st.markdown("#### 📋 Tabel Instruksi Kerja & Kendali Smart Breaker")
        st.dataframe(
            result[["Kode", "Jenis", "Tahap", "Mesin", "Mulai", "Selesai", "Daya (Watt)", "Pekerja"]],
            use_container_width=True,
            hide_index=True
        )

        economics = get_economics(result)
        st.markdown("#### 💹 Analisis Biaya & Margin Keuntungan")
        x, y, z, w = st.columns(4)
        x.metric("Total Energi", f"{economics['Energi (kWh)']:.2f} kWh")
        y.metric("Biaya Listrik", f"Rp {economics['Biaya Listrik']:,.0f}")
        z.metric("Biaya Gaji + Bahan", f"Rp {economics['Upah Harian'] + economics['Biaya Bahan']:,.0f}")
        w.metric("Estimasi Laba Bersih", f"Rp {economics['Estimasi Profit']:,.0f}", f"{economics['Margin (%)']:.1f}% Margin")

        dl1, dl2 = st.columns(2)
        dl1.download_button(
            "📥 Unduh Jadwal Produksi (CSV)",
            result.to_csv(index=False).encode("utf-8-sig"),
            "jadwal_maeco_optimal.csv",
            "text/csv",
            use_container_width=True
        )
        esp_payload = result[result["Daya (Watt)"] > 0][["Kode", "Mesin", "Mulai", "Selesai", "Daya (Watt)"]].to_json(
            orient="records", indent=2
        )
        dl2.download_button(
            "🔌 Unduh Payload JSON untuk ESP32",
            esp_payload.encode("utf-8"),
            "schedule_box01.json",
            "application/json",
            use_container_width=True
        )
    else:
        st.info("Belum ada jadwal aktif. Klik tombol di atas untuk membuat jadwal optimal.")


# =====================================================
# HALAMAN 4: SIMULASI SKENARIO (WHAT-IF STRESS TEST)
# =====================================================

elif page == "🧪 Simulasi Skenario":

    st.markdown("### 🧪 Simulasi Ketahanan Jadwal (*What-If Stress Test*)")
    st.caption(
        "Uji bagaimana algoritma MILP MAECO menyesuaikan jadwal secara otomatis ketika terjadi "
        "absensi pekerja atau kerusakan mesin pemanas."
    )

    c1, c2, c3, c4 = st.columns(4)
    absent = c1.slider("👷 Pekerja tidak masuk", 0, max(0, int(resources["pekerja"]) - 1), 0)
    broken_stove = c2.slider("🔥 Kompor malam rusak", 0, int(resources["kompor"]), 0)
    broken_pump = c3.slider("💧 Pompa air rusak", 0, int(resources["pompa"]), 0)
    broken_oven = c4.slider("♨️ Oven curing rusak", 0, int(resources["oven"]), 0)

    if st.button("🚀 Jalankan Simulasi Skenario", type="primary", use_container_width=True):
        if orders.empty:
            st.error("Belum ada pesanan.")
        else:
            simulated = {
                "pekerja": resources["pekerja"] - absent,
                "kompor": resources["kompor"] - broken_stove,
                "pompa": resources["pompa"] - broken_pump,
                "oven": resources["oven"] - broken_oven
            }

            sim_res, sim_msg = buat_jadwal_produksi(
                operations_from_orders(orders),
                safe_watt,
                simulated,
                work_start,
                work_end,
                30
            )

            if sim_res is None:
                st.error(f"❌ Skenario tidak layak: {sim_msg}")
            else:
                st.success(f"✅ {sim_msg}")
                sim_prof = buat_profil_beban(sim_res, work_start, work_end)
                sim_peak = int(sim_prof["Daya (Watt)"].max()) if not sim_prof.empty else 0
                selesai_akhir = sim_res["Selesai"].max()

                m1, m2, m3 = st.columns(3)
                m1.metric("Pekerja Tersedia", f"{simulated['pekerja']} orang", f"-{absent} absen" if absent else "Normal")
                m2.metric("Beban Puncak Skenario", f"{sim_peak:,} W", f"Batas {safe_watt:,} W")
                m3.metric("Estimasi Selesai Produksi", f"{selesai_akhir} WIB")

                st.dataframe(
                    sim_res[["Kode", "Tahap", "Mesin", "Mulai", "Selesai", "Daya (Watt)", "Pekerja"]],
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "📥 Unduh Hasil Simulasi (CSV)",
                    sim_res.to_csv(index=False).encode("utf-8-sig"),
                    "jadwal_simulasi_maeco.csv",
                    "text/csv"
                )


# =====================================================
# FOOTER
# =====================================================

st.markdown(
    """
    <div class="footer">
        <b>MAECO</b> • Smart Batik Production Optimizer • UNS Innovation Hackathon 2026
    </div>
    """,
    unsafe_allow_html=True
)
