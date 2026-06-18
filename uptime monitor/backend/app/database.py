

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get("DB_PATH", "/app/data/monitor.db")


def _ensure_data_dir() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)


@contextmanager
def get_conn():
    _ensure_data_dir()
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS urls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                name TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url_id INTEGER NOT NULL,
                status_code INTEGER,
                response_time_ms INTEGER,
                is_up INTEGER NOT NULL,
                error_message TEXT,
                checked_at TEXT NOT NULL,
                FOREIGN KEY (url_id) REFERENCES urls (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_checks_url_id ON checks (url_id, checked_at DESC)"
        )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_url(url: str, name: str | None) -> sqlite3.Row:
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO urls (url, name, created_at) VALUES (?, ?, ?)",
            (url, name, now_iso()),
        )
        row = conn.execute(
            "SELECT * FROM urls WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return row


def delete_url(url_id: int) -> bool:
    with get_conn() as conn:
        conn.execute("DELETE FROM checks WHERE url_id = ?", (url_id,))
        cur = conn.execute("DELETE FROM urls WHERE id = ?", (url_id,))
        return cur.rowcount > 0


def list_urls() -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM urls ORDER BY created_at ASC").fetchall()


def get_url(url_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM urls WHERE id = ?", (url_id,)).fetchone()


def record_check(
    url_id: int,
    status_code: int | None,
    response_time_ms: int | None,
    is_up: bool,
    error_message: str | None,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO checks (url_id, status_code, response_time_ms, is_up, error_message, checked_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (url_id, status_code, response_time_ms, int(is_up), error_message, now_iso()),
        )


def latest_check(url_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM checks WHERE url_id = ? ORDER BY checked_at DESC LIMIT 1",
            (url_id,),
        ).fetchone()


def list_checks(url_id: int, limit: int = 50) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM checks WHERE url_id = ? ORDER BY checked_at DESC LIMIT ?",
            (url_id, limit),
        ).fetchall()
