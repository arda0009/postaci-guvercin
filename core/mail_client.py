"""Gmail IMAP client with UID incremental fetching and Turkish-safe MIME decoding."""

from __future__ import annotations

import email
import imaplib
import re
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any


def decode_mime_str(raw: str | None) -> str:
    """Decode RFC 2047 MIME-encoded headers cleanly."""
    if not raw:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(raw):
        if isinstance(chunk, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(chunk.decode(enc, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def extract_snippet(msg: email.message.Message, max_len: int = 240) -> str:
    """Extract a clean short plain-text preview from an email message."""
    text = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            if ctype == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        text = payload.decode(charset, errors="replace")
                    except LookupError:
                        text = payload.decode("utf-8", errors="replace")
                    break
            elif ctype == "text/html" and not text:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    try:
                        html = payload.decode(charset, errors="replace")
                    except LookupError:
                        html = payload.decode("utf-8", errors="replace")
                    text = re.sub(r"<[^>]+>", " ", html)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            try:
                text = payload.decode(charset, errors="replace")
            except LookupError:
                text = payload.decode("utf-8", errors="replace")
            if msg.get_content_type() == "text/html":
                text = re.sub(r"<[^>]+>", " ", text)

    cleaned = re.sub(r"\s+", " ", text).strip()
    return (cleaned[:max_len] + "…") if len(cleaned) > max_len else cleaned


def parse_raw_email(uid: int, raw_bytes: bytes) -> dict[str, Any]:
    """Parse raw RFC 822 email bytes into a normalized dictionary."""
    msg = email.message_from_bytes(raw_bytes)
    raw_from = decode_mime_str(msg.get("From"))
    sender_name, sender_email = parseaddr(raw_from)
    subject = decode_mime_str(msg.get("Subject")) or "(Konusuz)"
    msg_id = (msg.get("Message-ID") or f"uid-{uid}").strip()

    received_ts = 0.0
    raw_date = msg.get("Date")
    if raw_date:
        try:
            received_ts = parsedate_to_datetime(raw_date).timestamp()
        except Exception:
            received_ts = 0.0

    return {
        "uid": uid,
        "message_id": msg_id,
        "sender_name": sender_name or sender_email or "Bilinmeyen",
        "sender_email": sender_email or raw_from,
        "subject": subject,
        "snippet": extract_snippet(msg),
        "received_at": received_ts,
    }


def test_imap_connection(email_addr: str, app_password: str, host: str = "imap.gmail.com", port: int = 993) -> tuple[bool, str, int]:
    """Verify IMAP credentials and return (ok, message, inbox_count)."""
    if not email_addr or not app_password:
        return False, "E-posta ve Google Uygulama Şifresi gerekli.", 0
    try:
        with imaplib.IMAP4_SSL(host, port, timeout=12) as imap:
            imap.login(email_addr, app_password)
            status, data = imap.select("INBOX", readonly=True)
            if status != "OK":
                return False, "Gelen kutusu (INBOX) açılamadı.", 0
            count = int(data[0]) if data and data[0] else 0
            return True, f"Bağlantı başarılı! Gelen kutusunda {count} ileti görünüyor.", count
    except imaplib.IMAP4.error as exc:
        return False, f"Giriş reddedildi — Uygulama Şifresini kontrol edin ({exc}).", 0
    except Exception as exc:
        return False, f"Bağlantı hatası: {exc}", 0


def fetch_new_messages(
    email_addr: str,
    app_password: str,
    last_uid: int = 0,
    host: str = "imap.gmail.com",
    port: int = 993,
) -> tuple[list[dict[str, Any]], int]:
    """
    Fetch messages with UID > last_uid from INBOX.
    On first run (last_uid == 0), inspects only the newest 15 unseen/recent messages to avoid flooding.
    Returns (messages, new_highest_uid).
    """
    with imaplib.IMAP4_SSL(host, port, timeout=15) as imap:
        imap.login(email_addr, app_password)
        status, _ = imap.select("INBOX", readonly=True)
        if status != "OK":
            return [], last_uid

        if last_uid > 0:
            st, data = imap.uid("search", None, f"UID {last_uid + 1}:*")
            uids = [int(u) for u in (data[0].split() if st == "OK" and data and data[0] else []) if int(u) > last_uid]
        else:
            st, data = imap.uid("search", None, "ALL")
            all_uids = [int(u) for u in (data[0].split() if st == "OK" and data and data[0] else [])]
            if not all_uids:
                return [], 0
            # İlk kurulumda geçmişi boğmamak için yalnızca son 12 maili kontrol et
            uids = all_uids[-12:]

        if not uids:
            return [], last_uid

        highest_uid = max(last_uid, max(uids))
        messages: list[dict[str, Any]] = []
        # En yeni mailleri hızlıca al (tek seferde en fazla 25)
        for uid in uids[-25:]:
            st_f, msg_data = imap.uid("fetch", str(uid), "(BODY.PEEK[])")
            if st_f != "OK" or not msg_data:
                continue
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                    messages.append(parse_raw_email(uid, bytes(part[1])))
                    break

        return messages, highest_uid
