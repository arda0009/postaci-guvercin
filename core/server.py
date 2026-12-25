"""Local HTTP API and UI static server for Postacı Güvercin."""

from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from core.mail_client import test_imap_connection
from core.notifier import play_chime, send_ntfy_push, send_windows_toast
from core.rules import match_rules
from core.storage import Storage
from core.watcher import MailWatcher


def get_autostart_enabled() -> bool:
    """Check whether PostaciGuvercin exists in HKCU Run registry key."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, "PostaciGuvercin")
            return True
    except OSError:
        return False


def set_autostart_enabled(enable: bool, launch_cmd: str) -> tuple[bool, str]:
    """Enable or disable Windows startup entry in HKCU Run."""
    if os.name != "nt":
        return False, "Yalnızca Windows'ta desteklenir."
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, "PostaciGuvercin", 0, winreg.REG_SZ, launch_cmd)
                return True, "Windows açılışına eklendi."
            try:
                winreg.DeleteValue(key, "PostaciGuvercin")
            except FileNotFoundError:
                pass
            return True, "Windows açılışından kaldırıldı."
    except Exception as exc:
        return False, f"Kayıt defteri hatası: {exc}"


class PigeonRequestHandler(http.server.SimpleHTTPRequestHandler):
    """HTTP handler serving editorial UI and JSON endpoints."""

    storage: Storage
    watcher: MailWatcher
    tray: Any
    launch_cmd: str

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0 or length > 500_000:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:
        route = urllib.parse.urlparse(self.path).path

        if route == "/api/status":
            self._send_json(200, {"ok": True, "status": self.watcher.status_dict()})
            return
        if route == "/api/mails":
            self._send_json(
                200,
                {
                    "ok": True,
                    "mails": self.storage.list_vip_mails(),
                    "unread": self.storage.unread_count(),
                },
            )
            return
        if route == "/api/rules":
            self._send_json(200, {"ok": True, "rules": self.storage.list_rules()})
            return
        if route == "/api/settings":
            settings = self.storage.get_settings()
            settings["autostart"] = get_autostart_enabled()
            self._send_json(200, {"ok": True, "settings": settings})
            return
        if route == "/api/logs":
            self._send_json(200, {"ok": True, "logs": self.storage.list_logs()})
            return

        super().do_GET()

    def do_POST(self) -> None:
        route = urllib.parse.urlparse(self.path).path
        body = self._read_json()

        if route == "/api/poll-now":
            res = self.watcher.check_once()
            self.watcher.trigger_now()
            self._send_json(200, {"ok": True, "result": res, "status": self.watcher.status_dict()})
            return

        if route == "/api/mails/read":
            mail_id = body.get("id")
            self.storage.mark_mail_read(int(mail_id) if mail_id is not None else None)
            self._send_json(200, {"ok": True, "unread": self.storage.unread_count()})
            return

        if route == "/api/mails/delete":
            mail_id = body.get("id")
            if mail_id is not None:
                self.storage.delete_vip_mail(int(mail_id))
            self._send_json(200, {"ok": True, "unread": self.storage.unread_count()})
            return

        if route == "/api/rules/add":
            rid = self.storage.add_rule(body)
            self.storage.add_log("info", f"Yeni kural eklendi: {body.get('name', '')}")
            self._send_json(200, {"ok": True, "id": rid, "rules": self.storage.list_rules()})
            return

        if route == "/api/rules/toggle":
            rid = int(body.get("id"))
            enabled = bool(body.get("enabled", True))
            self.storage.toggle_rule(rid, enabled)
            self._send_json(200, {"ok": True, "rules": self.storage.list_rules()})
            return

        if route == "/api/rules/delete":
            rid = int(body.get("id"))
            self.storage.delete_rule(rid)
            self._send_json(200, {"ok": True, "rules": self.storage.list_rules()})
            return

        if route == "/api/rules/test":
            rules = self.storage.list_rules()
            matched = match_rules(
                rules,
                str(body.get("sender_name") or ""),
                str(body.get("sender_email") or ""),
                str(body.get("subject") or ""),
                str(body.get("snippet") or ""),
            )
            self._send_json(200, {"ok": True, "matched": matched})
            return

        if route == "/api/settings":
            self.storage.save_settings(body)
            if "autostart" in body:
                set_autostart_enabled(bool(body["autostart"]), self.launch_cmd)
            self.watcher.trigger_now()
            settings = self.storage.get_settings()
            settings["autostart"] = get_autostart_enabled()
            self._send_json(200, {"ok": True, "settings": settings})
            return

        if route == "/api/test-gmail":
            email_addr = str(body.get("email") or "").strip()
            app_pw = str(body.get("app_password") or "").replace(" ", "").strip()
            host = str(body.get("imap_host") or "imap.gmail.com").strip()
            port = int(body.get("imap_port") or 993)
            if not app_pw:
                saved_email, saved_pw, saved_host, saved_port = self.storage.get_credentials()
                email_addr = email_addr or saved_email
                app_pw = saved_pw
                host = host or saved_host
                port = port or saved_port
            ok, msg, count = test_imap_connection(email_addr, app_pw, host, port)
            self.storage.add_log("info" if ok else "error", msg)
            self._send_json(200, {"ok": ok, "message": msg, "count": count})
            return

        if route == "/api/test-ntfy":
            s = self.storage.get_settings()
            topic = str(body.get("ntfy_topic") or s["ntfy_topic"]).strip()
            server = str(body.get("ntfy_server") or s["ntfy_server"]).strip()
            ok, msg = send_ntfy_push(
                topic,
                "Postaci Guvercin — Test Uçuşu",
                "Güvercin telefonuna başarıyla ulaştı! VIP mailler artık anında burada.",
                priority="critical",
                server=server,
            )
            play_chime("normal")
            send_windows_toast("Postacı Güvercin", "Test bildirimi gönderildi!", tray=self.tray)
            self.storage.add_log("info" if ok else "warn", msg)
            self._send_json(200, {"ok": ok, "message": msg})
            return

        self._send_json(404, {"ok": False, "error": "Bilinmeyen uç nokta."})


class ThreadingTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def start_server(
    ui_dir: Path,
    storage: Storage,
    watcher: MailWatcher,
    tray: Any = None,
    launch_cmd: str = "",
) -> tuple[ThreadingTCPServer, int]:
    """Start local HTTP server on 127.0.0.1 with an ephemeral free port."""

    class BoundHandler(PigeonRequestHandler):
        pass

    BoundHandler.storage = storage
    BoundHandler.watcher = watcher
    BoundHandler.tray = tray
    BoundHandler.launch_cmd = launch_cmd

    httpd = ThreadingTCPServer(("127.0.0.1", 0), functools.partial(BoundHandler, directory=str(ui_dir)))
    port = int(httpd.server_address[1])
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port
