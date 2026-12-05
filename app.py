import streamlit as st
import base64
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
    page_title="MAECO | Pendamping Produksi Batik",
    page_icon="M",
    layout="wide",
    initial_sidebar_state="collapsed"
)

css = Path(__file__).with_name("style.css")
if css.exists():
    st.markdown(f"<style>{css.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

# Penyesuaian khusus layar ponsel: satu kolom, jarak lebih rapat, dan teks mudah dibaca.
st.markdown("""
<style>
    .block-container { padding-top: 1rem !important; padding-bottom: 2rem !important; }
    [data-testid="stHorizontalBlock"] { gap: 0.8rem; }
    .hero-logo { display:block; width:min(190px, 55%); height:auto; margin:0 0 12px 0; }
    .footer { text-align:center; color:#64748b; font-size:12px; padding:18px 0 8px; }
    @media (max-width: 700px) {
        .block-container { padding: 0.7rem 0.85rem 1.5rem !important; }
        [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; gap: 0.55rem !important; }
        [data-testid="stHorizontalBlock"] > [data-testid="column"] {
            flex: 1 1 100% !important; width:100% !important; min-width:100% !important;
        }
        .hero-banner { padding:18px 16px !important; border-radius:15px !important; gap:12px !important; margin-bottom:14px !important; }
        .hero-left { max-width:100% !important; }
        .hero-banner h1 { font-size:22px !important; line-height:1.25 !important; }
        .hero-banner p { font-size:13px !important; line-height:1.5 !important; }
        .hero-status-box { min-width:0 !important; width:100% !important; padding:11px 13px !important; }
        .hero-status-val { font-size:19px !important; }
        .hero-badge { font-size:9px !important; letter-spacing:0.8px !important; }
        .kpi-card { padding:14px 15px !important; border-radius:13px !important; }
        .kpi-title { font-size:11px !important; }
        .kpi-value { font-size:22px !important; }
        .kpi-sub { font-size:11px !important; line-height:1.4 !important; }
        .panel-card { padding:14px 13px !important; margin-bottom:11px !important; }
        .panel-header { font-size:14px !important; }
        .panel-sub { font-size:11px !important; line-height:1.45 !important; }
        [data-testid="stMetric"] { padding:11px 12px !important; }
        [data-testid="stDataFrame"] { max-width:100% !important; }
        [data-testid="stPlotlyChart"] { width:100% !important; }
        [data-testid="stSidebar"] { min-width:0 !important; }
        h1 { font-size:1.55rem !important; }
        h2 { font-size:1.3rem !important; }
        h3 { font-size:1.12rem !important; }
        button, [data-testid="stDownloadButton"] button { min-height:42px !important; }
    }
</style>
""", unsafe_allow_html=True)

# Logo MAECO untuk identitas aplikasi
LOGO_PATH = Path(__file__).parent / "assets" / "maeco_logo.png"
logo_base64 = base64.b64encode(LOGO_PATH.read_bytes()).decode("utf-8") if LOGO_PATH.exists() else ""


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
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), use_container_width=True)
    else:
        st.markdown("#  MAECO")
    st.caption("Pendamping produksi batik")

    page = st.radio(
        "MENU UTAMA",
        [
            "Ringkasan",
            "Pesanan",
            "Jadwal Produksi",
            "Simulasi Bengkel"
        ]
    )

    st.divider()
    st.markdown("###  Pengaturan Listrik")

    va = st.selectbox(
        "Kapasitas listrik bengkel (VA)",
        options=[900, 1300, 2200, 3500, 4400, 5500, 7700, 11000],
        index=2
    )

    pf = st.slider(
        "Pengaturan daya listrik",
        0.70,
        1.00,
        0.85,
        0.05
    )

    col_t1, col_t2 = st.columns(2)
    work_start = col_t1.time_input("Mulai kerja", time(8, 0))
    work_end = col_t2.time_input("Selesai kerja", time(16, 0))

    tariff = st.number_input(
        "Tarif listrik (Rp/kWh)",
        min_value=0,
        max_value=10000,
        value=1445,
        step=50
    )

    st.divider()
    st.markdown("###  Biaya Produksi")

    upah_per_pekerja = st.number_input(
        "Upah pekerja per hari (Rp)",
        min_value=0,
        max_value=5000000,
        value=100000,
        step=5000
    )

    biaya_bahan_unit = st.number_input(
        "Biaya bahan per kain (Rp)",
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
    st.markdown("#### Peralatan dan pekerja yang tersedia")
    a, b, c, d = st.columns(4)
    resources["pekerja"] = a.number_input("Pekerja hadir", 1, 100, int(resources["pekerja"]))
    resources["kompor"] = b.number_input("Kompor malam", 0, 20, int(resources["kompor"]))
    resources["pompa"] = c.number_input("Pompa air", 0, 20, int(resources["pompa"]))
    resources["oven"] = d.number_input("Oven pengering", 0, 20, int(resources["oven"]))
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
            {f'<img class="hero-logo" src="data:image/png;base64,{logo_base64}" alt="Logo MAECO">' if logo_base64 else ''}
            <div class="hero-badge">TEMAN CERDAS PRODUKSI BATIK</div>
            <h1>MAECO — Produksi Batik Lebih Tertata</h1>
            <p>
                Bantu mengatur pesanan, waktu kerja, penggunaan listrik, dan perkiraan keuntungan
                agar pekerjaan bengkel lebih teratur dan pemakaian listrik tetap aman.
            </p>
        </div>
        <div class="hero-status-box">
            <div class="hero-status-label">Batas aman listrik ({va:,} VA)</div>
            <div class="hero-status-val">{safe_watt:,} Watt</div>
            <div class="hero-status-sub">Kondisi bengkel: <b>{status_label}</b></div>
        </div>
    </div>
    """,
    unsafe_allow_html=True
)


# =====================================================
# HALAMAN 1: EXECUTIVE DASHBOARD
# =====================================================

if page == "Ringkasan":

    top_l, top_r = st.columns([3, 1])
    with top_l:
        st.markdown("### Ringkasan Bengkel Hari Ini")
    with top_r:
        if st.button("Perbarui Jadwal", type="primary", use_container_width=True):
            hitung_dan_simpan_jadwal()
            st.rerun()

    if result is None or result.empty:
        st.error(
            f"️ Jadwal tidak dapat disusun dengan kapasitas MCB {va:,} VA ({safe_watt:,} W). "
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
                    <div class="kpi-title">Pemakaian listrik tertinggi</div>
                    <div class="kpi-value">{peak:,} W</div>
                    <span class="kpi-pill {pill_cls}">{pill_txt}</span>
                    <div class="kpi-sub">Perkiraan risiko listrik • Batas {va:,} VA</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with k2:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-gold">
                    <div class="kpi-title">Pengurangan lonjakan listrik</div>
                    <div class="kpi-value">-{hemat_peak:,} W</div>
                    <span class="kpi-pill pill-amber">Lebih rendah {hemat_peak_pct}% dibanding tanpa pengaturan</span>
                    <div class="kpi-sub">Tanpa pengaturan, pemakaian tertinggi {baseline_peak:,} W</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with k3:
            st.markdown(
                f"""
                <div class="kpi-card kpi-accent-blue">
                    <div class="kpi-title">Pemakaian dan biaya listrik</div>
                    <div class="kpi-value">{economics['Energi (kWh)']:.2f} kWh</div>
                    <span class="kpi-pill pill-blue">Rp {economics['Biaya Listrik']:,.0f} / produksi</span>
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
                    <div class="kpi-title">Perkiraan keuntungan</div>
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
                    <div class="panel-header"> Perbandingan Pemakaian Listrik</div>
                    <div class="panel-sub">Melihat perubahan pemakaian listrik sepanjang jam kerja dan batas aman bengkel.</div>
                """,
                unsafe_allow_html=True
            )

            fig_load = go.Figure()

            if not baseline_profile.empty:
                fig_load.add_trace(go.Scatter(
                    x=baseline_profile["Waktu"],
                    y=baseline_profile["Daya Baseline (Watt)"],
                    mode="lines+markers",
                    name="Tanpa pengaturan",
                    line=dict(color="#F59E0B", width=2.5, dash="dot"),
                    marker=dict(size=6)
                ))

            fig_load.add_trace(go.Scatter(
                x=profile["Waktu"],
                y=profile["Daya (Watt)"],
                mode="lines+markers",
                name="Dengan jadwal MAECO",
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
                annotation_text=f"Batas aman listrik ({safe_watt:,} W)",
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
                    <div class="panel-header"> Pemakaian listrik tiap mesin</div>
                    <div class="panel-sub">Lihat mesin yang paling banyak menggunakan listrik.</div>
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
                    <div class="panel-header"> Urutan dan Waktu Pengerjaan</div>
                    <div class="panel-sub">Atur giliran kerja agar beberapa mesin berat tidak menyala bersamaan.</div>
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
                    <div class="panel-header"> Status MAECO Perangkat dan WhatsApp</div>
                    <div class="panel-sub">Jadwal perangkat dan pengingat otomatis (fitur perangkat dapat diuji saat alat tersedia).</div>
                    <div class="iot-row">
                        <span class="iot-label">Perangkat Terhubung</span>
                        <span class="iot-val" style="color:#059669;">BOX-01 (contoh perangkat)</span>
                    </div>
                    <div class="iot-row">
                        <span class="iot-label">Pembacaan sensor (simulasi)</span>
                        <span class="iot-val">221.4 V • {ampere_est} A • {next_watt} W</span>
                    </div>
                    <div class="iot-row">
                        <span class="iot-label">Mesin berikutnya berhenti</span>
                        <span class="iot-val">{next_machine} ({next_end} WIB)</span>
                    </div>
                    <div class="wa-bubble">
                        <b> Contoh pesan WhatsApp MAECO:</b><br>
                        "Halo Mitra Batik! Pengingat otomatis 5 menit sebelum pemutusan daya:
                        <b>{next_machine}</b> ({next_code}) akan diputus otomatis oleh <i>Smart Power Box</i>
                        pada pukul <b>{next_end} WIB</b>. Estimasi laba siklus hari ini:
                        <b>Rp {economics['Estimasi Profit']:,.0f}</b>."
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with st.expander("Lihat pesanan dan rincian biaya", expanded=False):
            c_ord, c_fin = st.columns([1.4, 1])
            with c_ord:
                st.markdown("**Daftar pesanan**")
                st.dataframe(orders, use_container_width=True, hide_index=True)
            with c_fin:
                st.markdown("**Rincian biaya dan hasil**")
                fin_df = pd.DataFrame([
                    {"Komponen": "Pendapatan Kotor", "Nilai (Rp)": f"Rp {economics['Pendapatan']:,.0f}"},
                    {"Komponen": "Biaya Listrik Terjadwal", "Nilai (Rp)": f"- Rp {economics['Biaya Listrik']:,.0f}"},
                    {"Komponen": "Upah Tenaga Kerja", "Nilai (Rp)": f"- Rp {economics['Upah Harian']:,.0f}"},
                    {"Komponen": "Estimasi Bahan Baku", "Nilai (Rp)": f"- Rp {economics['Biaya Bahan']:,.0f}"},
                    {"Komponen": "Perkiraan keuntungan", "Nilai (Rp)": f"Rp {economics['Estimasi Profit']:,.0f}"},
                ])
                st.dataframe(fin_df, use_container_width=True, hide_index=True)


# =====================================================
# HALAMAN 2: INPUT PESANAN
# =====================================================

elif page == "Pesanan":

    st.markdown("### Catat Pesanan Produksi")

    with st.container():
        st.markdown(
            """
            <div class="panel-card">
                <div class="panel-header"> Bantuan Membaca Pesan Pesanan</div>
                <div class="panel-sub">Tempel pesan pesanan di bawah. MAECO akan mencoba mengambil jenis dan jumlah kain secara otomatis.</div>
            </div>
            """,
            unsafe_allow_html=True
        )
        ai_col1, ai_col2 = st.columns([3.2, 1])
        wa_text = ai_col1.text_input(
            "Tulis atau tempel pesan pesanan di sini",
            value="Mas, tolong jadwalkan 60 potong batik cap dan 20 potong batik tulis untuk dikirim lusa",
            label_visibility="collapsed"
        )
        if ai_col2.button("Baca Pesanan", type="primary", use_container_width=True):
            parsed = ekstrak_pesanan_dari_teks(wa_text)
            if not parsed:
                st.warning("Pesan belum terbaca. Coba tulis jumlah dan jenis kain, misalnya “50 potong batik cap”.")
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
                st.success(f"Berhasil membaca {len(new_rows)} pesanan dari pesan WhatsApp!")
                st.rerun()

    st.divider()
    st.markdown("#### Isi Pesanan Manual")

    with st.form("new_order", clear_on_submit=True):
        a, b, c = st.columns(3)
        next_num = len(st.session_state.pesanan) + 1
        code = a.text_input("Nama/kode pesanan", value=f"ORD-{next_num:03d}")
        kind = b.selectbox("Jenis batik", ["Batik Cap", "Batik Tulis", "Sablon/Printing"])
        qty = c.number_input("Jumlah kain", 1, 100000, 50)

        d, e, f = st.columns(3)
        unit = d.selectbox("Satuan", ["potong", "meter"])
        deadline = e.date_input("Tanggal selesai", date.today() + timedelta(days=2))
        price = f.number_input("Harga jual per kain (Rp)", 0, 100000000, 75000, 5000)

        submitted = st.form_submit_button("Simpan Pesanan", type="primary", use_container_width=True)

        if submitted:
            if not code.strip():
                st.error("Nama/kode pesanan wajib diisi.")
            elif code.strip() in st.session_state.pesanan["Kode"].tolist():
                st.error("Nama/kode pesanan sudah digunakan.")
            else:
                new = pd.DataFrame([{
                    "Kode": code.strip(),
                    "Jenis": kind,
                    "Jumlah kain": int(qty),
                    "Satuan": unit,
                    "Deadline": deadline,
                    "Harga Jual": int(price)
                }])
                st.session_state.pesanan = pd.concat([st.session_state.pesanan, new], ignore_index=True)
                st.session_state.hasil_jadwal = None
                st.success("Pesanan berhasil ditambahkan.")
                st.rerun()

    st.markdown("#### Daftar Pesanan")
    st.dataframe(st.session_state.pesanan, use_container_width=True, hide_index=True)

    del_c1, del_c2 = st.columns([3, 1])
    delete = del_c1.selectbox(
        "Pilih pesanan yang ingin dihapus",
        ["—"] + st.session_state.pesanan["Kode"].tolist(),
        label_visibility="collapsed"
    )
    if del_c2.button("Hapus", use_container_width=True) and delete != "—":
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

elif page == "Jadwal Produksi":

    st.markdown("### Atur Jadwal dan Pemakaian Listrik")
    resource_inputs()

    if st.button("Buat Jadwal Produksi", type="primary", use_container_width=True):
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
        st.markdown("####  Rincian Jadwal Pengerjaan")
        st.dataframe(
            result[["Kode", "Jenis", "Tahap", "Mesin", "Mulai", "Selesai", "Daya (Watt)", "Pekerja"]],
            use_container_width=True,
            hide_index=True
        )

        economics = get_economics(result)
        st.markdown("####  Perkiraan Biaya dan Keuntungan")
        x, y, z, w = st.columns(4)
        x.metric("Total Energi", f"{economics['Energi (kWh)']:.2f} kWh")
        y.metric("Biaya Listrik", f"Rp {economics['Biaya Listrik']:,.0f}")
        z.metric("Biaya Gaji + Bahan", f"Rp {economics['Upah Harian'] + economics['Biaya Bahan']:,.0f}")
        w.metric("Perkiraan keuntungan", f"Rp {economics['Estimasi Profit']:,.0f}", f"{economics['Margin (%)']:.1f}% Margin")

        dl1, dl2 = st.columns(2)
        dl1.download_button(
            "Unduh Jadwal (CSV)",
            result.to_csv(index=False).encode("utf-8-sig"),
            "jadwal_maeco_optimal.csv",
            "text/csv",
            use_container_width=True
        )
        esp_payload = result[result["Daya (Watt)"] > 0][["Kode", "Mesin", "Mulai", "Selesai", "Daya (Watt)"]].to_json(
            orient="records", indent=2
        )
        dl2.download_button(
            "Unduh Jadwal untuk Perangkat",
            esp_payload.encode("utf-8"),
            "schedule_box01.json",
            "application/json",
            use_container_width=True
        )
    else:
        st.info("Belum ada jadwal aktif. Klik tombol di atas untuk membuat jadwal optimal.")


# =====================================================
# HALAMAN 4: SIMULASI PERUBAHAN BENGKEL
# =====================================================

elif page == "Simulasi Bengkel":

    st.markdown("### Coba Jika Ada Perubahan di Bengkel")
    st.caption(
        "Lihat bagaimana jadwal berubah jika terjadi "
        "pekerja tidak masuk atau mesin pemanas rusak."
    )

    c1, c2, c3, c4 = st.columns(4)
    absent = c1.slider("Pekerja tidak hadir", 0, max(0, int(resources["pekerja"]) - 1), 0)
    broken_stove = c2.slider("Kompor malam tidak bisa dipakai", 0, int(resources["kompor"]), 0)
    broken_pump = c3.slider("Pompa air tidak bisa dipakai", 0, int(resources["pompa"]), 0)
    broken_oven = c4.slider("Oven pengering tidak bisa dipakai", 0, int(resources["oven"]), 0)

    if st.button("Jalankan Simulasi", type="primary", use_container_width=True):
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
                st.error(f" Skenario tidak layak: {sim_msg}")
            else:
                st.success(f" {sim_msg}")
                sim_prof = buat_profil_beban(sim_res, work_start, work_end)
                sim_peak = int(sim_prof["Daya (Watt)"].max()) if not sim_prof.empty else 0
                selesai_akhir = sim_res["Selesai"].max()

                m1, m2, m3 = st.columns(3)
                m1.metric("Pekerja Tersedia", f"{simulated['pekerja']} orang", f"-{absent} absen" if absent else "Normal")
                m2.metric("Pemakaian listrik tertinggi", f"{sim_peak:,} W", f"Batas {safe_watt:,} W")
                m3.metric("Perkiraan produksi selesai", f"{selesai_akhir} WIB")

                st.dataframe(
                    sim_res[["Kode", "Tahap", "Mesin", "Mulai", "Selesai", "Daya (Watt)", "Pekerja"]],
                    use_container_width=True,
                    hide_index=True
                )

                st.download_button(
                    "Unduh Hasil Simulasi (CSV)",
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
        <b>MAECO</b> • Pendamping Produksi Batik
    </div>
    """,
    unsafe_allow_html=True
)
