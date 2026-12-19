"""Storage for the registry service: one small SQLite file, separate from MedLucid's own database."""
import re
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "registry.db"


def normalize(number: str) -> str:
    return re.sub(r"\s+", "", number or "").upper()


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS doctors (
        nmc_number TEXT PRIMARY KEY,
        full_name  TEXT NOT NULL,
        council    TEXT,
        specialty  TEXT,
        status     TEXT NOT NULL DEFAULT 'active',   -- active | inactive
        note       TEXT,                              -- e.g. 'checked on nmc.org.in by <admin> on <date>'
        updated_at TEXT NOT NULL)""")
    return conn


def upsert(number, full_name, council=None, specialty=None, status="active", note=None):
    with connect() as c:
        c.execute("""INSERT INTO doctors(nmc_number, full_name, council, specialty, status, note, updated_at)
                     VALUES(?,?,?,?,?,?,?)
                     ON CONFLICT(nmc_number) DO UPDATE SET full_name=excluded.full_name, council=excluded.council,
                       specialty=excluded.specialty, status=excluded.status, note=excluded.note, updated_at=excluded.updated_at""",
                  (normalize(number), full_name, council, specialty, status, note, datetime.utcnow().isoformat(timespec="seconds")))


def get(number):
    with connect() as c:
        return c.execute("SELECT * FROM doctors WHERE nmc_number=?", (normalize(number),)).fetchone()


def all_doctors():
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM doctors ORDER BY full_name")]


def delete(number):
    with connect() as c:
        return c.execute("DELETE FROM doctors WHERE nmc_number=?", (normalize(number),)).rowcount
