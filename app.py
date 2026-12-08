import base64
import html
import json
import urllib.parse
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import plotly.graph_objects as go
import requests
import extra_streamlit_components as stx

from datetime import date, datetime, time, timedelta
from pathlib import Path

from database import (
    init_db,
    register_user,
    authenticate_user,
    create_session_token,
    verify_session_token,
    load_user_workspace,
    save_pesanan,
    save_daftar_alat,
    save_bengkel_config,
    save_riwayat_tagihan,
    update_user_profile,
    update_user_password,
)
from prediction import (
    prediksi_durasi,
    ekstrak_pesanan_dari_teks,
    analisis_foto_alat,
)
from scheduler import buat_jadwal_produksi
from energy import hitung_batas_watt, buat_profil_beban, buat_profil_baseline_tanpa_optimasi
from finance import hitung_ekonomi


# =====================================================
# KONFIGURASI HALAMAN & INISIALISASI DATABASE
# =====================================================

icon_file = Path(__file__).with_name("logo_icon.png")
st.set_page_config(
    page_title="MAECO — Sistem Pengatur Produksi Batik",
    page_icon=str(icon_file) if icon_file.exists() else None,
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Cookie manager untuk mempertahankan sesi login setelah halaman di-refresh.
cookie_manager = stx.CookieManager()

init_db()

css = Path(__file__).with_name("style.css")
if css.exists():
    st.markdown(f"<style>{css.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def load_logo_base64():
    logo_file = Path(__file__).with_name("logo.png")
    if logo_file.exists():
        return base64.b64encode(logo_file.read_bytes()).decode("utf-8")
    return ""


def logout_user():
    try:
        cookie_manager.delete("maeco_session")
    except Exception:
        pass

    for key in [
        "user",
        "loaded_user_id",
        "pesanan",
        "bengkel",
        "daftar_alat",
        "riwayat_tagihan",
        "hasil_jadwal",
        "pesan_jadwal",
        "welcome_msg",
        "show_tutorial",
        "tutorial_step",
        "tutorial_checked_user",
    ]:
        st.session_state.pop(key, None)


LANGKAH_TUTORIAL = [
    {
        "judul": "1. Atur Profil & Daya Listrik Bengkel (Menu Bengkel)",
        "menu": "Bengkel",
        "ringkasan": (
            "Langkah pertama sebelum membuat jadwal adalah memastikan "
            "kapasitas listrik dan daftar alat bengkel sudah sesuai."
        ),
        "poin": [
            (
                "Pilih kapasitas daya meteran listrik bengkel "
                "(misalnya 900 VA, 1.300 VA, atau 2.200 VA)."
            ),
            "Atur jam mulai dan jam selesai kerja harian bengkel.",
            (
                "Periksa daftar alat produksi (seperti Kompor Malam, "
                "Oven Pengering, atau Pompa Air) beserta daya Watt masing-masing."
            ),
        ],
    },
    {
        "judul": "2. Masukkan Daftar Pesanan Kain (Menu Pesanan)",
        "menu": "Pesanan",
        "ringkasan": (
            "Catat seluruh pesanan batik yang harus dikerjakan agar "
            "sistem dapat menghitung durasi dan kebutuhan alatnya."
        ),
        "poin": [
            (
                "Gunakan fitur Pesan Suara WhatsApp untuk merekam atau "
                "mengunggah perintah pesanan secara cepat."
            ),
            (
                "Atau isi formulir Tambah Pesanan dengan memilih jenis batik, "
                "jumlah potong, harga jual per potong, dan batas waktu selesai."
            ),
        ],
    },
    {
        "judul": "3. Susun Jadwal & Nyalakan Alarm Alat (Menu Jadwal)",
        "menu": "Jadwal",
        "ringkasan": (
            "Sistem akan mengatur urutan pemakaian alat agar alat berdaya "
            "besar tidak menyala bersamaan dan listrik tidak anjlok."
        ),
        "poin": [
            (
                "Tekan tombol Susun Ulang Jadwal Produksi untuk mendapatkan "
                "pembagian jam nyala tiap alat."
            ),
            (
                "Gunakan fitur Alarm Pengingat yang otomatis berbunyi 5 menit "
                "sebelum jam selesai alat agar listrik tidak terbuang."
            ),
            (
                "Tekan Unduh Kartu Kerja untuk mencetak panduan jadwal bagi "
                "perajin di ruang produksi."
            ),
        ],
    },
    {
        "judul": "4. Pantau Ringkasan Hari Ini (Menu Beranda)",
        "menu": "Beranda",
        "ringkasan": (
            "Gunakan halaman Beranda sebagai papan pantau cepat "
            "setiap kali membuka aplikasi."
        ),
        "poin": [
            (
                "Lihat ringkasan daya listrik tertinggi, penghematan lonjakan "
                "daya, dan perkiraan laba bersih harian."
            ),
            (
                "Pantau urutan kerja dan grafik pemakaian listrik bengkel "
                "dalam satu tampilan ringkas."
            ),
        ],
    },
    {
        "judul": "5. Catat Tagihan Listrik Bulanan (Menu Riwayat)",
        "menu": "Riwayat",
        "ringkasan": (
            "Evaluasi penghematan biaya listrik bengkel setiap bulan "
            "setelah menerapkan penjadwalan alat."
        ),
        "poin": [
            (
                "Masukkan nama bulan, total produksi bulanan, perkiraan "
                "tagihan sebelumnya, dan tagihan listrik aktual."
            ),
            (
                "Pantau grafik perbandingan biaya untuk melihat selisih "
                "penghematan listrik bengkel Anda."
            ),
        ],
    },
]


@st.dialog("Panduan Penggunaan Aplikasi MAECO")
def render_tutorial_dialog():
    step = st.session_state.get("tutorial_step", 1)
    total = len(LANGKAH_TUTORIAL)
    data = LANGKAH_TUTORIAL[step - 1]

    st.progress(step / total)
    st.caption(f"Langkah {step} dari {total} • Buka menu: **{data['menu']}**")
    st.subheader(data["judul"])
    st.write(data["ringkasan"])

    for item in data["poin"]:
        st.markdown(f"- {item}")

    st.divider()
    col_kiri, col_tengah, col_kanan = st.columns([1.2, 1.2, 1.4])

    with col_kiri:
        if step > 1:
            if st.button("Sebelumnya", use_container_width=True):
                st.session_state.tutorial_step = step - 1
        else:
            if st.button("Lewati", use_container_width=True):
                st.session_state.show_tutorial = False
                st.rerun()

    with col_tengah:
        if step > 1:
            if st.button("Tutup", use_container_width=True):
                st.session_state.show_tutorial = False
                st.rerun()

    with col_kanan:
        if step < total:
            if st.button("Lanjut", type="primary", use_container_width=True):
                st.session_state.tutorial_step = step + 1
        else:
            if st.button("Selesai & Mulai", type="primary", use_container_width=True):
                st.session_state.show_tutorial = False
                st.session_state.tutorial_step = 1
                st.rerun()


def render_auth_page(logo_b64: str):
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64}" class="auth-logo" alt="Logo MAECO" />'
        if logo_b64 else '<div style="font-size:24px;font-weight:800;color:#0F4C29;margin-bottom:8px;">MAECO</div>'
    )

    st.markdown(
        f"""
        <div class="auth-hero">
            {logo_html}
            <div class="auth-subtitle">
                Sistem Pengatur Jadwal Alat dan Daya Listrik
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, col_center, _ = st.columns([1, 2, 1])
    with col_center:
        tab_login, tab_register = st.tabs(["Masuk Akun", "Daftar Akun Baru"])

        with tab_login:
            with st.form("form_login"):
                login_user = st.text_input("Username", placeholder="Masukkan username bengkel")
                login_pass = st.text_input("Kata Sandi", type="password", placeholder="Masukkan kata sandi")
                submitted_login = st.form_submit_button(
                    "Masuk", type="primary", use_container_width=True
                )

                if submitted_login:
                    ok, user_data, msg = authenticate_user(login_user, login_pass)
                    if ok:
                        session_token = create_session_token(user_data["id"], expires_days=7)
                        cookie_manager.set(
                            "maeco_session",
                            session_token,
                            expires_at=datetime.now() + timedelta(days=7),
                        )
                        st.session_state.user = user_data
                        st.session_state.loaded_user_id = None
                        st.session_state.hasil_jadwal = None
                        st.session_state.welcome_msg = f"Selamat datang kembali, {user_data['nama_pemilik']}!"
                        st.rerun()
                    else:
                        st.error(msg)

            st.markdown(
                """
                <div class="demo-hint">
                    <strong>Akun Demo:</strong><br>
                    Username: <code>demo</code> &nbsp;|&nbsp; Kata Sandi: <code>maeco123</code>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with tab_register:
            with st.form("form_register"):
                reg_bengkel = st.text_input(
                    "Nama Bengkel Batik *",
                    placeholder="Contoh: Batik Cap Sekar Arum",
                )
                reg_pemilik = st.text_input(
                    "Nama Pemilik / Penanggung Jawab *",
                    placeholder="Contoh: Budi Santoso",
                )
                reg_wa = st.text_input(
                    "Nomor WhatsApp (Opsional)",
                    placeholder="Contoh: 081234567890",
                )
                reg_user = st.text_input(
                    "Username *",
                    placeholder="Huruf kecil tanpa spasi, contoh: sekararum",
                )
                r1, r2 = st.columns(2)
                reg_pass = r1.text_input(
                    "Kata Sandi *",
                    type="password",
                    placeholder="Minimal 6 karakter",
                )
                reg_pass2 = r2.text_input(
                    "Ulangi Kata Sandi *",
                    type="password",
                    placeholder="Ketik ulang sandi",
                )

                submitted_reg = st.form_submit_button(
                    "Daftar dan Masuk Sekarang", type="primary", use_container_width=True
                )

                if submitted_reg:
                    if reg_pass != reg_pass2:
                        st.error("Konfirmasi kata sandi tidak sama.")
                    else:
                        ok, user_data, msg = register_user(
                            reg_user, reg_bengkel, reg_pemilik, reg_wa, reg_pass
                        )
                        if ok:
                            session_token = create_session_token(user_data["id"], expires_days=7)
                            cookie_manager.set(
                                "maeco_session",
                                session_token,
                                expires_at=datetime.now() + timedelta(days=7),
                            )
                            st.session_state.user = user_data
                            st.session_state.loaded_user_id = None
                            st.session_state.hasil_jadwal = None
                            st.session_state.show_tutorial = True
                            st.session_state.tutorial_step = 1
                            st.session_state.welcome_msg = (
                                f"Akun '{user_data['nama_bengkel']}' berhasil dibuat dan siap digunakan!"
                            )
                            st.rerun()
                        else:
                            st.error(msg)


logo_b64 = load_logo_base64()

# Pulihkan akun dari cookie jika session_state hilang (misalnya setelah refresh).
if st.session_state.get("user") is None:
    try:
        saved_token = cookie_manager.get("maeco_session")
        if saved_token:
            restored_user = verify_session_token(saved_token)
            if restored_user:
                st.session_state.user = restored_user
                st.session_state.loaded_user_id = None
            else:
                cookie_manager.delete("maeco_session")
    except Exception:
        # Jika cookie belum tersedia pada render pertama, halaman login tetap ditampilkan.
        pass

if "user" not in st.session_state or st.session_state.user is None:
    render_auth_page(logo_b64)
    st.stop()


# =====================================================
# MUAT DATA WORKSPACE PENGGUNA DARI DATABASE
# =====================================================

current_user = st.session_state.user

if st.session_state.get("loaded_user_id") != current_user["id"]:
    workspace = load_user_workspace(current_user["id"])
    st.session_state.pesanan = workspace["pesanan"]
    st.session_state.bengkel = workspace["bengkel"]
    st.session_state.daftar_alat = workspace["daftar_alat"]
    st.session_state.riwayat_tagihan = workspace["riwayat_tagihan"]
    st.session_state.loaded_user_id = current_user["id"]
    st.session_state.hasil_jadwal = None

if "hasil_jadwal" not in st.session_state:
    st.session_state.hasil_jadwal = None

if "pesan_jadwal" not in st.session_state:
    st.session_state.pesan_jadwal = ""

if "transkrip_suara" not in st.session_state:
    st.session_state.transkrip_suara = ""

if "alarm_aktif" not in st.session_state:
    st.session_state.alarm_aktif = True

if "show_tutorial" not in st.session_state:
    st.session_state.show_tutorial = False

if "tutorial_step" not in st.session_state:
    st.session_state.tutorial_step = 1

if st.session_state.get("tutorial_checked_user") != current_user["id"]:
    st.session_state.tutorial_checked_user = current_user["id"]
    if st.session_state.pesanan.empty:
        st.session_state.show_tutorial = True
        st.session_state.tutorial_step = 1


# =====================================================
# FUNGSI BANTU
# =====================================================

def transkripsikan_audio_tokenkoding(audio_file):
    """Mengirim audio ke API transkripsi TokenKoding dan mengembalikan teks."""
    api_key = st.secrets.get("TOKENKODING_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "API key TokenKoding belum diatur. Tambahkan TOKENKODING_API_KEY "
            "pada Streamlit Cloud → Settings → Secrets."
        )

    audio_bytes = audio_file.getvalue()
    if not audio_bytes:
        raise ValueError("Berkas audio kosong. Silakan rekam atau unggah ulang.")

    nama_file = getattr(audio_file, "name", None) or "rekaman.wav"
    tipe_file = getattr(audio_file, "type", None) or "application/octet-stream"

    response = requests.post(
        "https://api.tokenkoding.id/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {api_key}"},
        data={
            "model": "transkrip-1",
            "language": "id",
            "response_format": "json",
        },
        files={"file": (nama_file, audio_bytes, tipe_file)},
        timeout=(20, 600),
    )

    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        try:
            detail = response.json().get("error", {}).get("message")
        except (ValueError, AttributeError):
            detail = response.text[:500]
        raise RuntimeError(
            detail or f"Permintaan transkripsi gagal (HTTP {response.status_code})."
        ) from exc

    try:
        hasil = response.json()
    except ValueError as exc:
        raise RuntimeError("Respons API bukan JSON yang valid.") from exc

    teks = hasil.get("text", "") if isinstance(hasil, dict) else ""
    if not isinstance(teks, str) or not teks.strip():
        raise RuntimeError("API berhasil merespons, tetapi teks transkripsi kosong.")

    return teks.strip()


cfg = st.session_state.bengkel
orders = st.session_state.pesanan.copy()
safe_watt = hitung_batas_watt(cfg["va"], 0.85)


def operations_from_orders(order_df):
    rows = []
    for _, order in order_df.iterrows():
        tahapan = prediksi_durasi(order["Jenis"], order["Kuantitas"], st.session_state.daftar_alat)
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


def hitung_ulang():
    if orders.empty or cfg["work_end"] <= cfg["work_start"]:
        st.session_state.hasil_jadwal = None
        if orders.empty:
            st.session_state.pesan_jadwal = "Belum ada pesanan aktif. Tambahkan pesanan pada menu Pesanan."
        return
    ops_df = operations_from_orders(orders)
    res, msg = buat_jadwal_produksi(
        ops_df,
        safe_watt,
        cfg,
        cfg["work_start"],
        cfg["work_end"],
        30
    )
    st.session_state.hasil_jadwal = res
    st.session_state.pesan_jadwal = msg


if st.session_state.hasil_jadwal is None and not orders.empty:
    hitung_ulang()


def get_economics(res):
    return hitung_ekonomi(
        orders,
        res,
        cfg["tariff"],
        cfg["pekerja"],
        cfg["upah"],
        cfg["bahan"]
    )


def buat_link_whatsapp(res, econ, nama_bengkel):
    lines = [
        f"*JADWAL PRODUKSI HARIAN MAECO — {nama_bengkel.upper()}*",
        f"Tanggal: {date.today().strftime('%d-%m-%Y')}",
        f"Daya Listrik Bengkel: {cfg['va']:,} VA (Status Aman)",
        ""
    ]
    for _, r in res.iterrows():
        daya_teks = f" ({int(r['Daya (Watt)'])} Watt)" if int(r["Daya (Watt)"]) > 0 else ""
        lines.append(f"- *{r['Mulai']} - {r['Selesai']}* | {r['Tahap']} - {r['Mesin']}{daya_teks} [{r['Kode']}]")
    lines.extend([
        "",
        f"Perkiraan Biaya Listrik: Rp {econ['Biaya Listrik']:,.0f}",
        f"Perkiraan Laba Bersih: Rp {econ['Estimasi Profit']:,.0f}",
        "Dikirim melalui Sistem MAECO"
    ])
    text = urllib.parse.quote("\n".join(lines))
    return f"https://wa.me/?text={text}"


def buat_berkas_kalender_alarm(res):
    sekarang_wib = datetime.utcnow() + timedelta(hours=7)
    tgl_str = sekarang_wib.strftime("%Y%m%d")
    baris = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MAECO//Pengingat Produksi Batik//ID"
    ]
    for idx, r in res.iterrows():
        if int(r["Daya (Watt)"]) <= 0:
            continue
        mulai_str = r["Mulai"].replace(":", "") + "00"
        selesai_str = r["Selesai"].replace(":", "") + "00"

        jam_selesai_dt = datetime.strptime(f"{tgl_str} {r['Selesai']}", "%Y%m%d %H:%M")
        peringatan_mati_dt = jam_selesai_dt - timedelta(minutes=5)
        mati_mulai_str = peringatan_mati_dt.strftime("%H%M%S")

        baris.extend([
            "BEGIN:VEVENT",
            f"UID:maeco-on-{tgl_str}-{idx}@maeco.my.id",
            f"DTSTAMP:{tgl_str}T070000",
            f"DTSTART:{tgl_str}T{mulai_str}",
            f"DTEND:{tgl_str}T{selesai_str}",
            f"SUMMARY:MAECO - Nyalakan {r['Mesin']} ({r['Tahap']})",
            f"DESCRIPTION:Nyalakan {r['Mesin']} ({int(r['Daya (Watt)'])} Watt) untuk {r['Kode']}. Matikan pukul {r['Selesai']} WIB.",
            "BEGIN:VALARM",
            "TRIGGER:-PT5M",
            "ACTION:DISPLAY",
            f"DESCRIPTION:5 menit lagi nyalakan {r['Mesin']} ({r['Kode']}).",
            "END:VALARM",
            "END:VEVENT",
            "BEGIN:VEVENT",
            f"UID:maeco-off-{tgl_str}-{idx}@maeco.my.id",
            f"DTSTAMP:{tgl_str}T070000",
            f"DTSTART:{tgl_str}T{mati_mulai_str}",
            f"DTEND:{tgl_str}T{selesai_str}",
            f"SUMMARY:ALARM MATIKAN ALAT - {r['Mesin']} (5 Menit Lagi)",
            f"DESCRIPTION:5 menit lagi pukul {r['Selesai']} WIB! Segera matikan {r['Mesin']} ({int(r['Daya (Watt)'])} Watt) untuk {r['Kode']}.",
            "BEGIN:VALARM",
            "TRIGGER:PT0S",
            "ACTION:DISPLAY",
            f"DESCRIPTION:5 menit lagi matikan {r['Mesin']} pukul {r['Selesai']} WIB!",
            "END:VALARM",
            "END:VEVENT",
        ])
    baris.append("END:VCALENDAR")
    return "\r\n".join(baris)


def buat_html_kartu_cetak(res, econ, logo_b64_str, nama_bengkel):
    safe_nama_bengkel = html.escape(nama_bengkel)
    logo_html = (
        f'<img src="data:image/png;base64,{logo_b64_str}" style="height:40px;width:auto;" alt="MAECO" />'
        if logo_b64_str else '<strong style="font-size:20px;color:#0F4C29;">MAECO</strong>'
    )
    baris_tabel = ""
    for _, r in res.iterrows():
        daya_str = f"{int(r['Daya (Watt)'])} Watt" if int(r["Daya (Watt)"]) > 0 else "Tanpa Listrik"
        baris_tabel += f"""
        <tr>
            <td><strong>{r['Mulai']} - {r['Selesai']}</strong></td>
            <td>{r['Kode']}</td>
            <td>{r['Tahap']}</td>
            <td>{r['Mesin']}</td>
            <td>{daya_str}</td>
            <td>{int(r['Pekerja'])} orang</td>
            <td style="text-align:center;">[ &nbsp; ]</td>
        </tr>
        """

    return f"""
    <!DOCTYPE html>
    <html lang="id">
    <head>
        <meta charset="utf-8" />
        <title>Kartu Kerja Harian Bengkel - MAECO</title>
        <style>
            body {{ font-family: Arial, Helvetica, sans-serif; color: #0F172A; margin: 24px; }}
            .card {{ border: 2px solid #0F4C29; border-radius: 10px; padding: 20px; max-width: 820px; margin: auto; }}
            .top {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #0F4C29; padding-bottom: 12px; margin-bottom: 14px; }}
            h1 {{ font-size: 18px; margin: 0; color: #0F4C29; }}
            p.meta {{ font-size: 12.5px; margin: 4px 0 0; color: #334155; }}
            table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 10px; }}
            th {{ background: #ECFDF5; color: #0F4C29; border: 1px solid #94A3B8; padding: 8px; text-align: left; }}
            td {{ border: 1px solid #94A3B8; padding: 8px; }}
            .foot {{ margin-top: 14px; font-size: 12px; color: #334155; display: flex; justify-content: space-between; }}
            @media print {{ body {{ margin: 0; }} .card {{ border: 2px solid #0F4C29; }} }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="top">
                <div>
                    <h1>KARTU KERJA HARIAN — {safe_nama_bengkel.upper()}</h1>
                    <p class="meta">Tanggal: {date.today().strftime('%d %B %Y')} | Daya Listrik: {cfg['va']:,} VA (Batas Aman: {safe_watt:,} Watt)</p>
                </div>
                <div>{logo_html}</div>
            </div>
            <table>
                <thead>
                    <tr>
                        <th>Waktu</th>
                        <th>Kode</th>
                        <th>Tahap Pekerjaan</th>
                        <th>Alat Digunakan</th>
                        <th>Daya Listrik</th>
                        <th>Pekerja</th>
                        <th>Selesai</th>
                    </tr>
                </thead>
                <tbody>
                    {baris_tabel}
                </tbody>
            </table>
            <div class="foot">
                <span>Perkiraan Biaya Listrik: <strong>Rp {econ['Biaya Listrik']:,.0f}</strong></span>
                <span>Total Pesanan: <strong>{econ['Total Unit']} potong</strong></span>
                <span>Paraf Penanggung Jawab: _______________</span>
            </div>
        </div>
    </body>
    </html>
    """


# =====================================================
# HEADER LOGO, AKUN & STATUS LISTRIK
# =====================================================

result = st.session_state.hasil_jadwal
ops_current = operations_from_orders(orders) if not orders.empty else pd.DataFrame()

if result is not None and not result.empty:
    profile = buat_profil_beban(result, cfg["work_start"], cfg["work_end"])
    baseline_profile = buat_profil_baseline_tanpa_optimasi(ops_current, cfg["work_start"], cfg["work_end"])
    peak = int(profile["Daya (Watt)"].max()) if not profile.empty else 0
    baseline_peak = int(baseline_profile["Daya Tanpa Diatur (Watt)"].max()) if not baseline_profile.empty else peak
    economics = get_economics(result)
    status_html = '<span class="status-badge-ok"><span class="status-dot-ok"></span>Daya Listrik Aman</span>'
else:
    profile = pd.DataFrame()
    baseline_profile = pd.DataFrame()
    peak = 0
    baseline_peak = 0
    economics = get_economics(None)
    status_html = '<span class="status-badge-warn"><span class="status-dot-warn"></span>Perlu Penyesuaian Jadwal</span>'

logo_img_html = (
    f'<img src="data:image/png;base64,{logo_b64}" class="brand-logo" alt="Logo MAECO" />'
    if logo_b64 else '<strong style="font-size:20px;color:#0F4C29;">MAECO</strong>'
)

esc_bengkel = html.escape(current_user["nama_bengkel"])
esc_username = html.escape(current_user["username"])

st.markdown(
    f"""
    <div class="brand-header">
        <div class="brand-left">
            {logo_img_html}
            <div class="brand-tagline">
                {esc_bengkel}
            </div>
        </div>
        <div class="brand-right">
            <span class="user-pill">@{esc_username}</span>
            {status_html}
        </div>
    </div>
    """,
    unsafe_allow_html=True
)

_, col_panduan = st.columns([4, 1.3])
with col_panduan:
    if st.button("Panduan Penggunaan", use_container_width=True):
        st.session_state.tutorial_step = 1
        st.session_state.show_tutorial = True
        st.rerun()

if st.session_state.get("show_tutorial", False):
    render_tutorial_dialog()

if "welcome_msg" in st.session_state and st.session_state.welcome_msg:
    st.toast(st.session_state.welcome_msg)
    st.session_state.welcome_msg = ""


# =====================================================
# NAVIGASI UTAMA (ATAS PADA KOMPUTER, BAWAH PADA PONSEL)
# =====================================================

with st.container():
    st.markdown('<div id="maeco-nav-anchor"></div>', unsafe_allow_html=True)
    page = st.radio(
        "Menu Utama",
        ["Beranda", "Pesanan", "Jadwal", "Riwayat", "Bengkel"],
        horizontal=True,
        label_visibility="collapsed"
    )


# =====================================================
# HALAMAN 1: BERANDA
# =====================================================

if page == "Beranda":

    if result is None or result.empty:
        st.warning(st.session_state.pesan_jadwal or "Belum ada jadwal produksi aktif.")
        if st.button("Susun Ulang Jadwal", type="primary", use_container_width=True):
            hitung_ulang()
            st.rerun()
    else:
        hemat_pct = round(((baseline_peak - peak) / baseline_peak) * 100) if baseline_peak > peak else 0

        c1, c2 = st.columns(2)
        with c1:
            st.markdown(
                f"""
                <div class="kpi-box kpi-top-green">
                    <div class="kpi-label">Daya Listrik Tertinggi</div>
                    <div class="kpi-num">{peak:,} Watt</div>
                    <div class="kpi-note">Aman di bawah batas {safe_watt:,} Watt</div>
                </div>
                """,
                unsafe_allow_html=True
            )
        with c2:
            st.markdown(
                f"""
                <div class="kpi-box kpi-top-gold">
                    <div class="kpi-label">Penurunan Lonjakan Daya</div>
                    <div class="kpi-num">Hemat {hemat_pct}%</div>
                    <div class="kpi-note-muted">Mencegah listrik padam saat pemanasan</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        c3, c4 = st.columns(2)
        with c3:
            st.markdown(
                f"""
                <div class="kpi-box kpi-top-blue">
                    <div class="kpi-label">Perkiraan Biaya Listrik</div>
                    <div class="kpi-num">Rp {economics['Biaya Listrik']:,.0f}</div>
                    <div class="kpi-note-muted">Rata-rata Rp {economics['Listrik per Unit']:,.0f} per potong</div>
                </div>
                """,
                unsafe_allow_html=True
            )
        with c4:
            st.markdown(
                f"""
                <div class="kpi-box kpi-top-green">
                    <div class="kpi-label">Perkiraan Laba Bersih</div>
                    <div class="kpi-num">Rp {economics['Estimasi Profit']:,.0f}</div>
                    <div class="kpi-note">Dari total {economics['Total Unit']} potong pesanan</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        wa_url = buat_link_whatsapp(result, economics, current_user["nama_bengkel"])
        st.markdown(
            f'<a href="{wa_url}" target="_blank" class="wa-share-btn">Kirim Jadwal dan Laporan ke WhatsApp</a>',
            unsafe_allow_html=True
        )

        # Ringkasan Alarm Pengingat Berikutnya
        alat_berdaya = result[result["Daya (Watt)"] > 0]
        if not alat_berdaya.empty and st.session_state.alarm_aktif:
            berikutnya = alat_berdaya.iloc[0]
            st.markdown(
                f"""
                <div class="clean-card">
                    <div class="card-title">Pengingat Alarm Alat Listrik</div>
                    <div class="step-item step-item-high">
                        <div class="step-time-gold">Pukul {berikutnya['Mulai']} - {berikutnya['Selesai']}</div>
                        <div class="step-info">
                            <div class="step-name">Nyalakan {berikutnya['Mesin']} ({int(berikutnya['Daya (Watt)'])} Watt)</div>
                            <div class="step-meta">Pesanan {berikutnya['Kode']} — Matikan alat tepat pukul {berikutnya['Selesai']} WIB.</div>
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        # Urutan Kerja Hari Ini
        st.markdown('<div class="clean-card"><div class="card-title">Urutan Kerja dan Penggunaan Alat Hari Ini</div>', unsafe_allow_html=True)
        for _, row in result.iterrows():
            is_electric = int(row["Daya (Watt)"]) > 0
            item_cls = "step-item step-item-high" if is_electric else "step-item"
            watt_info = f" | Daya: {int(row['Daya (Watt)'])} Watt" if is_electric else " | Tanpa Listrik"
            st.markdown(
                f"""
                <div class="{item_cls}">
                    <div class="step-time">{row['Mulai']} - {row['Selesai']}</div>
                    <div class="step-info">
                        <div class="step-name">{row['Tahap']} ({row['Kode']})</div>
                        <div class="step-meta">Alat: <strong>{row['Mesin']}</strong>{watt_info} | Pekerja: {int(row['Pekerja'])} orang</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )
        st.markdown("</div>", unsafe_allow_html=True)

        # Grafik Pemakaian Listrik
        st.markdown('<div class="clean-card"><div class="card-title">Grafik Pemakaian Daya Listrik Bengkel</div>', unsafe_allow_html=True)
        fig = go.Figure()
        if not baseline_profile.empty:
            fig.add_trace(go.Scatter(
                x=baseline_profile["Waktu"],
                y=baseline_profile["Daya Tanpa Diatur (Watt)"],
                mode="lines",
                name="Jika Dinyalakan Bersamaan",
                line=dict(color="#D97706", width=2, dash="dot")
            ))
        fig.add_trace(go.Scatter(
            x=profile["Waktu"],
            y=profile["Daya (Watt)"],
            mode="lines+markers",
            name="Jadwal Aman MAECO",
            fill="tozeroy",
            fillcolor="rgba(20, 108, 59, 0.15)",
            line=dict(color="#146C3B", width=3)
        ))
        fig.add_hline(
            y=safe_watt,
            line_dash="dash",
            line_color="#DC2626",
            annotation_text=f"Batas Aman ({safe_watt:,} Watt)",
            annotation_position="top right"
        )
        fig.update_layout(
            template="plotly_white",
            height=265,
            margin=dict(l=5, r=5, t=15, b=5),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
            yaxis_title="Watt",
            xaxis_title=""
        )
        st.plotly_chart(fig, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)


# =====================================================
# HALAMAN 2: PESANAN (PESAN SUARA WHATSAPP & MANUAL)
# =====================================================

elif page == "Pesanan":

    # Fitur Pesan Suara WhatsApp
    st.markdown(
        """
        <div class="clean-card">
            <div class="card-title">Catat Pesanan melalui Pesan Suara WhatsApp</div>
            <div class="card-subtitle">
                Rekam suara secara langsung atau unggah berkas pesan suara dari pelanggan WhatsApp untuk mengubahnya menjadi daftar pesanan.
            </div>
        """,
        unsafe_allow_html=True
    )

    v1, v2 = st.columns(2)
    with v1:
        rekaman_suara = st.audio_input("Rekam perintah suara pesanan")
    with v2:
        berkas_suara = st.file_uploader(
            "Atau unggah berkas suara WhatsApp",
            type=["ogg", "mp3", "wav", "m4a"],
            label_visibility="visible"
        )

    if st.button("Contoh Suara: 45 Potong Batik Cap, Harga 80 Ribu, tenggat 3 Hari", use_container_width=True):
        st.session_state.transkrip_suara = "Pesan 45 potong batik cap harga jual per potong 80 ribu tenggat 3 hari lagi"
        st.rerun()

    sumber_audio = rekaman_suara if rekaman_suara is not None else berkas_suara

    if sumber_audio is not None:
        st.audio(sumber_audio)
        if st.button(
            "Transkripsikan Audio",
            type="primary",
            use_container_width=True,
            key="btn_transkripsikan_tokenkoding",
        ):
            try:
                with st.spinner("Sedang mengirim audio dan membuat transkripsi..."):
                    st.session_state.transkrip_suara = transkripsikan_audio_tokenkoding(
                        sumber_audio
                    )
                st.success("Transkripsi berhasil. Periksa dan edit teks sebelum menyimpan pesanan.")
            except requests.exceptions.Timeout:
                st.error(
                    "Proses transkripsi melewati batas waktu tunggu. "
                    "Coba lagi dengan audio yang lebih pendek atau periksa hasilnya di dasbor TokenKoding."
                )
            except requests.exceptions.RequestException as exc:
                st.error(f"Gagal terhubung ke layanan TokenKoding: {exc}")
            except (ValueError, RuntimeError) as exc:
                st.error(str(exc))

    teks_pesanan = st.text_input(
        "Hasil transkripsi suara atau ketik pesan pesanan:",
        value=st.session_state.transkrip_suara,
        placeholder="Contoh: Pesan 45 potong batik cap harga jual per potong 80 ribu tenggat 3 hari lagi"
    )
    st.session_state.transkrip_suara = teks_pesanan

    if st.button("Masukkan ke Daftar Pesanan", type="primary", use_container_width=True):
        parsed = ekstrak_pesanan_dari_teks(teks_pesanan)
        if not parsed:
            st.warning("Sebutkan jumlah, jenis batik, harga, dan tenggat, contoh: '45 potong batik cap harga 80 ribu tenggat 3 hari'.")
        else:
            new_rows = []
            idx_base = len(st.session_state.pesanan)
            existing_codes = st.session_state.pesanan["Kode"].tolist() if not st.session_state.pesanan.empty else []
            for idx_p, item in enumerate(parsed, start=1):
                new_code = f"ORD-{idx_base + idx_p:03d}"
                while new_code in existing_codes:
                    idx_base += 1
                    new_code = f"ORD-{idx_base + idx_p:03d}"
                existing_codes.append(new_code)
                new_rows.append({
                    "Kode": new_code,
                    "Jenis": item["Jenis"],
                    "Kuantitas": item["Kuantitas"],
                    "Satuan": item["Satuan"],
                    "Batas Waktu": date.today() + timedelta(days=int(item.get("tenggat Hari", 2))),
                    "Harga Jual": item["Harga Jual"]
                })
            st.session_state.pesanan = pd.concat([st.session_state.pesanan, pd.DataFrame(new_rows)], ignore_index=True)
            save_pesanan(current_user["id"], st.session_state.pesanan)
            st.session_state.hasil_jadwal = None
            st.session_state.transkrip_suara = ""
            st.success(f"Sebanyak {len(new_rows)} pesanan berhasil ditambahkan dan disimpan ke database.")
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    # Formulir Tambah Pesanan
    st.markdown('<div class="clean-card"><div class="card-title">Tambah Pesanan</div>', unsafe_allow_html=True)
    with st.form("form_pesanan", clear_on_submit=True):
        f1, f2 = st.columns(2)
        next_num = len(st.session_state.pesanan) + 1
        kind = f1.selectbox(
            "Jenis Produk Batik",
            ["Batik Cap", "Batik Tulis", "Sablon/Printing"],
            index=None,
            placeholder="Input jenis"
        )
        qty = f2.number_input(
            "Jumlah Kain (Potong)",
            min_value=1,
            max_value=10000,
            value=None,
            step=1,
            placeholder="Input jumlah"
        )

        f3, f4 = st.columns(2)
        price = f3.number_input(
            "Harga Jual per Potong (Rp)",
            min_value=0,
            max_value=50000000,
            value=None,
            step=5000,
            placeholder="Input harga"
        )
        tenggat = f4.date_input(
            "Batas Waktu Selesai",
            value=None,
            format="YYYY/MM/DD"
        )

        if st.form_submit_button("Simpan Pesanan Baru", type="primary", use_container_width=True):
            if kind is None or qty is None or price is None or tenggat is None:
                st.warning("Lengkapi seluruh kolom: Input jenis, Input jumlah, Input harga, dan Batas Waktu Selesai.")
            else:
                existing_codes = st.session_state.pesanan["Kode"].tolist() if not st.session_state.pesanan.empty else []
                code = f"ORD-{next_num:03d}"
                while code in existing_codes:
                    next_num += 1
                    code = f"ORD-{next_num:03d}"
                new_row = pd.DataFrame([{
                    "Kode": code,
                    "Jenis": kind,
                    "Kuantitas": int(qty),
                    "Satuan": "potong",
                    "Batas Waktu": tenggat,
                    "Harga Jual": int(price)
                }])
                st.session_state.pesanan = pd.concat([st.session_state.pesanan, new_row], ignore_index=True)
                save_pesanan(current_user["id"], st.session_state.pesanan)
                st.session_state.hasil_jadwal = None
                st.success("Pesanan baru berhasil disimpan ke database.")
                st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    # Daftar Pesanan Aktif
    st.markdown('<div class="clean-card"><div class="card-title">Daftar Pesanan Aktif</div>', unsafe_allow_html=True)
    st.dataframe(
        st.session_state.pesanan[["Kode", "Jenis", "Kuantitas", "Harga Jual", "Batas Waktu"]],
        use_container_width=True,
        hide_index=True
    )

    if not st.session_state.pesanan.empty:
        d1, d2 = st.columns([2, 1])
        pilih_hapus = d1.selectbox("Pilih kode pesanan yang akan dihapus", st.session_state.pesanan["Kode"].tolist(), label_visibility="collapsed")
        if d2.button("Hapus Pesanan", use_container_width=True):
            st.session_state.pesanan = st.session_state.pesanan[st.session_state.pesanan["Kode"] != pilih_hapus].reset_index(drop=True)
            save_pesanan(current_user["id"], st.session_state.pesanan)
            st.session_state.hasil_jadwal = None
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    # Rincian Biaya Produksi dan Laba
    if economics["Total Unit"] > 0:
        st.markdown(
            f"""
            <div class="clean-card">
                <div class="card-title">Rincian Biaya Produksi dan Laba Bersih</div>
                <div class="step-item">
                    <div class="step-info"><div class="step-name">Rata-Rata Biaya Bahan, Listrik, dan Upah per Potong</div></div>
                    <div class="step-time">Rp {economics['Modal per Unit']:,.0f}</div>
                </div>
                <div class="step-item step-item-high">
                    <div class="step-info"><div class="step-name">Perkiraan Laba Bersih Keseluruhan ({economics['Total Unit']} potong)</div></div>
                    <div class="step-time-gold">Rp {economics['Estimasi Profit']:,.0f}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )


# =====================================================
# HALAMAN 3: JADWAL, ALARM & CETAK KARTU KERJA
# =====================================================

elif page == "Jadwal":

    if st.button("Susun Ulang Jadwal Produksi", type="primary", use_container_width=True):
        hitung_ulang()
        st.rerun()

    if result is not None and not result.empty:
        # Fitur Alarm Pengingat Pergantian Alat
        st.markdown(
            """
            <div class="clean-card">
                <div class="card-title">Alarm Pengingat Pergantian Alat</div>
                <div class="card-subtitle">
                    Atur pengingat bunyi dan notifikasi kalender ponsel agar pekerja menyalakan serta mematikan alat pemanas tepat waktu.
                </div>
            """,
            unsafe_allow_html=True
        )

        st.session_state.alarm_aktif = st.toggle(
            "Aktifkan Alarm Pergantian Alat Hari Ini",
            value=st.session_state.alarm_aktif
        )

        alat_listrik = result[result["Daya (Watt)"] > 0]
        if st.session_state.alarm_aktif and not alat_listrik.empty:
            for _, r_alarm in alat_listrik.iterrows():
                st.markdown(
                    f"""
                    <div class="step-item step-item-high">
                        <div class="step-time-gold">{r_alarm['Mulai']} - {r_alarm['Selesai']}</div>
                        <div class="step-info">
                            <div class="step-name">Alarm: {r_alarm['Mesin']} ({int(r_alarm['Daya (Watt)'])} Watt)</div>
                            <div class="step-meta">Nyalakan pukul {r_alarm['Mulai']} WIB dan matikan tepat pukul {r_alarm['Selesai']} WIB ({r_alarm['Kode']}).</div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )

            jadwal_alarm_json = json.dumps(
                alat_listrik[["Mulai", "Selesai", "Mesin", "Daya (Watt)", "Kode"]].to_dict(orient="records")
            )

            components.html(
                f"""
                <div style="font-family: 'Plus Jakarta Sans', Arial, sans-serif; margin-top: 6px;">
                    <div style="display: flex; gap: 8px;">
                        <button id="btn-alarm" onclick="bunyikanAlarm('Pengujian suara alarm bengkel')" style="
                            flex: 2;
                            background: #0F4C29;
                            color: #FFFFFF;
                            border: none;
                            border-radius: 10px;
                            padding: 12px 14px;
                            font-size: 13.5px;
                            font-weight: 700;
                            cursor: pointer;
                        ">Uji Bunyi Alarm</button>
                        <button id="btn-stop" onclick="hentikanAlarm()" style="
                            flex: 1;
                            background: #DC2626;
                            color: #FFFFFF;
                            border: none;
                            border-radius: 10px;
                            padding: 12px 14px;
                            font-size: 13.5px;
                            font-weight: 700;
                            cursor: pointer;
                        ">Matikan Suara</button>
                    </div>
                    <div id="status-alarm" style="font-size: 12.5px; color: #146C3B; font-weight: 600; margin-top: 8px; text-align: center;">
                        Pemantau otomatis aktif (WIB) — Alarm berbunyi 5 menit sebelum jam selesai alat.
                    </div>
                </div>

                <script>
                const JADWAL_ALAT = {jadwal_alarm_json};
                let audioCtx = null;
                let alarmInterval = null;
                let alarmTimeout = null;
                const sudahBerbunyi = new Set();

                function hentikanAlarm() {{
                    if (alarmInterval) {{
                        clearInterval(alarmInterval);
                        alarmInterval = null;
                    }}
                    if (alarmTimeout) {{
                        clearTimeout(alarmTimeout);
                        alarmTimeout = null;
                    }}
                    if (audioCtx && audioCtx.state !== 'closed') {{
                        audioCtx.close().catch(() => {{}});
                        audioCtx = null;
                    }}
                    const st = document.getElementById('status-alarm');
                    st.style.color = '#146C3B';
                    st.innerText = 'Alarm dimatikan. Pemantau 5 menit sebelum alat mati tetap aktif.';
                }}

                function mainkanNadaLonceng(ctx) {{
                    const now = ctx.currentTime;
                    const nada = [659.25, 830.61, 987.77, 1318.51, 987.77];
                    nada.forEach((freq, i) => {{
                        const osc = ctx.createOscillator();
                        const gain = ctx.createGain();
                        osc.type = 'sine';
                        osc.frequency.setValueAtTime(freq, now + i * 0.24);
                        gain.gain.setValueAtTime(0.42, now + i * 0.24);
                        gain.gain.exponentialRampToValueAtTime(0.005, now + i * 0.24 + 0.35);
                        osc.connect(gain);
                        gain.connect(ctx.destination);
                        osc.start(now + i * 0.24);
                        osc.stop(now + i * 0.24 + 0.36);
                    }});
                }}

                function bunyikanAlarm(pesanStatus) {{
                    hentikanAlarm();
                    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
                    if (audioCtx.state === 'suspended') {{
                        audioCtx.resume();
                    }}

                    mainkanNadaLonceng(audioCtx);
                    alarmInterval = setInterval(() => {{
                        if (audioCtx) mainkanNadaLonceng(audioCtx);
                    }}, 1250);

                    alarmTimeout = setTimeout(() => {{
                        hentikanAlarm();
                    }}, 6500);

                    const st = document.getElementById('status-alarm');
                    st.style.color = '#B45309';
                    st.innerText = pesanStatus;
                }}

                function menitKeHHMM(totalMenit) {{
                    const mNorm = ((totalMenit % 1440) + 1440) % 1440;
                    const hh = String(Math.floor(mNorm / 60)).padStart(2, '0');
                    const mm = String(mNorm % 60).padStart(2, '0');
                    return `${{hh}}:${{mm}}`;
                }}

                function cekJadwalWIB() {{
                    const parts = new Intl.DateTimeFormat('en-GB', {{
                        timeZone: 'Asia/Jakarta',
                        hour: '2-digit',
                        minute: '2-digit',
                        hour12: false
                    }}).formatToParts(new Date());
                    const jam = parts.find(p => p.type === 'hour').value;
                    const menit = parts.find(p => p.type === 'minute').value;
                    const sekarangHHMM = `${{jam}}:${{menit}}`;

                    JADWAL_ALAT.forEach((item, idx) => {{
                        const [sJam, sMnt] = item.Selesai.split(':').map(Number);
                        const waktuPeringatan = menitKeHHMM(sJam * 60 + sMnt - 5);
                        const kunci = `${{idx}}-${{waktuPeringatan}}`;

                        if (sekarangHHMM === waktuPeringatan && !sudahBerbunyi.has(kunci)) {{
                            sudahBerbunyi.add(kunci);
                            bunyikanAlarm(`PERINGATAN 5 MENIT LAGI: Matikan ${{item.Mesin}} pukul ${{item.Selesai}} WIB (${{item.Kode}})!`);
                        }}
                    }});
                }}

                setInterval(cekJadwalWIB, 5000);
                </script>
                """,
                height=92
            )
            ics_data = buat_berkas_kalender_alarm(result)
            st.download_button(
                "Unduh Pengingat Alarm ke Kalender Ponsel",
                ics_data.encode("utf-8"),
                "alarm_produksi_maeco.ics",
                "text/calendar",
                use_container_width=True
            )
        st.markdown("</div>", unsafe_allow_html=True)

        # Fitur Cetak Kartu Kerja Harian
        st.markdown(
            """
            <div class="clean-card">
                <div class="card-title">Kartu Kerja Harian Bengkel</div>
            """,
            unsafe_allow_html=True
        )

        baris_preview = ""
        for _, r_card in result.iterrows():
            daya_lbl = f"{int(r_card['Daya (Watt)'])} Watt" if int(r_card["Daya (Watt)"]) > 0 else "Tanpa Listrik"
            baris_preview += (
                f"<tr>"
                f"<td><strong>{r_card['Mulai']} - {r_card['Selesai']}</strong></td>"
                f"<td>{r_card['Kode']}</td>"
                f"<td>{r_card['Tahap']}</td>"
                f"<td>{r_card['Mesin']}</td>"
                f"<td>{daya_lbl}</td>"
                f"<td>[ &nbsp; ]</td>"
                f"</tr>"
            )

        st.markdown(
            f"""
            <div class="printable-sheet">
                <div class="printable-header">
                    <div>
                        <div class="printable-title">KARTU KERJA HARIAN — {esc_bengkel.upper()}</div>
                        <div class="printable-sub">Tanggal: {date.today().strftime('%d-%m-%Y')} | Daya Listrik: {cfg['va']:,} VA (Batas Aman: {safe_watt:,} Watt)</div>
                    </div>
                    <div><strong>MAECO</strong></div>
                </div>
                <table class="printable-table">
                    <thead>
                        <tr>
                            <th>Waktu</th>
                            <th>Kode</th>
                            <th>Tahap Kerja</th>
                            <th>Alat</th>
                            <th>Daya</th>
                            <th>Selesai</th>
                        </tr>
                    </thead>
                    <tbody>
                        {baris_preview}
                    </tbody>
                </table>
                <div class="printable-footer">
                    Perkiraan Biaya Listrik: <strong>Rp {economics['Biaya Listrik']:,.0f}</strong> | Total Pesanan: <strong>{economics['Total Unit']} potong</strong>
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        html_kartu = buat_html_kartu_cetak(result, economics, logo_b64, current_user["nama_bengkel"])
        st.download_button(
            "Unduh Kartu Kerja",
            html_kartu.encode("utf-8"),
            f"kartu_kerja_maeco_{date.today().strftime('%Y%m%d')}.html",
            "text/html",
            use_container_width=True
        )
        st.markdown("</div>", unsafe_allow_html=True)

    # Pemeriksaan Kendala Operasional
    st.markdown('<div class="clean-card"><div class="card-title">Pemeriksaan Kendala Operasional Bengkel</div>', unsafe_allow_html=True)
    s1, s2 = st.columns(2)
    izin = s1.number_input("Jumlah pekerja berhalangan hadir", 0, max(0, int(cfg["pekerja"]) - 1), 0)
    kompor_rusak = s2.number_input("Jumlah kompor malam tidak beroperasi", 0, int(cfg["kompor"]), 0)

    if st.button("Periksa Kesiapan Jadwal", use_container_width=True):
        if orders.empty:
            st.warning("Tambahkan pesanan terlebih dahulu sebelum memeriksa kesiapan jadwal.")
        else:
            sim_cfg = dict(cfg)
            sim_cfg["pekerja"] = cfg["pekerja"] - izin
            sim_cfg["kompor"] = cfg["kompor"] - kompor_rusak
            sim_res, sim_msg = buat_jadwal_produksi(
                operations_from_orders(orders),
                safe_watt,
                sim_cfg,
                cfg["work_start"],
                cfg["work_end"],
                30
            )
            if sim_res is None:
                st.error(sim_msg)
            else:
                st.success(f"Seluruh pesanan tetap dapat diselesaikan tepat waktu pada pukul {sim_res['Selesai'].max()} WIB.")
    st.markdown("</div>", unsafe_allow_html=True)


# =====================================================
# HALAMAN 4: RIWAYAT TAGIHAN DAN PENGHEMATAN
# =====================================================

elif page == "Riwayat":

    df_riwayat = st.session_state.riwayat_tagihan.copy()
    df_gabung = df_riwayat.copy()

    if df_gabung.empty:
        df_gabung = pd.DataFrame(columns=[
            "Bulan", "Produksi (Potong)", "Tagihan Sebelum (Rp)",
            "Tagihan Sesudah (Rp)", "Listrik Padam"
        ])

    df_gabung["Penghematan (Rp)"] = df_gabung["Tagihan Sebelum (Rp)"] - df_gabung["Tagihan Sesudah (Rp)"]

    total_hemat = int(df_gabung["Penghematan (Rp)"].sum()) if not df_gabung.empty else 0
    total_sebelum = int(df_gabung["Tagihan Sebelum (Rp)"].sum()) if not df_gabung.empty else 0
    rata_hemat_pct = round((total_hemat / total_sebelum) * 100) if total_sebelum > 0 else 0
    total_padam = int(df_gabung["Listrik Padam"].sum()) if not df_gabung.empty else 0

    r1, r2, r3 = st.columns(3)
    with r1:
        st.markdown(
            f"""
            <div class="kpi-box kpi-top-green">
                <div class="kpi-label">Total Penghematan Tagihan</div>
                <div class="kpi-num">Rp {total_hemat:,.0f}</div>
                <div class="kpi-note">Akumulasi penghematan listrik</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    with r2:
        st.markdown(
            f"""
            <div class="kpi-box kpi-top-gold">
                <div class="kpi-label">Rata-Rata Penurunan Biaya</div>
                <div class="kpi-num">{rata_hemat_pct}%</div>
                <div class="kpi-note-muted">Dibandingkan sebelum memakai MAECO</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    with r3:
        st.markdown(
            f"""
            <div class="kpi-box kpi-top-blue">
                <div class="kpi-label">Kejadian Listrik Padam</div>
                <div class="kpi-num">{total_padam} Kali</div>
                <div class="kpi-note">Daya terjaga di bawah batas meteran</div>
            </div>
            """,
            unsafe_allow_html=True
        )

    if df_gabung.empty:
        st.info(
            "Belum ada riwayat tagihan. Catat tagihan listrik bulan pertama Anda "
            "pada formulir di bawah, lalu grafik dan penghematan akan muncul di sini."
        )
    else:
        # Grafik Perbandingan Tagihan Bulanan
        st.markdown('<div class="clean-card"><div class="card-title">Grafik Perbandingan Tagihan Listrik Bulanan</div>', unsafe_allow_html=True)
        fig_bill = go.Figure()
        fig_bill.add_trace(go.Bar(
            x=df_gabung["Bulan"],
            y=df_gabung["Tagihan Sebelum (Rp)"],
            name="Sebelum Menggunakan MAECO",
            marker_color="#CBD5E1"
        ))
        fig_bill.add_trace(go.Bar(
            x=df_gabung["Bulan"],
            y=df_gabung["Tagihan Sesudah (Rp)"],
            name="Sesudah Menggunakan MAECO",
            marker_color="#146C3B"
        ))
        fig_bill.update_layout(
            barmode="group",
            template="plotly_white",
            height=280,
            margin=dict(l=5, r=5, t=15, b=5),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
            yaxis_title="Rupiah (Rp)",
            xaxis_title=""
        )
        st.plotly_chart(fig_bill, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)

        # Tabel Riwayat Lengkap
        st.markdown('<div class="clean-card"><div class="card-title">Rincian Riwayat Tagihan dan Penghematan</div>', unsafe_allow_html=True)
        st.dataframe(
            df_gabung[["Bulan", "Produksi (Potong)", "Tagihan Sebelum (Rp)", "Tagihan Sesudah (Rp)", "Penghematan (Rp)", "Listrik Padam"]],
            use_container_width=True,
            hide_index=True
        )
        st.markdown("</div>", unsafe_allow_html=True)

    # Form Catat Tagihan Bulan Baru
    st.markdown('<div class="clean-card"><div class="card-title">Catat Tagihan Listrik Bulanan Baru</div>', unsafe_allow_html=True)
    with st.form("form_tagihan", clear_on_submit=True):
        t1, t2 = st.columns(2)
        bulan_baru = t1.text_input(
            "Nama Bulan dan Tahun",
            value="",
            placeholder="Contoh: Januari 2027"
        )
        prod_baru = t2.number_input(
            "Total Produksi Bulanan (Potong)",
            min_value=1,
            max_value=100000,
            value=None,
            step=10,
            placeholder="Contoh: 520"
        )

        t3, t4 = st.columns(2)
        sebelum_baru = t3.number_input(
            "Perkiraan Tagihan Sebelumnya (Rp)",
            min_value=0,
            max_value=100000000,
            value=None,
            step=10000,
            placeholder="Contoh: 820000"
        )
        sesudah_baru = t4.number_input(
            "Tagihan Listrik Aktual (Rp)",
            min_value=0,
            max_value=100000000,
            value=None,
            step=10000,
            placeholder="Contoh: 580000"
        )

        if st.form_submit_button("Simpan Catatan Tagihan", type="primary", use_container_width=True):
            if not bulan_baru.strip() or prod_baru is None or sebelum_baru is None or sesudah_baru is None:
                st.warning("Lengkapi seluruh kolom catatan tagihan terlebih dahulu.")
                st.stop()
            baris_baru = pd.DataFrame([{
                "Bulan": bulan_baru,
                "Produksi (Potong)": int(prod_baru),
                "Tagihan Sebelum (Rp)": int(sebelum_baru),
                "Tagihan Sesudah (Rp)": int(sesudah_baru),
                "Listrik Padam": 0
            }])
            st.session_state.riwayat_tagihan = pd.concat([st.session_state.riwayat_tagihan, baris_baru], ignore_index=True)
            save_riwayat_tagihan(current_user["id"], st.session_state.riwayat_tagihan)
            st.success("Catatan tagihan bulanan berhasil disimpan ke database.")
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


# =====================================================
# HALAMAN 5: BENGKEL (AKUN, MEMFOTO ALAT & PENGATURAN DAYA)
# =====================================================

elif page == "Bengkel":

    # Kartu Profil Akun Bengkel & Logout
    st.markdown(
        f"""
        <div class="clean-card">
            <div class="card-title">Akun Bengkel Terdaftar</div>
            <div class="card-subtitle">
                Masuk sebagai <strong>{html.escape(current_user['nama_pemilik'])}</strong> (@{esc_username}) — <strong>{esc_bengkel}</strong>
            </div>
        """,
        unsafe_allow_html=True,
    )

    acc_col1, acc_col2 = st.columns([2, 1])
    with acc_col1:
        with st.expander("Ubah Profil Bengkel atau Kata Sandi"):
            with st.form("form_profil_bengkel"):
                upd_bengkel = st.text_input("Nama Bengkel Batik", value=current_user["nama_bengkel"])
                upd_pemilik = st.text_input("Nama Pemilik", value=current_user["nama_pemilik"])
                upd_wa = st.text_input("Nomor WhatsApp", value=current_user.get("no_wa", ""))
                if st.form_submit_button("Simpan Perubahan Profil", use_container_width=True):
                    ok, msg = update_user_profile(current_user["id"], upd_bengkel, upd_pemilik, upd_wa)
                    if ok:
                        st.session_state.user["nama_bengkel"] = upd_bengkel.strip()
                        st.session_state.user["nama_pemilik"] = upd_pemilik.strip()
                        st.session_state.user["no_wa"] = upd_wa.strip()
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            with st.form("form_ganti_sandi"):
                old_pw = st.text_input("Kata Sandi Lama", type="password")
                new_pw = st.text_input("Kata Sandi Baru (Minimal 6 karakter)", type="password")
                if st.form_submit_button("Perbarui Kata Sandi", use_container_width=True):
                    ok, msg = update_user_password(current_user["id"], old_pw, new_pw)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

    with acc_col2:
        if st.button("Keluar dari Akun", use_container_width=True):
            logout_user()
            st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)

    # Fitur Memfoto Alat untuk Identifikasi Daya Listrik
    st.markdown(
        """
        <div class="clean-card">
            <div class="card-title">Identifikasi Daya Listrik Alat melalui Foto</div>
            <div class="card-subtitle">
                Ambil foto alat produksi atau label spesifikasi daya listrik menggunakan kamera ponsel untuk mencatat kebutuhan dayanya secara otomatis.
            </div>
        """,
        unsafe_allow_html=True
    )

    f_cam, f_up = st.columns(2)
    with f_cam:
        foto_kamera = st.camera_input("Ambil foto alat atau label daya")
    with f_up:
        foto_galeri = st.file_uploader(
            "Atau unggah foto alat dari galeri",
            type=["jpg", "jpeg", "png"],
            label_visibility="visible"
        )

    foto_aktif = foto_kamera if foto_kamera is not None else foto_galeri
    if foto_aktif is not None:
        tahap_opsi = ["Persiapan Malam", "Pewarnaan", "Pengeringan", "Penyelesaian Akhir", "Persiapan Bahan"]

        # Nilai awal jika analisis foto gagal: pengguna tetap bisa mengisi manual.
        hasil_deteksi = {"nama": "", "daya": 500, "tahap": tahap_opsi[0]}
        analisis_berhasil = False

        try:
            with st.spinner("Menganalisis foto alat..."):
                hasil_analisis = analisis_foto_alat(foto_aktif)
            if not isinstance(hasil_analisis, dict):
                raise ValueError("Hasil analisis foto tidak dalam format yang diharapkan.")
            hasil_deteksi = {
                "nama": str(hasil_analisis.get("nama", "") or ""),
                "daya": int(hasil_analisis.get("daya", 500) or 500),
                "tahap": hasil_analisis.get("tahap", tahap_opsi[0]),
            }
            analisis_berhasil = bool(hasil_deteksi["nama"])
        except ValueError as exc:
            st.error(f"Foto belum bisa dianalisis: {exc}")
            st.info("Anda tetap bisa mengisi nama dan daya alat secara manual di bawah.")
        except Exception as exc:
            st.error(f"Terjadi kesalahan saat memproses foto: {exc}")
            st.info("Anda tetap bisa mengisi nama dan daya alat secara manual di bawah.")

        # Batasi nilai daya agar sesuai rentang input (50 - 10000 Watt).
        daya_awal = max(50, min(10000, hasil_deteksi["daya"]))

        col_img, col_det = st.columns([1, 2])
        with col_img:
            st.image(foto_aktif, caption="Foto Alat Terunggah", use_container_width=True)
        with col_det:
            if analisis_berhasil:
                st.success(f"Alat teridentifikasi: {hasil_deteksi['nama']} ({daya_awal} Watt)")

            nama_alat_baru = st.text_input("Nama Alat", value=hasil_deteksi["nama"])
            daya_alat_baru = st.number_input("Daya Listrik Alat (Watt)", 50, 10000, int(daya_awal), 50)

            # Menyesuaikan tahap hasil AI dengan pilihan yang tersedia
            tahap_hasil = hasil_deteksi["tahap"]
            index_tahap = (
                tahap_opsi.index(tahap_hasil)
                if tahap_hasil in tahap_opsi
                else 0
            )

            tahap_alat_baru = st.selectbox(
                "Tahap Penggunaan",
                tahap_opsi,
                index=index_tahap
            )
            if st.button("Simpan Alat ke Daftar Bengkel", type="primary", use_container_width=True):
                if not nama_alat_baru.strip():
                    st.warning("Nama alat tidak boleh kosong.")
                else:
                    nama_alat_baru = nama_alat_baru.strip()
                    st.session_state.daftar_alat = [
                        a for a in st.session_state.daftar_alat if a["nama"] != nama_alat_baru
                    ] + [{
                        "nama": nama_alat_baru,
                        "daya": int(daya_alat_baru),
                        "tahap": tahap_alat_baru,
                        "sumber": "Identifikasi Foto" if analisis_berhasil else "Input Manual"
                    }]
                    save_daftar_alat(current_user["id"], st.session_state.daftar_alat)
                    hitung_ulang()
                    st.success(f"Data daya {nama_alat_baru} ({int(daya_alat_baru)} Watt) telah disimpan ke database.")
                    st.rerun()

    st.markdown("<div style='margin-top:10px;font-weight:700;font-size:13.5px;color:#0F4C29;'>Daftar Peralatan Listrik Terdaftar:</div>", unsafe_allow_html=True)
    for alat in st.session_state.daftar_alat:
        st.markdown(
            f"""
            <div class="step-item">
                <div class="step-info">
                    <div class="step-name">{alat['nama']}</div>
                    <div class="step-meta">Tahap: {alat['tahap']} | Sumber data: {alat['sumber']}</div>
                </div>
                <div class="step-time">{int(alat['daya']):,} Watt</div>
            </div>
            """,
            unsafe_allow_html=True
        )
    st.markdown("</div>", unsafe_allow_html=True)

    # Pengaturan Daya Listrik PLN
    st.markdown('<div class="clean-card"><div class="card-title">Kapasitas Daya Listrik Bengkel</div>', unsafe_allow_html=True)
    p1, p2, p3, p4 = st.columns(4)
    if p1.button("900 VA", use_container_width=True):
        cfg["va"] = 900
        save_bengkel_config(current_user["id"], cfg)
        st.session_state.hasil_jadwal = None
        st.rerun()
    if p2.button("1.300 VA", use_container_width=True):
        cfg["va"] = 1300
        save_bengkel_config(current_user["id"], cfg)
        st.session_state.hasil_jadwal = None
        st.rerun()
    if p3.button("2.200 VA", use_container_width=True):
        cfg["va"] = 2200
        save_bengkel_config(current_user["id"], cfg)
        st.session_state.hasil_jadwal = None
        st.rerun()
    if p4.button("3.500 VA", use_container_width=True):
        cfg["va"] = 3500
        save_bengkel_config(current_user["id"], cfg)
        st.session_state.hasil_jadwal = None
        st.rerun()

    daftar_va = [900, 1300, 2200, 3500, 4400, 5500, 7700]
    va_baru = st.selectbox(
        "Atau pilih kapasitas meteran listrik PLN:",
        daftar_va,
        index=daftar_va.index(cfg["va"]) if cfg["va"] in daftar_va else 2
    )
    if va_baru != cfg["va"]:
        cfg["va"] = va_baru
        save_bengkel_config(current_user["id"], cfg)
        st.session_state.hasil_jadwal = None
        st.rerun()

    st.info(f"Batas aman pemakaian daya listrik bersamaan: {hitung_batas_watt(cfg['va'], 0.85):,} Watt")
    st.markdown("</div>", unsafe_allow_html=True)

    # Pengaturan Pekerja, Jumlah Alat, dan Jam Operasional
    st.markdown('<div class="clean-card"><div class="card-title">Jam Operasional, Pekerja, dan Jumlah Alat</div>', unsafe_allow_html=True)
    j1, j2 = st.columns(2)
    w_start = j1.time_input("Jam Buka Bengkel", cfg["work_start"])
    w_end = j2.time_input("Jam Tutup Bengkel", cfg["work_end"])

    a1, a2 = st.columns(2)
    pekerja = a1.number_input("Jumlah Pekerja Hadir", 1, 50, int(cfg["pekerja"]))
    kompor = a2.number_input("Jumlah Kompor Malam", 0, 10, int(cfg["kompor"]))

    a3, a4 = st.columns(2)
    pompa = a3.number_input("Jumlah Pompa Air", 0, 10, int(cfg["pompa"]))
    oven = a4.number_input("Jumlah Oven Pengering", 0, 10, int(cfg["oven"]))
    st.markdown("</div>", unsafe_allow_html=True)

    # Pengaturan Biaya Operasional Harian
    st.markdown('<div class="clean-card"><div class="card-title">Parameter Biaya Operasional Harian</div>', unsafe_allow_html=True)
    b1, b2, b3 = st.columns(3)
    tariff = b1.number_input("Tarif Listrik per kWh (Rp)", 0, 10000, int(cfg["tariff"]), 50)
    upah = b2.number_input("Upah Harian per Pekerja (Rp)", 0, 2000000, int(cfg["upah"]), 5000)
    bahan = b3.number_input("Biaya Bahan per Potong (Rp)", 0, 1000000, int(cfg["bahan"]), 2500)

    if st.button("Simpan Pengaturan Bengkel", type="primary", use_container_width=True):
        cfg.update({
            "work_start": w_start,
            "work_end": w_end,
            "pekerja": int(pekerja),
            "kompor": int(kompor),
            "pompa": int(pompa),
            "oven": int(oven),
            "tariff": int(tariff),
            "upah": int(upah),
            "bahan": int(bahan)
        })
        st.session_state.bengkel = cfg
        save_bengkel_config(current_user["id"], cfg)
        hitung_ulang()
        st.success("Pengaturan bengkel berhasil disimpan ke database dan jadwal telah diperbarui.")
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)
