"""Background Gmail IMAP watcher loop with live countdown telemetry."""

from __future__ import annotations

import threading
import time
from typing import Any

from core.mail_client import fetch_new_messages
from core.notifier import play_chime, send_ntfy_push, send_windows_toast
from core.rules import is_quiet_hours, match_rules
from core.storage import Storage


class MailWatcher:
    """Periodically checks Gmail for new VIP matches and dispatches alerts."""

    def __init__(self, storage: Storage, tray: Any = None) -> None:
        self.storage = storage
        self.tray = tray
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.check_lock = threading.Lock()

        self.state = "idle"  # idle | checking | connected | unconfigured | error
        self.last_error = ""
        self.last_checked_at: float | None = None
        self.next_check_at: float = 0.0
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.wake_event.set()

    def trigger_now(self) -> None:
        """Wake watcher immediately for manual check."""
        self.wake_event.set()

    def status_dict(self) -> dict[str, Any]:
        settings = self.storage.get_settings()
        unread = self.storage.unread_count()
        now = time.time()
        secs_left = max(0, int(round(self.next_check_at - now))) if self.next_check_at > now else 0
        return {
            "state": self.state,
            "last_error": self.last_error,
            "last_checked_at": self.last_checked_at,
            "seconds_to_next": secs_left,
            "poll_seconds": settings["poll_seconds"],
            "unread_count": unread,
            "quiet_active": is_quiet_hours(settings),
            "configured": bool(settings["email"] and settings["has_password"]),
        }

    def check_once(self) -> dict[str, Any]:
        """Run one IMAP check cycle safely."""
        with self.check_lock:
            email_addr, app_pw, host, port = self.storage.get_credentials()
            settings = self.storage.get_settings()
            if not email_addr or not app_pw:
                self.state = "unconfigured"
                self.last_error = ""
                self.last_checked_at = time.time()
                return {"ok": False, "reason": "unconfigured", "matched": 0}

            self.state = "checking"
            try:
                messages, new_uid = fetch_new_messages(
                    email_addr,
                    app_pw,
                    last_uid=settings["last_uid"],
                    host=host,
                    port=port,
                )
                if new_uid > settings["last_uid"]:
                    self.storage.save_settings({"last_uid": new_uid})

                rules = self.storage.list_rules()
                quiet = is_quiet_hours(settings)
                matched_count = 0

                for msg in messages:
                    rule = match_rules(
                        rules,
                        msg["sender_name"],
                        msg["sender_email"],
                        msg["subject"],
                        msg["snippet"],
                    )
                    if not rule:
                        continue

                    record = {
                        **msg,
                        "rule_id": rule["id"],
                        "rule_name": rule["name"],
                        "priority": rule["priority"],
                    }
                    inserted = self.storage.save_vip_mail(record)
                    if not inserted:
                        continue

                    matched_count += 1
                    self.storage.record_rule_hit(rule["id"], disable_if_oneshot=True)
                    if rule.get("one_shot"):
                        self.storage.add_log("info", f"Tek seferlik nöbet tamamlandı: {rule['name']}")

                    is_crit = rule["priority"] == "critical"
                    alert_title = f"[{rule['name']}] {msg['sender_name']}"
                    alert_body = msg["subject"]

                    if not quiet or is_crit:
                        if settings["toast_enabled"]:
                            send_windows_toast(alert_title, alert_body, tray=self.tray)
                        if settings["sound_enabled"]:
                            play_chime(rule["priority"])
                        if settings["ntfy_topic"]:
                            ok_n, n_msg = send_ntfy_push(
                                settings["ntfy_topic"],
                                alert_title,
                                f"{alert_body}\n{msg['snippet'][:140]}",
                                priority=rule["priority"],
                                server=settings["ntfy_server"],
                            )
                            self.storage.add_log("info" if ok_n else "warn", n_msg)

                self.state = "connected"
                self.last_error = ""
                self.last_checked_at = time.time()

                if matched_count > 0:
                    self.storage.add_log("match", f"{matched_count} yeni VIP ileti yakalandı.")
                else:
                    self.storage.add_log("check", f"Kontrol tamamlandı ({len(messages)} yeni ileti tarandı).")

                if self.tray:
                    unread = self.storage.unread_count()
                    self.tray.update_tooltip(
                        f"Postacı Güvercin — {unread} okunmamış VIP" if unread else "Postacı Güvercin — Nöbette"
                    )

                return {"ok": True, "checked": len(messages), "matched": matched_count}
            except Exception as exc:
                self.state = "error"
                self.last_error = str(exc)
                self.last_checked_at = time.time()
                self.storage.add_log("error", f"IMAP kontrol hatası: {exc}")
                return {"ok": False, "reason": str(exc), "matched": 0}

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            self.check_once()
            poll_sec = max(10, self.storage.get_settings()["poll_seconds"])
            self.next_check_at = time.time() + poll_sec
            self.wake_event.wait(timeout=poll_sec)
            self.wake_event.clear()
