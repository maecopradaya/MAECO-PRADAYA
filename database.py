import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).with_name("maeco.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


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
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored_hash)


def _seed_user_workspace(conn: sqlite3.Connection, user_id: int, seed_demo: bool = False):
    """
    Isi data awal untuk sebuah akun.
    - Semua akun: pengaturan bengkel dan daftar alat bawaan.
    - Hanya akun demo (seed_demo=True): pesanan dan riwayat tagihan contoh.
    Akun baru dimulai dengan pesanan dan riwayat kosong.
    """
    conn.execute(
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
    conn.executemany(
        """
        INSERT INTO daftar_alat (user_id, nama, daya, tahap, sumber)
        VALUES (?, ?, ?, ?, ?)
        """,
        [(user_id, *t) for t in default_tools],
    )

    if seed_demo:
        default_orders = [
            ("ORD-001", "Batik Cap", 80, "potong", (date.today() + timedelta(days=2)).isoformat(), 75000),
            ("ORD-002", "Batik Tulis", 25, "potong", (date.today() + timedelta(days=3)).isoformat(), 185000),
        ]
        conn.executemany(
            """
            INSERT INTO pesanan (user_id, kode, jenis, kuantitas, satuan, batas_waktu, harga_jual)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [(user_id, *o) for o in default_orders],
        )

        default_bills = [
            ("Agustus 2026", 420, 685000, 510000, 0),
            ("September 2026", 465, 740000, 535000, 0),
            ("Oktober 2026", 510, 810000, 575000, 0),
            ("November 2026", 540, 855000, 590000, 0),
        ]
        conn.executemany(
            """
            INSERT INTO riwayat_tagihan (
                user_id, bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(user_id, *b) for b in default_bills],
        )


def init_db():
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                nama_bengkel TEXT NOT NULL,
                nama_pemilik TEXT NOT NULL,
                no_wa TEXT DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bengkel_config (
                user_id INTEGER PRIMARY KEY,
                va INTEGER NOT NULL DEFAULT 2200,
                work_start TEXT NOT NULL DEFAULT '08:00',
                work_end TEXT NOT NULL DEFAULT '16:00',
                tariff INTEGER NOT NULL DEFAULT 1445,
                pekerja INTEGER NOT NULL DEFAULT 5,
                kompor INTEGER NOT NULL DEFAULT 1,
                pompa INTEGER NOT NULL DEFAULT 1,
                oven INTEGER NOT NULL DEFAULT 1,
                upah INTEGER NOT NULL DEFAULT 100000,
                bahan INTEGER NOT NULL DEFAULT 25000,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pesanan (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                kode TEXT NOT NULL,
                jenis TEXT NOT NULL,
                kuantitas INTEGER NOT NULL,
                satuan TEXT NOT NULL DEFAULT 'potong',
                batas_waktu TEXT NOT NULL,
                harga_jual INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS daftar_alat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                nama TEXT NOT NULL,
                daya INTEGER NOT NULL,
                tahap TEXT NOT NULL,
                sumber TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS riwayat_tagihan (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                bulan TEXT NOT NULL,
                produksi_potong INTEGER NOT NULL,
                tagihan_sebelum INTEGER NOT NULL,
                tagihan_sesudah INTEGER NOT NULL,
                listrik_padam INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )

        # Buat akun demo bawaan jika belum ada (hanya akun ini yang diisi data contoh)
        existing_demo = conn.execute(
            "SELECT id FROM users WHERE username = ?", ("demo",)
        ).fetchone()
        if existing_demo is None:
            cur = conn.execute(
                """
                INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    "demo",
                    "Bengkel Batik Kauman",
                    "Pengelola Bengkel",
                    "081234567890",
                    hash_password("maeco123"),
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            _seed_user_workspace(conn, cur.lastrowid, seed_demo=True)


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

    with get_connection() as conn:
        exists = conn.execute(
            "SELECT id FROM users WHERE username = ?", (clean_user,)
        ).fetchone()
        if exists is not None:
            return False, None, f"Username '{clean_user}' sudah terdaftar. Gunakan username lain."

        cur = conn.execute(
            """
            INSERT INTO users (username, nama_bengkel, nama_pemilik, no_wa, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                clean_user,
                clean_bengkel,
                clean_pemilik,
                clean_wa,
                hash_password(password),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        new_id = cur.lastrowid
        _seed_user_workspace(conn, new_id)

        row = conn.execute(
            "SELECT id, username, nama_bengkel, nama_pemilik, no_wa, created_at FROM users WHERE id = ?",
            (new_id,),
        ).fetchone()

    return True, dict(row), "Pendaftaran akun bengkel berhasil!"


def authenticate_user(username: str, password: str):
    clean_user = username.strip().lower()
    if not clean_user or not password:
        return False, None, "Masukkan username dan kata sandi Anda."

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (clean_user,)
        ).fetchone()

    if row is None or not verify_password(password, row["password_hash"]):
        return False, None, "Username atau kata sandi tidak sesuai."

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
    with get_connection() as conn:
        cfg_row = conn.execute(
            "SELECT * FROM bengkel_config WHERE user_id = ?", (user_id,)
        ).fetchone()

        if cfg_row is None:
            _seed_user_workspace(conn, user_id)
            cfg_row = conn.execute(
                "SELECT * FROM bengkel_config WHERE user_id = ?", (user_id,)
            ).fetchone()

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

        order_rows = conn.execute(
            "SELECT kode, jenis, kuantitas, satuan, batas_waktu, harga_jual FROM pesanan WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ).fetchall()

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

        tool_rows = conn.execute(
            "SELECT nama, daya, tahap, sumber FROM daftar_alat WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ).fetchall()
        daftar_alat = [
            {
                "nama": r["nama"],
                "daya": int(r["daya"]),
                "tahap": r["tahap"],
                "sumber": r["sumber"],
            }
            for r in tool_rows
        ]

        bill_rows = conn.execute(
            """
            SELECT bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
            FROM riwayat_tagihan WHERE user_id = ? ORDER BY id ASC
            """,
            (user_id,),
        ).fetchall()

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
    with get_connection() as conn:
        conn.execute("DELETE FROM pesanan WHERE user_id = ?", (user_id,))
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
            conn.executemany(
                """
                INSERT INTO pesanan (user_id, kode, jenis, kuantitas, satuan, batas_waktu, harga_jual)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )


def save_daftar_alat(user_id: int, daftar_alat: list[dict]):
    with get_connection() as conn:
        conn.execute("DELETE FROM daftar_alat WHERE user_id = ?", (user_id,))
        if daftar_alat:
            conn.executemany(
                """
                INSERT INTO daftar_alat (user_id, nama, daya, tahap, sumber)
                VALUES (?, ?, ?, ?, ?)
                """,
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
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO bengkel_config (
                user_id, va, work_start, work_end, tariff,
                pekerja, kompor, pompa, oven, upah, bahan
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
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
            ),
        )


def save_riwayat_tagihan(user_id: int, df_riwayat: pd.DataFrame):
    with get_connection() as conn:
        conn.execute("DELETE FROM riwayat_tagihan WHERE user_id = ?", (user_id,))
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
            conn.executemany(
                """
                INSERT INTO riwayat_tagihan (
                    user_id, bulan, produksi_potong, tagihan_sebelum, tagihan_sesudah, listrik_padam
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                rows,
            )


def update_user_profile(user_id: int, nama_bengkel: str, nama_pemilik: str, no_wa: str):
    clean_bengkel = nama_bengkel.strip()
    clean_pemilik = nama_pemilik.strip()
    clean_wa = no_wa.strip()
    if not clean_bengkel or not clean_pemilik:
        return False, "Nama bengkel dan nama pemilik tidak boleh kosong."

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE users SET nama_bengkel = ?, nama_pemilik = ?, no_wa = ?
            WHERE id = ?
            """,
            (clean_bengkel, clean_pemilik, clean_wa, user_id),
        )
    return True, "Profil akun bengkel berhasil diperbarui."


def update_user_password(user_id: int, old_password: str, new_password: str):
    if len(new_password) < 6:
        return False, "Kata sandi baru minimal terdiri dari 6 karakter."

    with get_connection() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None or not verify_password(old_password, row["password_hash"]):
            return False, "Kata sandi lama tidak sesuai."

        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
    return True, "Kata sandi berhasil diperbarui."
