"""Local HTTP server for the USB HID Security Demo Dashboard.

Serves the static web interface from ``app/static/`` and exposes read-only JSON
endpoints backed by ``data_reader.py`` and ``demo_data.py``.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    from .data_reader import DEFAULT_RESULTS_PATH, read_detection_results
    from .demo_data import get_demo_payload
except ImportError:
    from data_reader import DEFAULT_RESULTS_PATH, read_detection_results
    from demo_data import get_demo_payload

STATIC_DIR = Path(__file__).resolve().parent / "static"

EXTRA_MIME_TYPES = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class DashboardHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying configured JSONL source metadata."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        data_file: Path | None = None,
        static_dir: Path | None = None,
    ) -> None:
        self.data_file = Path(data_file) if data_file is not None else DEFAULT_RESULTS_PATH
        self.static_dir = Path(static_dir) if static_dir is not None else STATIC_DIR
        self.started_at_utc = datetime.now(timezone.utc).isoformat()
        super().__init__(server_address, RequestHandlerClass)


class DashboardRequestHandler(BaseHTTPRequestHandler):
    """Serve static assets and read-only detection JSON endpoints."""

    server: DashboardHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output concise and readable during live monitoring.
        return

    def _send_bytes(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        no_store: bool = False,
    ) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if no_store:
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            encoded,
            "application/json; charset=utf-8",
            no_store=True,
        )

    def _serve_static(self, request_path: str) -> None:
        rel_path = "index.html" if request_path in ("", "/") else request_path.lstrip("/")
        if rel_path.startswith("static/"):
            rel_path = rel_path[len("static/") :]

        static_root = self.server.static_dir.resolve()
        candidate = (static_root / rel_path).resolve()

        if not candidate.is_relative_to(static_root) or not candidate.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset not found"})
            return

        suffix = candidate.suffix.lower()
        content_type = EXTRA_MIME_TYPES.get(suffix)
        if not content_type:
            guessed, _ = mimetypes.guess_type(str(candidate))
            content_type = guessed or "application/octet-stream"

        try:
            data = candidate.read_bytes()
        except OSError as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"Failed to read static file: {exc}"},
            )
            return

        self._send_bytes(HTTPStatus.OK, data, content_type)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/events":
            payload = read_detection_results(self.server.data_file); payload = payload if payload["status"] not in ("missing", "empty") else __import__("app.data_reader" if __package__ else "data_reader", fromlist=["read_enumeration_events"]).read_enumeration_events()
            self._send_json(HTTPStatus.OK, payload)
            return

        if path == "/api/demo":
            payload = get_demo_payload()
            self._send_json(HTTPStatus.OK, payload)
            return

        if path == "/api/health":
            data_path = self.server.data_file
            self._send_json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "started_at_utc": self.server.started_at_utc,
                    "data_file": str(data_path.resolve()),
                    "file_exists": data_path.exists(),
                },
            )
            return

        if path == "/api/devices":
            if os.name != "nt":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "supported": False,
                        "source": "detection_engine_events",
                        "devices": [],
                    },
                )
                return

            try:
                devices = read_windows_usb_devices()
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {
                        "supported": True,
                        "source": "windows_pnp",
                        "devices": [],
                        "error": str(exc),
                    },
                )
                return

            self._send_json(
                HTTPStatus.OK,
                {
                    "supported": True,
                    "source": "windows_pnp",
                    "devices": devices,
                },
            )
            return

        self._serve_static(path)


def read_windows_usb_devices() -> list[dict[str, Any]]:
    """Return a read-only snapshot of present USB devices on Windows.

    The Linux enumeration and detection services remain the source of
    behavioral security events. This endpoint only fills the live device
    inventory on Windows, where pyudev/evdev and the Unix socket are not
    available.
    """
    script = r'''
$ErrorActionPreference = 'Stop'
$items = @(Get-PnpDevice -PresentOnly -ErrorAction Stop |
  Where-Object {
    $_.InstanceId -match '^USB\\VID_[0-9A-F]{4}&PID_[0-9A-F]{4}(?:\\|$)' -and
    $_.InstanceId -notmatch '&MI_[0-9A-F]{2}' -and
    $_.FriendlyName -notmatch 'Root Hub|Host Controller'
  } |
  ForEach-Object {
    $match = [regex]::Match($_.InstanceId, '^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})')
    $class = $_.Class
    if (-not $class -or $class -eq 'USB') { $class = 'USB device' }
    [PSCustomObject]@{
      display_name = $_.FriendlyName
      device_type = $class
      status = $_.Status
      vendor_id = $match.Groups[1].Value
      product_id = $match.Groups[2].Value
      device_path = ($_.InstanceId -replace '\\[^\\]*$', '')
    }
  })
if ($items.Count -eq 0) { '[]' }
else { ConvertTo-Json -InputObject $items -Depth 3 -Compress }
'''
    completed = subprocess.run(
        [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=8,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(detail or "Windows did not return the USB device list")

    decoded = json.loads(completed.stdout or "[]")
    if isinstance(decoded, dict):
        decoded = [decoded]
    if not isinstance(decoded, list):
        raise ValueError("Windows returned an unexpected USB device list")
    return [device for device in decoded if isinstance(device, dict)]


def create_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    data_file: str | Path | None = None,
) -> DashboardHTTPServer:
    """Create a configured ``DashboardHTTPServer`` instance."""
    resolved_data = Path(data_file) if data_file is not None else DEFAULT_RESULTS_PATH
    return DashboardHTTPServer(
        (host, port),
        DashboardRequestHandler,
        data_file=resolved_data,
        static_dir=STATIC_DIR,
    )


def main(argv: list[str] | None = None) -> None:
    """CLI entry point to start the local monitoring dashboard."""
    env_path = os.environ.get("USB_HID_RESULTS_PATH")
    parser = argparse.ArgumentParser(
        description="USB HID Security Demo — Local Monitoring Dashboard"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Bind port (default: 8080)",
    )
    parser.add_argument(
        "--data-file",
        default=env_path,
        help="Path to detection_results.jsonl (defaults to engine output path)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the dashboard automatically in the default web browser",
    )
    args = parser.parse_args(argv)

    server = create_server(host=args.host, port=args.port, data_file=args.data_file)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"[+] USB HID Security Dashboard running at {url}")
    print(f"[+] Reading JSONL source: {server.data_file.resolve()}")
    print("[+] Press Ctrl+C to stop.")

    if args.open:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[+] Shutting down dashboard server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
