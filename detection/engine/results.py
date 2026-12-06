"""DetectionResult structure and JSONL persistence.

A ``DetectionResult`` contains: UTC timestamp, USB identity, input device,
severity, matched indicators and the available behavior summary.  Results
are appended as one JSON object per line to::

    detection/engine/output/detection_results.jsonl

The output directory is created if needed and all file errors are handled
gracefully (logged, never raised into the engine threads).
"""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

# Resolved relative to this file so the path does not depend on the CWD.
DEFAULT_OUTPUT_PATH = Path(__file__).resolve().parent / "output" / "detection_results.jsonl"


def build_result(event_type, severity, indicators, device=None, input_device=None, behavior=None):
    """Return a JSON-serializable DetectionResult dict."""
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "device": _device_identity(device),
        "input_device": input_device,
        "severity": severity,
        "indicators": indicators or [],
        "behavior_summary": _behavior_summary(behavior),
    }


def _device_identity(device):
    """Extract the stable USB identity fields from a full device dict."""
    if not device:
        return None
    return {
        "device_path": device.get("device_path"),
        "vendor_id": device.get("vendor_id"),
        "product_id": device.get("product_id"),
    }


def _behavior_summary(behavior):
    """Condense a BehaviorManager report into a few JSON-safe values."""
    if not behavior:
        return None

    session = behavior.get("session") or {}
    keystrokes = behavior.get("keystroke_analysis") or {}

    return {
        "connected_at": session.get("connected_at"),
        "duration_minutes": session.get("duration_minutes"),
        "total_keys": keystrokes.get("total_keys"),
        "estimated_wpm": keystrokes.get("estimated_wpm"),
        "keystroke_error": keystrokes.get("error"),
        "network_events": len(behavior.get("network_activity") or []),
        "permission_changes": behavior.get("permission_changes") or [],
        "permission_events": len(behavior.get("permission_changes") or []),
        "process_events": len(behavior.get("process_executions") or []),
    }


class ResultWriter:
    """Thread-safe append-only JSONL writer for DetectionResult records."""

    def __init__(self, output_path=None):
        self.output_path = Path(output_path) if output_path is not None else DEFAULT_OUTPUT_PATH
        self._lock = threading.Lock()

    def write(self, result):
        """Append *result* as one JSON line; True on success, False on error."""
        try:
            line = json.dumps(result)
        except (TypeError, ValueError) as exc:
            print(f"[!] Detection result is not JSON-serialisable: {exc}")
            return False

        try:
            with self._lock:
                self.output_path.parent.mkdir(parents=True, exist_ok=True)
                with self.output_path.open("a", encoding="utf-8") as file:
                    file.write(line + "\n")
                    file.flush()
        except OSError as exc:
            print(f"[!] Could not write detection result: {exc}")
            return False

        return True
