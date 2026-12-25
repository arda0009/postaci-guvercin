"""Windows Toast/Sound & ntfy mobile push notification dispatcher."""

from __future__ import annotations

import os
import subprocess
import threading
import urllib.error
import urllib.request
from typing import Any


def play_chime(priority: str = "normal") -> None:
    """Play a gentle brass-bell style chime using Windows winsound."""
    if os.name != "nt":
        return

    def _run() -> None:
        try:
            import winsound

            if priority == "critical":
                winsound.Beep(784, 110)
                winsound.Beep(988, 110)
                winsound.Beep(1175, 190)
            else:
                winsound.Beep(659, 100)
                winsound.Beep(880, 140)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def send_windows_toast(title: str, body: str, tray: Any = None) -> None:
    """Show a Windows notification via Tray balloon or WinRT Toast fallback."""
    if tray is not None:
        try:
            tray.show_balloon(title[:62], body[:240])
            return
        except Exception:
            pass

    if os.name != "nt":
        return

    safe_title = title.replace("'", "''")[:80]
    safe_body = body.replace("'", "''")[:200]
    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$nodes = $xml.GetElementsByTagName('text');"
        f"$nodes.Item(0).AppendChild($xml.CreateTextNode('{safe_title}')) > $null;"
        f"$nodes.Item(1).AppendChild($xml.CreateTextNode('{safe_body}')) > $null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($xml);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('PostaciGuvercin').Show($toast);"
    )
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def send_ntfy_push(
    topic: str,
    title: str,
    body: str,
    priority: str = "normal",
    server: str = "https://ntfy.sh",
) -> tuple[bool, str]:
    """Send push notification to ntfy mobile/desktop channel."""
    clean_topic = topic.strip().strip("/")
    if not clean_topic:
        return False, "ntfy kanal adı girilmemiş."

    base = server.strip().rstrip("/") or "https://ntfy.sh"
    url = f"{base}/{clean_topic}"
    prio = "5" if priority == "critical" else "3"
    tags = "envelope_with_arrow,rotating_light" if priority == "critical" else "bird,envelope"

    req = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        method="POST",
        headers={
            "Title": title.encode("ascii", "ignore").decode("ascii") or "Postaci Guvercin",
            "Priority": prio,
            "Tags": tags,
            "Click": "https://mail.google.com/",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if 200 <= resp.status < 300:
                return True, f"ntfy bildirimi gönderildi ({clean_topic})."
            return False, f"ntfy HTTP {resp.status}"
    except urllib.error.URLError as exc:
        return False, f"ntfy erişim hatası: {exc}"
    except Exception as exc:
        return False, f"ntfy hatası: {exc}"
