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
        "ringkasan": "Langkah pertama sebelum membuat jadwal adalah memastikan kapasitas listrik dan daftar alat bengkel sudah sesuai.",
        "poin": [
            "Pilih kapasitas daya meteran listrik bengkel (misalnya 900 VA, 1.300 VA, atau 2.200 VA).",
            "Atur jam mulai dan jam selesai kerja harian bengkel.",
            "Periksa daftar alat produksi (seperti Kompor Malam, Oven Pengering, atau Pompa Air) beserta daya Watt masing-masing."
        ]
    },
    {
        "judul": "2. Masukkan Daftar Pesanan Kain (Menu Pesanan)",
        "menu": "Pesanan",
        "ringkasan": "Catat seluruh pesanan batik yang harus dikerjakan agar
