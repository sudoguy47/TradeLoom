"""TradeLoom UCP-600 — Native Windows Desktop Shell (WebView2).

Runs TradeLoom as a standalone Windows desktop application without browser tabs or address bars.
Automatically manages backend/frontend lifecycles and provides native desktop integration.
"""

from __future__ import annotations

import atexit
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional
import urllib.request
import urllib.error

# Ensure project root and backend are in sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
FRONTEND_DIR = PROJECT_ROOT / "frontend"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import webview  # pywebview with Edge WebView2

BACKEND_HOST = "127.0.0.1"
BACKEND_PORT = 8010
BACKEND_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}"
FRONTEND_PORT = 3000
FRONTEND_URL = f"http://localhost:{FRONTEND_PORT}"

# Track spawned subprocesses for clean shutdown
_spawned_processes: list[subprocess.Popen] = []


def _is_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    """Check if a TCP port is currently listening."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        try:
            s.connect((host, port))
            return True
        except (socket.timeout, ConnectionRefusedError, OSError):
            return False


def _check_backend_healthy() -> bool:
    """Check if the FastAPI backend /api/v1/health responds with 200."""
    try:
        req = urllib.request.Request(f"{BACKEND_URL}/api/v1/health", headers={"User-Agent": "TradeLoomDesktop/1.0"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def _ensure_backend_running() -> None:
    """Start the FastAPI backend if not already running."""
    if _check_backend_healthy():
        print(f"[Desktop Shell] Backend already active at {BACKEND_URL}")
        return

    print(f"[Desktop Shell] Starting backend on port {BACKEND_PORT}...")
    venv_python = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    python_exe = str(venv_python) if venv_python.exists() else sys.executable

    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)

    # Launch uvicorn
    cmd = [
        python_exe,
        "-m", "uvicorn",
        "app.main:app",
        "--host", BACKEND_HOST,
        "--port", str(BACKEND_PORT),
        "--log-level", "warning",
    ]

    p = subprocess.Popen(
        cmd,
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    _spawned_processes.append(p)

    # Wait up to 10 seconds for backend to become healthy
    for _ in range(20):
        time.sleep(0.5)
        if _check_backend_healthy():
            print(f"[Desktop Shell] Backend successfully started at {BACKEND_URL}")
            return

    print("[Desktop Shell] Warning: Backend start timed out. Continuing anyway...")


def _ensure_frontend_running() -> None:
    """Check if Next.js frontend is running; if not, spawn it in background."""
    if _is_port_open("localhost", FRONTEND_PORT, timeout=0.8):
        print(f"[Desktop Shell] Frontend already active at {FRONTEND_URL}")
        return

    print(f"[Desktop Shell] Starting Next.js frontend on port {FRONTEND_PORT}...")
    # Attempt npm run dev
    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
    try:
        p = subprocess.Popen(
            [npm_cmd, "run", "dev"],
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        _spawned_processes.append(p)
    except Exception as e:
        print(f"[Desktop Shell] Could not auto-start frontend via npm: {e}")


def _cleanup() -> None:
    """Terminate spawned subprocesses on application exit."""
    for p in _spawned_processes:
        try:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=2.0)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


atexit.register(_cleanup)


class DesktopAPI:
    """Exposed Python API accessible to JavaScript via window.pywebview.api."""

    def __init__(self, window: webview.Window):
        self._window = window

    def get_version(self) -> dict:
        return {
            "app": "TradeLoom UCP-600 Desktop",
            "version": "1.0.0",
            "os": "Windows",
            "backend_url": BACKEND_URL,
            "offline_ready": True,
        }

    def choose_file(self, file_type: str = "pdf") -> Optional[str]:
        """Open a native Windows file dialog to select a document."""
        file_types = ("PDF Files (*.pdf)",) if file_type == "pdf" else ("All Files (*.*)",)
        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=file_types,
        )
        if result and len(result) > 0:
            return result[0]
        return None

    def export_report_dialog(self, default_filename: str = "TradeLoom-Audit-Report.pdf") -> Optional[str]:
        """Open a native Windows save file dialog."""
        result = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=default_filename,
            file_types=("PDF Files (*.pdf)",),
        )
        return result if isinstance(result, str) else (result[0] if result else None)

    def is_backend_ready(self) -> bool:
        return _check_backend_healthy()


def main() -> None:
    print("=" * 60)
    print(" TradeLoom UCP-600 — Native Windows Desktop Shell")
    print("=" * 60)

    # 1. Ensure backend service is running
    _ensure_backend_running()

    # 2. Check/Start frontend
    _ensure_frontend_running()

    # Wait briefly for frontend to respond
    target_url = FRONTEND_URL
    for _ in range(8):
        if _is_port_open("localhost", FRONTEND_PORT, timeout=0.5):
            target_url = FRONTEND_URL
            break
        time.sleep(0.5)
    else:
        # Fallback if frontend port 3000 is still not listening
        if not _is_port_open("localhost", FRONTEND_PORT, timeout=0.5):
            print(f"[Desktop Shell] Warning: Frontend port {FRONTEND_PORT} not open yet. Will load fallback.")

    print(f"[Desktop Shell] Launching native window targeting {target_url}...")

    # Create the native desktop window using Edge WebView2
    window = webview.create_window(
        title="TradeLoom UCP-600 — Trade Finance Document Examination",
        url=target_url,
        width=1380,
        height=880,
        min_size=(1080, 700),
        background_color="#08090a",
        text_select=True,
        zoomable=True,
    )

    api = DesktopAPI(window)
    window.expose(
        api.get_version,
        api.choose_file,
        api.export_report_dialog,
        api.is_backend_ready,
    )

    try:
        webview.start(debug=False, gui="edgechromium")
    finally:
        _cleanup()


if __name__ == "__main__":
    main()
