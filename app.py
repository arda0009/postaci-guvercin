"""Desktop & System Tray launcher for Postacı Güvercin."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path

from core.server import start_server
from core.storage import Storage
from core.tray import TrayController
from core.watcher import MailWatcher

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
UI_DIR = BASE_DIR / "ui"
ICON_PATH = BASE_DIR / "assets" / "pigeon.ico"


def _find_edge_or_chrome() -> str | None:
    """Locate Microsoft Edge or Google Chrome on Windows for standalone app window."""
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return shutil.which("msedge") or shutil.which("chrome")


def _app_profile_dir() -> str:
    """Persistent browser profile directory so Edge/Chrome runs as a dedicated app window."""
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "PostaciGuvercin"
    else:
        base = Path(__file__).resolve().parent / "data"
    profile = base / "app_profile"
    try:
        profile.mkdir(parents=True, exist_ok=True)
        return str(profile)
    except OSError:
        return tempfile.mkdtemp(prefix="pg_profile_")


def _launch_cmd_for_autostart() -> str:
    """Build command string for Windows HKCU Run startup entry."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    return f'"{sys.executable}" "{Path(__file__).resolve()}" --minimized'


def main() -> int:
    """Start storage, watcher, HTTP server, and System Tray."""
    storage = Storage()
    exit_event = threading.Event()
    tray_ref: list[TrayController | None] = [None]

    watcher = MailWatcher(storage=storage)
    server_url_holder = [""]
    window_lock = threading.Lock()
    active_proc: list[subprocess.Popen[bytes] | None] = [None]

    def open_ui_window() -> None:
        url = server_url_holder[0]
        if not url:
            return
        with window_lock:
            if active_proc[0] is not None and active_proc[0].poll() is None:
                return
            exe = _find_edge_or_chrome()
            if exe:
                active_proc[0] = subprocess.Popen(
                    [
                        exe,
                        f"--app={url}",
                        f"--user-data-dir={_app_profile_dir()}",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--window-size=1220,820",
                    ]
                )
            else:
                webbrowser.open(url)

    def exit_app() -> None:
        exit_event.set()

    tray = TrayController(
        icon_path=ICON_PATH if ICON_PATH.is_file() else None,
        on_open=open_ui_window,
        on_check_now=watcher.trigger_now,
        on_exit=exit_app,
    )
    tray_ref[0] = tray
    watcher.tray = tray

    httpd, port = start_server(
        UI_DIR,
        storage=storage,
        watcher=watcher,
        tray=tray,
        launch_cmd=_launch_cmd_for_autostart(),
    )
    server_url_holder[0] = f"http://127.0.0.1:{port}/"

    if "--no-gui" in sys.argv:
        print(f"Postacı Güvercin running at {server_url_holder[0]}")
        watcher.start()
        try:
            exit_event.wait()
        except KeyboardInterrupt:
            pass
    else:
        tray.start()
        watcher.start()
        if "--minimized" not in sys.argv:
            open_ui_window()
        try:
            exit_event.wait()
        except KeyboardInterrupt:
            pass
        tray.stop()

    watcher.stop()
    httpd.shutdown()
    httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
