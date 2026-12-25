"""SQLite storage and Windows DPAPI secret protection for Postacı Güvercin."""

from __future__ import annotations

import base64
import ctypes
import os
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import Any, Iterator


class DATA_BLOB(ctypes.Structure):
    """Win32 DATA_BLOB for DPAPI CryptProtectData / CryptUnprotectData."""

    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def protect_secret(plaintext: str) -> str:
    """Encrypt secret string with Windows DPAPI (per-user); returns base64 token."""
    if not plaintext:
        return ""
    if os.name != "nt":
        return "raw:" + base64.b64encode(plaintext.encode("utf-8")).decode("ascii")

    raw = plaintext.encode("utf-8")
    blob_in = DATA_BLOB(len(raw), (ctypes.c_byte * len(raw)).from_buffer_copy(raw))
    blob_out = DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "PostaciGuvercin",
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise RuntimeError("DPAPI encryption failed")
    try:
        out_bytes = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return "dpapi:" + base64.b64encode(out_bytes).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def unprotect_secret(token: str) -> str:
    """Decrypt DPAPI-protected token back into plaintext."""
    if not token:
        return ""
    if token.startswith("raw:"):
        return base64.b64decode(token[4:]).decode("utf-8")
    if not token.startswith("dpapi:") or os.name != "nt":
        return ""

    raw = base64.b64decode(token[6:])
    blob_in = DATA_BLOB(len(raw), (ctypes.c_byte * len(raw)).from_buffer_copy(raw))
    blob_out = DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    )
    if not ok:
        return ""
    try:
        out_bytes = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return out_bytes.decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def default_db_path() -> Path:
    """Resolve a writable SQLite path."""
    candidates = [
        Path(os.environ["LOCALAPPDATA"]) / "PostaciGuvercin" if os.environ.get("LOCALAPPDATA") else None,
        Path(__file__).resolve().parent.parent / "data",
        Path(tempfile.gettempdir()) / "PostaciGuvercin",
    ]
    for folder in candidates:
        if folder is None:
            continue
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".probe"
            probe.touch()
            probe.unlink()
            return folder / "postaci.db"
        except OSError:
            continue
    return Path(tempfile.gettempdir()) / "postaci_guvercin.db"


class Storage:
    """Manages rules, captured VIP dispatches, flight logs, and encrypted settings."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or default_db_path()
        self._init_schema()

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    sender_pattern TEXT NOT NULL DEFAULT '',
                    subject_keywords TEXT NOT NULL DEFAULT '',
                    exclude_keywords TEXT NOT NULL DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'normal',
                    one_shot INTEGER NOT NULL DEFAULT 0,
                    expires_at REAL DEFAULT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vip_mails (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uid INTEGER NOT NULL,
                    message_id TEXT NOT NULL UNIQUE,
                    rule_id INTEGER,
                    rule_name TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'normal',
                    sender_name TEXT NOT NULL,
                    sender_email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    snippet TEXT NOT NULL,
                    received_at REAL NOT NULL,
                    is_read INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at REAL NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                """
            )
            # Seed starter example rules only on completely fresh DB
            cnt = conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0]
            if cnt == 0:
                now = time.time()
                conn.execute(
                    """
                    INSERT INTO rules (name, sender_pattern, subject_keywords, exclude_keywords, priority, one_shot, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("Mülakat & Staj Nöbeti", "", "mülakat, staj, teklif, İME", "bülten, reklam", "critical", 0, 1, now),
                )

    def get_settings(self) -> dict[str, Any]:
        """Return settings dict (never exposes raw secret unless decrypted internally)."""
        with self._session() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {r["key"]: r["value"] for r in rows}
        return {
            "email": raw.get("email", ""),
            "has_password": bool(raw.get("app_password_enc")),
            "imap_host": raw.get("imap_host", "imap.gmail.com"),
            "imap_port": int(raw.get("imap_port", "993")),
            "poll_seconds": int(raw.get("poll_seconds", "30")),
            "ntfy_topic": raw.get("ntfy_topic", ""),
            "ntfy_server": raw.get("ntfy_server", "https://ntfy.sh"),
            "sound_enabled": raw.get("sound_enabled", "1") == "1",
            "toast_enabled": raw.get("toast_enabled", "1") == "1",
            "quiet_enabled": raw.get("quiet_enabled", "0") == "1",
            "quiet_start": raw.get("quiet_start", "23:00"),
            "quiet_end": raw.get("quiet_end", "08:00"),
            "last_uid": int(raw.get("last_uid", "0")),
        }

    def get_credentials(self) -> tuple[str, str, str, int]:
        """Return (email, decrypted_app_password, imap_host, imap_port)."""
        with self._session() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {r["key"]: r["value"] for r in rows}
        email = raw.get("email", "")
        pw = unprotect_secret(raw.get("app_password_enc", ""))
        host = raw.get("imap_host", "imap.gmail.com")
        port = int(raw.get("imap_port", "993"))
        return email, pw, host, port

    def save_settings(self, data: dict[str, Any]) -> None:
        """Persist settings; encrypt app_password if provided."""
        allowed = {
            "email", "imap_host", "imap_port", "poll_seconds",
            "ntfy_topic", "ntfy_server", "sound_enabled", "toast_enabled",
            "quiet_enabled", "quiet_start", "quiet_end", "last_uid",
        }
        with self._session() as conn:
            for k in allowed:
                if k in data:
                    v = data[k]
                    if isinstance(v, bool):
                        v = "1" if v else "0"
                    conn.execute(
                        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (k, str(v).strip()),
                    )
            if data.get("app_password"):
                enc = protect_secret(str(data["app_password"]).replace(" ", "").strip())
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('app_password_enc', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (enc,),
                )

    def list_rules(self) -> list[dict[str, Any]]:
        with self._session() as conn:
            rows = conn.execute("SELECT * FROM rules ORDER BY enabled DESC, id DESC").fetchall()
        return [dict(r) for r in rows]

    def add_rule(self, rule: dict[str, Any]) -> int:
        days = int(rule.get("watch_days") or 0)
        expires_at = (time.time() + days * 86400) if days > 0 else None
        with self._session() as conn:
            cur = conn.execute(
                """
                INSERT INTO rules (name, sender_pattern, subject_keywords, exclude_keywords, priority, one_shot, expires_at, enabled, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    str(rule.get("name") or "İsimsiz Nöbet").strip(),
                    str(rule.get("sender_pattern") or "").strip(),
                    str(rule.get("subject_keywords") or "").strip(),
                    str(rule.get("exclude_keywords") or "").strip(),
                    "critical" if rule.get("priority") == "critical" else "normal",
                    1 if rule.get("one_shot") else 0,
                    expires_at,
                    time.time(),
                ),
            )
            return int(cur.lastrowid)

    def toggle_rule(self, rule_id: int, enabled: bool) -> None:
        with self._session() as conn:
            conn.execute("UPDATE rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id))

    def delete_rule(self, rule_id: int) -> None:
        with self._session() as conn:
            conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))

    def record_rule_hit(self, rule_id: int, disable_if_oneshot: bool = True) -> None:
        with self._session() as conn:
            conn.execute("UPDATE rules SET hit_count = hit_count + 1 WHERE id = ?", (rule_id,))
            if disable_if_oneshot:
                conn.execute("UPDATE rules SET enabled = 0 WHERE id = ? AND one_shot = 1", (rule_id,))

    def save_vip_mail(self, mail: dict[str, Any]) -> bool:
        """Store matched mail; returns True if newly inserted, False if duplicate."""
        with self._session() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO vip_mails (uid, message_id, rule_id, rule_name, priority, sender_name, sender_email, subject, snippet, received_at, is_read)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        int(mail["uid"]),
                        mail["message_id"],
                        mail.get("rule_id"),
                        mail["rule_name"],
                        mail["priority"],
                        mail["sender_name"],
                        mail["sender_email"],
                        mail["subject"],
                        mail["snippet"],
                        float(mail.get("received_at") or time.time()),
                    ),
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def list_vip_mails(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._session() as conn:
            rows = conn.execute("SELECT * FROM vip_mails ORDER BY received_at DESC, id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def unread_count(self) -> int:
        with self._session() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM vip_mails WHERE is_read = 0").fetchone()[0])

    def mark_mail_read(self, mail_id: int | None = None) -> None:
        with self._session() as conn:
            if mail_id is None:
                conn.execute("UPDATE vip_mails SET is_read = 1")
            else:
                conn.execute("UPDATE vip_mails SET is_read = 1 WHERE id = ?", (mail_id,))

    def delete_vip_mail(self, mail_id: int) -> None:
        with self._session() as conn:
            conn.execute("DELETE FROM vip_mails WHERE id = ?", (mail_id,))

    def add_log(self, level: str, message: str) -> None:
        with self._session() as conn:
            conn.execute(
                "INSERT INTO logs (created_at, level, message) VALUES (?, ?, ?)",
                (time.time(), level, message),
            )
            conn.execute("DELETE FROM logs WHERE id NOT IN (SELECT id FROM logs ORDER BY id DESC LIMIT 120)")

    def list_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._session() as conn:
            rows = conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
