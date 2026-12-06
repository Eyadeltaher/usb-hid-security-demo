"""Decoupled JSONL reader and state aggregator for Detection Engine results.

Reads ``detection/engine/output/detection_results.jsonl`` line by line without
modifying the engine schema or inventing absent fields.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_RESULTS_PATH = (
    Path(__file__).resolve().parent.parent
    / "detection"
    / "engine"
    / "output"
    / "detection_results.jsonl"
)

VALID_EVENT_TYPES = frozenset({
    "device_connected",
    "device_disconnected",
    "behavior_report",
})

VALID_SEVERITIES = ("info", "low", "medium", "high")
SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3}

MAX_INVALID_LINE_SAMPLES = 20


def _empty_counts() -> dict[str, int]:
    return {level: 0 for level in VALID_SEVERITIES}


def _empty_event_type_counts() -> dict[str, int]:
    return {
        "device_connected": 0,
        "device_disconnected": 0,
        "behavior_report": 0,
    }


def _parse_iso_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _is_valid_record(record: Any) -> tuple[bool, str | None]:
    """Validate that a parsed JSON line matches the basic DetectionResult shape."""
    if not isinstance(record, dict):
        return False, f"Expected JSON object, got {type(record).__name__}"

    event_type = record.get("event_type")
    if event_type not in VALID_EVENT_TYPES:
        return False, f"Unknown or missing event_type: {event_type!r}"

    severity = record.get("severity")
    if severity not in SEVERITY_RANK:
        return False, f"Unknown or missing severity: {severity!r}"

    timestamp = record.get("timestamp")
    if not isinstance(timestamp, str) or not timestamp.strip():
        return False, "Missing or invalid timestamp"

    indicators = record.get("indicators")
    if not isinstance(indicators, list):
        return False, "Field 'indicators' must be a list"

    return True, None


def _compute_connected_devices(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replay connect/disconnect sequence to derive currently connected devices.

    Note: ``detection_results.jsonl`` is append-only across engine runs, so
    a device connected in an earlier interrupted run without a disconnect record
    remains listed until a matching ``device_disconnected`` is observed.
    """
    active: dict[str, dict[str, Any]] = {}

    for item in records:
        event = item["event"]
        event_type = event.get("event_type")
        device = event.get("device")
        if not isinstance(device, dict):
            continue

        device_path = device.get("device_path")
        if not isinstance(device_path, str) or not device_path:
            continue

        timestamp = event.get("timestamp")
        severity = event.get("severity", "info")

        if event_type == "device_connected":
            active[device_path] = {
                "device_path": device_path,
                "vendor_id": device.get("vendor_id"),
                "product_id": device.get("product_id"),
                "connected_at_utc": timestamp,
                "last_event_utc": timestamp,
                "highest_severity": severity,
                "input_device": None,
            }
        elif event_type == "device_disconnected":
            active.pop(device_path, None)
        elif event_type == "behavior_report" and device_path in active:
            entry = active[device_path]
            entry["last_event_utc"] = timestamp
            if event.get("input_device"):
                entry["input_device"] = event.get("input_device")
            if SEVERITY_RANK.get(severity, 0) > SEVERITY_RANK.get(
                entry["highest_severity"], 0
            ):
                entry["highest_severity"] = severity

    return list(active.values())


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute summary counts, connected devices, and overall health status."""
    severity_counts = _empty_counts()
    event_type_counts = _empty_event_type_counts()

    for item in records:
        event = item["event"]
        sev = event.get("severity")
        if sev in severity_counts:
            severity_counts[sev] += 1
        etype = event.get("event_type")
        if etype in event_type_counts:
            event_type_counts[etype] += 1

    connected_devices = _compute_connected_devices(records)
    alerts_count = (
        severity_counts["low"] + severity_counts["medium"] + severity_counts["high"]
    )

    if severity_counts["high"] > 0:
        overall_status = "high"
    elif severity_counts["medium"] > 0 or severity_counts["low"] > 0:
        overall_status = "warning"
    elif len(records) > 0:
        overall_status = "normal"
    else:
        overall_status = "idle"

    timestamps = [item["event"].get("timestamp") for item in records]
    latest_timestamp = timestamps[-1] if timestamps else None
    earliest_timestamp = timestamps[0] if timestamps else None

    return {
        "overall_status": overall_status,
        "total_events": len(records),
        "alerts_count": alerts_count,
        "connected_devices_count": len(connected_devices),
        "connected_devices": connected_devices,
        "severity_counts": severity_counts,
        "event_type_counts": event_type_counts,
        "earliest_timestamp": earliest_timestamp,
        "latest_timestamp": latest_timestamp,
    }


def read_detection_results(file_path: str | Path | None = None) -> dict[str, Any]:
    """Read and parse the Detection Engine JSONL file safely.

    Args:
        file_path: Optional override path. Defaults to ``DEFAULT_RESULTS_PATH``.

    Returns:
        A structured payload containing ``status``, ``is_demo``, ``source``,
        ``events`` (list of ``{"line_number": int, "event": dict}``),
        ``invalid_lines``, ``last_line_incomplete``, ``error_message``, and
        ``stats``.
    """
    target_path = Path(file_path) if file_path is not None else DEFAULT_RESULTS_PATH
    resolved_str = str(target_path.resolve())

    base_source = {
        "mode": "live_file",
        "path": resolved_str,
        "file_exists": target_path.exists(),
        "readable": False,
        "file_size_bytes": None,
        "modified_at_utc": None,
    }

    if not target_path.exists():
        return {
            "status": "missing",
            "is_demo": False,
            "source": base_source,
            "events": [],
            "invalid_lines": [],
            "invalid_line_count": 0,
            "last_line_incomplete": False,
            "error_message": None,
            "stats": summarize_records([]),
        }

    if target_path.is_dir():
        return {
            "status": "read_error",
            "is_demo": False,
            "source": base_source,
            "events": [],
            "invalid_lines": [],
            "invalid_line_count": 0,
            "last_line_incomplete": False,
            "error_message": "Target path is a directory, expected a JSONL file.",
            "stats": summarize_records([]),
        }

    try:
        stat = target_path.stat()
        base_source["file_size_bytes"] = stat.st_size
        base_source["modified_at_utc"] = datetime.fromtimestamp(
            stat.st_mtime, tz=timezone.utc
        ).isoformat()
        raw_lines = target_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return {
            "status": "read_error",
            "is_demo": False,
            "source": base_source,
            "events": [],
            "invalid_lines": [],
            "invalid_line_count": 0,
            "last_line_incomplete": False,
            "error_message": str(exc),
            "stats": summarize_records([]),
        }

    base_source["readable"] = True

    non_empty_indices = [idx for idx, line in enumerate(raw_lines) if line.strip()]
    if not non_empty_indices:
        return {
            "status": "empty",
            "is_demo": False,
            "source": base_source,
            "events": [],
            "invalid_lines": [],
            "invalid_line_count": 0,
            "last_line_incomplete": False,
            "error_message": None,
            "stats": summarize_records([]),
        }

    last_non_empty_idx = non_empty_indices[-1]
    records: list[dict[str, Any]] = []
    invalid_lines: list[dict[str, Any]] = []
    invalid_line_count = 0
    last_line_incomplete = False

    for idx in non_empty_indices:
        line_number = idx + 1
        stripped = raw_lines[idx].strip()
        is_last = idx == last_non_empty_idx

        try:
            parsed = json.loads(stripped)
        except ValueError as exc:
            invalid_line_count += 1
            if is_last:
                last_line_incomplete = True
            if len(invalid_lines) < MAX_INVALID_LINE_SAMPLES:
                invalid_lines.append({
                    "line_number": line_number,
                    "reason": f"Invalid JSON: {exc}",
                    "is_last_line": is_last,
                    "preview": stripped[:120],
                })
            continue

        valid, reason = _is_valid_record(parsed)
        if not valid:
            invalid_line_count += 1
            if is_last:
                last_line_incomplete = True
            if len(invalid_lines) < MAX_INVALID_LINE_SAMPLES:
                invalid_lines.append({
                    "line_number": line_number,
                    "reason": reason or "Invalid record structure",
                    "is_last_line": is_last,
                    "preview": stripped[:120],
                })
            continue

        records.append({
            "line_number": line_number,
            "event": parsed,
        })

    if not records and invalid_line_count > 0:
        status = "invalid_data"
    elif invalid_line_count > 0:
        status = "partial_error"
    else:
        status = "ok"

    return {
        "status": status,
        "is_demo": False,
        "source": base_source,
        "events": records,
        "invalid_lines": invalid_lines,
        "invalid_line_count": invalid_line_count,
        "last_line_incomplete": last_line_incomplete,
        "error_message": None,
        "stats": summarize_records(records),
    }



def read_enumeration_events(file_path=None):
    """Read Enumerator JSONL as informational dashboard events."""
    target = Path(file_path) if file_path is not None else (
        Path(__file__).resolve().parent.parent
        / "detection" / "enumeration" / "output" / "device_events.jsonl"
    )
    source = {
        "mode": "enumeration_file",
        "path": str(target.resolve()),
        "file_exists": target.exists(),
        "readable": False,
        "file_size_bytes": None,
        "modified_at_utc": None,
    }
    payload = {
        "status": "missing", "is_demo": False, "source": source,
        "events": [], "invalid_lines": [], "invalid_line_count": 0,
        "last_line_incomplete": False, "error_message": None,
        "stats": summarize_records([]),
    }
    if not target.exists():
        return payload
    try:
        stat = target.stat()
        source["file_size_bytes"] = stat.st_size
        source["modified_at_utc"] = datetime.fromtimestamp(
            stat.st_mtime, tz=timezone.utc
        ).isoformat()
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        payload["status"] = "read_error"
        payload["error_message"] = str(exc)
        return payload
    source["readable"] = True
    records = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except ValueError:
            payload["invalid_line_count"] += 1
            continue
        if (not isinstance(raw, dict)
                or raw.get("event") not in ("device_connected", "device_disconnected")
                or not isinstance(raw.get("timestamp"), str)
                or not isinstance(raw.get("device"), dict)):
            payload["invalid_line_count"] += 1
            continue
        event = {
            "event_type": raw["event"], "timestamp": raw["timestamp"],
            "severity": "info", "indicators": [], "device": raw["device"],
        }
        for key in ("classification", "history"):
            if key in raw:
                event[key] = raw[key]
        records.append({"line_number": number, "event": event})
    payload["events"] = records
    payload["status"] = ("ok" if records else
                            "invalid_data" if payload["invalid_line_count"] else "empty")
    payload["stats"] = summarize_records(records)
    return payload
