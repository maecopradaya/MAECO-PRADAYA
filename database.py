import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time as time_mod
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

try:
    import streamlit as st
except ImportError:
    st = None

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:
    psycopg2 = None
    RealDictCursor = None

DB_PATH = Path(__file__).with_name("maeco.db")
_INITIALIZED = False


def _get_database_url() -> str | None:
    url = os.getenv("DATABASE_URL")
    if not url and st is not None:
        try:
            url = st.secrets.get("DATABASE_URL")
        except Exception:
            url = None
    if url and str(url).strip():
        clean_url = str(url).strip()
        if clean_url.startswith("postgres://"):
            clean_url = "postgresql://" + clean_url[len("postgres://") :]
        return clean_url
    return None


@contextmanager
def get_cursor():
    db_url = _get_database_url()
    if db_url:
        if psycopg2 is None:
            raise RuntimeError(
                "Library psycopg2-binary belum terpasang. Tambahkan psycopg2-binary ke requirements.txt."
            )
        conn = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
        try:
            with conn.cursor() as cur:
                yield cur, True
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            cur = conn.cursor()
            yield cur, False
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _sql(query: str, is_pg: bool) -> str:
    return query.replace("?", "%s") if is_pg else query


def hash_password(password: str, salt: str | None = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    )
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, _ = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


def _seed_user_workspace(cur, is_pg: bool, user_id: int, seed_demo: bool = False):
    """
    Isi data awal untuk sebuah akun.
    - Semua akun: pengaturan bengkel dan daftar alat bawaan.
    - Hanya akun demo (seed_demo=True): pesanan dan riwayat tagihan contoh.
    Akun baru dimulai dengan pesanan dan riwayat kosong.
    """
    if is_pg:
        cur.execute(
            """
            INSERT INTO bengkel_config (
                user_id, va, work_start, work_end, tariff,
                pekerja, kompor, pompa, oven, upah, bahan
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                va = EXCLUDED.va,
                work_start = EXCLUDED.work_start,
                work_end = EXCLUDED.work_end,
                tariff = EXCLUDED.tariff,
                pekerja = EXCLUDED.pekerja,
                kompor = EXCLUDED.kompor,
                pompa = EXCLUDED.pompa,
                oven = EXCLUDED.oven,
                upah = EXCLUDED.upah,
                bahan = EXCLUDED.bahan
            """,
            (user_id, 2200, "08:00", "16:00", 1445, 5, 1, 1, 1, 100000, 25000),
        )
    else:
        cur.execute(
            """
            INSERT OR REPLACE INTO bengkel_config (
                user_id, va, work_start, work_end, tariff,
                pekerja, kompor, pompa, oven, upah, bahan
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, 2200, "08:00", "16:00", 1445, 5, 1, 1, 1, 100000, 25000),
        )

    default_tools = [
        ("Kompor Malam Listrik", 800, "Persiapan Malam", "Data Awal"),
        ("Oven Pengering Kain", 1500, "Pengeringan", "Data Awal"),
        ("Pompa Air Pewarnaan", 300, "Pewarnaan", "Data Awal"),
    ]
    cur.executemany(
        _sql(
            """
            INSERT INTO daftar_alat (user_id, nama, daya, tahap, sumber)
            VALUES (?, ?, ?, ?, ?)
            """,
            is_pg,
        ),
        [(user_id, *t) for t in default_tools],
    )

    if seed_demo:
        default_orders = [
            ("ORD-001", "Batik Cap", 80, "potong", (date.today() + timedelta(days=2)).isoformat(), 75000),
            ("ORD-002", "Batik Tulis", 25, "potong", (date.today() + timedelta(days=3)).isoformat(), 185000),
        ]
        cur.executemany(
            _sql(
                """
                INSERT INTO pesanan (user_id, kode, jenis, kuantitas, satuan, batas_waktu, harga_jual)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                is_pg,
            ),
            [(user_id, *o) for o in default_orders],
        )

        default_bills = [
            ("Agustus 2026", 420, 685000, 510000, 0),
            ("September 2026", 465, 740000, 535000, 0),
            ("Oktober 2026", 510, 810000, 575000, 0),
            ("November 2026", 540, 855000, 590000, 0),
        ]
        cur.executemany(
            _sql(
                """
                INSERT INTO riwayat_tagihan (
                    user_id, bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                is_pg,
            ),
            [(user_id, *b) for b in default_bills],
        )


def init_db():
    global _INITIALIZED
    if _INITIALIZED:
        return

    with get_cursor() as (cur, is_pg):
        id_col = "SERIAL PRIMARY KEY" if is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
        statements = [
            f"""
            CREATE TABLE IF NOT EXISTS users (
                id {id_col},
                username TEXT NOT NULL UNIQUE,
                nama_bengkel TEXT NOT NULL,
                nama_pemilik TEXT NOT NULL,
                no_wa TEXT DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS login_history (
                id {id_col},
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                username TEXT NOT NULL,
                login_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS bengkel_config (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                va INTEGER NOT NULL DEFAULT 2200,
                work_start TEXT NOT NULL DEFAULT '08:00',
                work_end TEXT NOT NULL DEFAULT '16:00',
                tariff INTEGER NOT NULL DEFAULT 1445,
                pekerja INTEGER NOT NULL DEFAULT 5,
                kompor INTEGER NOT NULL DEFAULT 1,
                pompa INTEGER NOT NULL DEFAULT 1,
                oven INTEGER NOT NULL DEFAULT 1,
                upah INTEGER NOT NULL DEFAULT 100000,
                bahan INTEGER NOT NULL DEFAULT 25000
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS pesanan (
                id {id_col},
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kode TEXT NOT NULL,
                jenis TEXT NOT NULL,
                kuantitas INTEGER NOT NULL,
                satuan TEXT NOT NULL DEFAULT 'potong',
                batas_waktu TEXT NOT NULL,
                harga_jual INTEGER NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS daftar_alat (
                id {id_col},
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                nama TEXT NOT NULL,
                daya INTEGER NOT NULL,
                tahap TEXT NOT NULL,
                sumber TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS riwayat_tagihan (
                id {id_col},
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                bulan TEXT NOT NULL,
                produksi_potong INTEGER NOT NULL,
                tagihan_sebelum INTEGER NOT NULL,
                tagihan_sesudah INTEGER NOT NULL,
                listrik_padam INTEGER NOT NULL DEFAULT 0
            )
            """,
        ]

        for stmt in statements:
            cur.execute(stmt)

        # Buat akun demo bawaan jika belum ada (hanya akun ini yang diisi data contoh)
        cur.execute(_sql("SELECT id FROM users WHERE username = ?", is_pg), ("demo",))
        existing_demo = cur.fetchone()
        if existing_demo is None:
            now_str = datetime.now().isoformat(timespec="seconds")
            if is_pg:
                cur.execute(
                    """
                    INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
                    """,
                    ("demo", "Bengkel Batik Kauman", "Pengelola Bengkel", "081234567890", hash_password("maeco123"), now_str),
                )
                demo_id = cur.fetchone()["id"]
            else:
                cur.execute(
                    """
                    INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    ("demo", "Bengkel Batik Kauman", "Pengelola Bengkel", "081234567890", hash_password("maeco123"), now_str),
                )
                demo_id = cur.lastrowid
            _seed_user_workspace(cur, is_pg, demo_id, seed_demo=True)

    _INITIALIZED = True


def register_user(
    username: str,
    nama_bengkel: str,
    nama_pemilik: str,
    no_wa: str,
    password: str,
):
    clean_user = username.strip().lower()
    clean_bengkel = nama_bengkel.strip()
    clean_pemilik = nama_pemilik.strip()
    clean_wa = no_wa.strip()

    if not clean_bengkel or not clean_pemilik or not clean_user or not password:
        return False, None, "Semua kolom wajib diisi (kecuali Nomor WhatsApp)."

    if not re.match(r"^[a-z0-9._]{3,30}$", clean_user):
        return (
            False,
            None,
            "Username harus 3-30 karakter dan hanya boleh huruf kecil, angka, titik, atau garis bawah tanpa spasi.",
        )

    if len(password) < 6:
        return False, None, "Kata sandi minimal terdiri dari 6 karakter."

    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("SELECT id FROM users WHERE username = ?", is_pg), (clean_user,))
        if cur.fetchone() is not None:
            return False, None, f"Username '{clean_user}' sudah terdaftar. Gunakan username lain."

        now_str = datetime.now().isoformat(timespec="seconds")
        if is_pg:
            cur.execute(
                """
                INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
                VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
                """,
                (clean_user, clean_bengkel, clean_pemilik, clean_wa, hash_password(password), now_str),
            )
            new_id = cur.fetchone()["id"]
        else:
            cur.execute(
                """
                INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_user, clean_bengkel, clean_pemilik, clean_wa, hash_password(password), now_str),
            )
            new_id = cur.lastrowid

        _seed_user_workspace(cur, is_pg, new_id, seed_demo=False)

        cur.execute(
            _sql("INSERT INTO login_history (user_id, username, login_at) VALUES (?, ?, ?)", is_pg),
            (new_id, clean_user, now_str),
        )

        cur.execute(
            _sql(
                "SELECT id, username, nama_bengkel, nama_pemilik, no_wa, created_at FROM users WHERE id = ?",
                is_pg,
            ),
            (new_id,),
        )
        row = cur.fetchone()

    return True, dict(row), "Pendaftaran akun bengkel berhasil!"


def authenticate_user(username: str, password: str):
    clean_user = username.strip().lower()
    if not clean_user or not password:
        return False, None, "Masukkan username dan kata sandi Anda."

    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("SELECT * FROM users WHERE username = ?", is_pg), (clean_user,))
        row = cur.fetchone()

        if row is None or not verify_password(password, row["password_hash"]):
            return False, None, "Username atau kata sandi tidak sesuai."

        cur.execute(
            _sql("INSERT INTO login_history (user_id, username, login_at) VALUES (?, ?, ?)", is_pg),
            (row["id"], row["username"], datetime.now().isoformat(timespec="seconds")),
        )

    user_data = {
        "id": row["id"],
        "username": row["username"],
        "nama_bengkel": row["nama_bengkel"],
        "nama_pemilik": row["nama_pemilik"],
        "no_wa": row["no_wa"] or "",
        "created_at": row["created_at"],
    }
    return True, user_data, "Berhasil masuk ke sistem MAECO."


def _parse_time_str(t_str: str, fallback: time) -> time:
    try:
        parts = [int(p) for p in str(t_str).split(":")]
        return time(parts[0], parts[1])
    except Exception:
        return fallback


def load_user_workspace(user_id: int) -> dict:
    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("SELECT * FROM bengkel_config WHERE user_id = ?", is_pg), (user_id,))
        cfg_row = cur.fetchone()

        if cfg_row is None:
            _seed_user_workspace(cur, is_pg, user_id, seed_demo=False)
            cur.execute(_sql("SELECT * FROM bengkel_config WHERE user_id = ?", is_pg), (user_id,))
            cfg_row = cur.fetchone()

        bengkel = {
            "va": int(cfg_row["va"]),
            "work_start": _parse_time_str(cfg_row["work_start"], time(8, 0)),
            "work_end": _parse_time_str(cfg_row["work_end"], time(16, 0)),
            "tariff": int(cfg_row["tariff"]),
            "pekerja": int(cfg_row["pekerja"]),
            "kompor": int(cfg_row["kompor"]),
            "pompa": int(cfg_row["pompa"]),
            "oven": int(cfg_row["oven"]),
            "upah": int(cfg_row["upah"]),
            "bahan": int(cfg_row["bahan"]),
        }

        cur.execute(
            _sql(
                "SELECT kode, jenis, kuantitas, satuan, batas_waktu, harga_jual FROM pesanan WHERE user_id = ? ORDER BY id ASC",
                is_pg,
            ),
            (user_id,),
        )
        order_rows = cur.fetchall()

        if order_rows:
            pesanan_df = pd.DataFrame(
                [
                    {
                        "Kode": r["kode"],
                        "Jenis": r["jenis"],
                        "Kuantitas": int(r["kuantitas"]),
                        "Satuan": r["satuan"],
                        "Batas Waktu": date.fromisoformat(r["batas_waktu"]),
                        "Harga Jual": int(r["harga_jual"]),
                    }
                    for r in order_rows
                ]
            )
        else:
            pesanan_df = pd.DataFrame(
                columns=["Kode", "Jenis", "Kuantitas", "Satuan", "Batas Waktu", "Harga Jual"]
            )

        cur.execute(
            _sql("SELECT nama, daya, tahap, sumber FROM daftar_alat WHERE user_id = ? ORDER BY id ASC", is_pg),
            (user_id,),
        )
        tool_rows = cur.fetchall()
        daftar_alat = [
            {
                "nama": r["nama"],
                "daya": int(r["daya"]),
                "tahap": r["tahap"],
                "sumber": r["sumber"],
            }
            for r in tool_rows
        ]

        cur.execute(
            _sql(
                """
                SELECT bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
                FROM riwayat_tagihan WHERE user_id = ? ORDER BY id ASC
                """,
                is_pg,
            ),
            (user_id,),
        )
        bill_rows = cur.fetchall()

        if bill_rows:
            riwayat_df = pd.DataFrame(
                [
                    {
                        "Bulan": r["bulan"],
                        "Produksi (Potong)": int(r["produksi_potong"]),
                        "Tagihan Sebelum (Rp)": int(r["tagihan_sebelum"]),
                        "Tagihan Sesudah (Rp)": int(r["tagihan_sesudah"]),
                        "Listrik Padam": int(r["listrik_padam"]),
                    }
                    for r in bill_rows
                ]
            )
        else:
            riwayat_df = pd.DataFrame(
                columns=[
                    "Bulan",
                    "Produksi (Potong)",
                    "Tagihan Sebelum (Rp)",
                    "Tagihan Sesudah (Rp)",
                    "Listrik Padam",
                ]
            )

    return {
        "bengkel": bengkel,
        "pesanan": pesanan_df,
        "daftar_alat": daftar_alat,
        "riwayat_tagihan": riwayat_df,
    }


def save_pesanan(user_id: int, df_pesanan: pd.DataFrame):
    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("DELETE FROM pesanan WHERE user_id = ?", is_pg), (user_id,))
        if df_pesanan is not None and not df_pesanan.empty:
            rows = []
            for _, r in df_pesanan.iterrows():
                bw = r["Batas Waktu"]
                bw_str = bw.isoformat() if hasattr(bw, "isoformat") else str(bw)
                rows.append(
                    (
                        user_id,
                        str(r["Kode"]),
                        str(r["Jenis"]),
                        int(r["Kuantitas"]),
                        str(r.get("Satuan", "potong")),
                        bw_str,
                        int(r["Harga Jual"]),
                    )
                )
            cur.executemany(
                _sql(
                    """
                    INSERT INTO pesanan (user_id, kode, jenis, kuantitas, satuan, batas_waktu, harga_jual)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    is_pg,
                ),
                rows,
            )


def save_daftar_alat(user_id: int, daftar_alat: list[dict]):
    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("DELETE FROM daftar_alat WHERE user_id = ?", is_pg), (user_id,))
        if daftar_alat:
            cur.executemany(
                _sql(
                    """
                    INSERT INTO daftar_alat (user_id, nama, daya, tahap, sumber)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    is_pg,
                ),
                [
                    (
                        user_id,
                        str(a["nama"]),
                        int(a["daya"]),
                        str(a["tahap"]),
                        str(a.get("sumber", "Manual")),
                    )
                    for a in daftar_alat
                ],
            )


def save_bengkel_config(user_id: int, cfg: dict):
    ws = cfg["work_start"].strftime("%H:%M") if hasattr(cfg["work_start"], "strftime") else str(cfg["work_start"])
    we = cfg["work_end"].strftime("%H:%M") if hasattr(cfg["work_end"], "strftime") else str(cfg["work_end"])
    params = (
        user_id,
        int(cfg["va"]),
        ws,
        we,
        int(cfg["tariff"]),
        int(cfg["pekerja"]),
        int(cfg["kompor"]),
        int(cfg["pompa"]),
        int(cfg["oven"]),
        int(cfg["upah"]),
        int(cfg["bahan"]),
    )
    with get_cursor() as (cur, is_pg):
        if is_pg:
            cur.execute(
                """
                INSERT INTO bengkel_config (
                    user_id, va, work_start, work_end, tariff,
                    pekerja, kompor, pompa, oven, upah, bahan
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    va = EXCLUDED.va,
                    work_start = EXCLUDED.work_start,
                    work_end = EXCLUDED.work_end,
                    tariff = EXCLUDED.tariff,
                    pekerja = EXCLUDED.pekerja,
                    kompor = EXCLUDED.kompor,
                    pompa = EXCLUDED.pompa,
                    oven = EXCLUDED.oven,
                    upah = EXCLUDED.upah,
                    bahan = EXCLUDED.bahan
                """,
                params,
            )
        else:
            cur.execute(
                """
                INSERT OR REPLACE INTO bengkel_config (
                    user_id, va, work_start, work_end, tariff,
                    pekerja, kompor, pompa, oven, upah, bahan
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )


def save_riwayat_tagihan(user_id: int, df_riwayat: pd.DataFrame):
    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("DELETE FROM riwayat_tagihan WHERE user_id = ?", is_pg), (user_id,))
        if df_riwayat is not None and not df_riwayat.empty:
            rows = [
                (
                    user_id,
                    str(r["Bulan"]),
                    int(r["Produksi (Potong)"]),
                    int(r["Tagihan Sebelum (Rp)"]),
                    int(r["Tagihan Sesudah (Rp)"]),
                    int(r.get("Listrik Padam", 0)),
                )
                for _, r in df_riwayat.iterrows()
            ]
            cur.executemany(
                _sql(
                    """
                    INSERT INTO riwayat_tagihan (
                        user_id, bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    is_pg,
                ),
                rows,
            )


def update_user_profile(user_id: int, nama_bengkel: str, nama_pemilik: str, no_wa: str):
    clean_bengkel = nama_bengkel.strip()
    clean_pemilik = nama_pemilik.strip()
    clean_wa = no_wa.strip()
    if not clean_bengkel or not clean_pemilik:
        return False, "Nama bengkel dan nama pemilik tidak boleh kosong."

    with get_cursor() as (cur, is_pg):
        cur.execute(
            _sql(
                """
                UPDATE users SET nama_bengkel = ?, nama_pemilik = ?, no_wa = ?
                WHERE id = ?
                """,
                is_pg,
            ),
            (clean_bengkel, clean_pemilik, clean_wa, user_id),
        )
    return True, "Profil akun bengkel berhasil diperbarui."


def update_user_password(user_id: int, old_password: str, new_password: str):
    if len(new_password) < 6:
        return False, "Kata sandi baru minimal terdiri dari 6 karakter."

    with get_cursor() as (cur, is_pg):
        cur.execute(_sql("SELECT password_hash FROM users WHERE id = ?", is_pg), (user_id,))
        row = cur.fetchone()
        if row is None or not verify_password(old_password, row["password_hash"]):
            return False, "Kata sandi lama tidak sesuai."

        cur.execute(
            _sql("UPDATE users SET password_hash = ? WHERE id = ?", is_pg),
            (hash_password(new_password), user_id),
        )
    return True, "Kata sandi berhasil diperbarui."


def _get_session_secret() -> bytes:
    base_secret = _get_database_url() or "maeco-local-session-secret-2026"
    return hashlib.sha256(f"maeco-session:{base_secret}".encode("utf-8")).digest()


def create_session_token(user_id: int, expires_days: int = 7) -> str:
    exp = int(time_mod.time()) + expires_days * 86400
    payload = f"{int(user_id)}.{exp}"
    sig = hmac.new(
        _get_session_secret(), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()[:32]
    return f"{payload}.{sig}"


def verify_session_token(token: str) -> dict | None:
    try:
        uid_str, exp_str, sig = str(token).strip().split(".", 2)
        uid = int(uid_str)
        exp = int(exp_str)
        if exp < int(time_mod.time()):
            return None
        payload = f"{uid}.{exp}"
        expected = hmac.new(
            _get_session_secret(), payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()[:32]
        if not hmac.compare_digest(sig, expected):
            return None
    except Exception:
        return None

    with get_cursor() as (cur, is_pg):
        cur.execute(
            _sql(
                "SELECT id, username, nama_bengkel, nama_pemilik, no_wa, created_at FROM users WHERE id = ?",
                is_pg,
            ),
            (uid,),
        )
        row = cur.fetchone()

    if row is None:
        return None

    return {
        "id": row["id"],
        "username": row["username"],
        "nama_bengkel": row["nama_bengkel"],
        "nama_pemilik": row["nama_pemilik"],
        "no_wa": row["no_wa"] or "",
        "created_at": row["created_at"],
    }
