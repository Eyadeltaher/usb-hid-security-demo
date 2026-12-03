"""Explicitly labeled synthetic demo dataset matching OUTPUT_SCHEMA.md.

Used only when the operator explicitly enables Demo Mode in the dashboard
(typically when no live JSONL output file exists yet). All records follow the
exact 7-field DetectionResult contract and rule definitions in
``detection/engine/rules.py``.
"""

from __future__ import annotations

from typing import Any

try:
    from .data_reader import summarize_records
except ImportError:
    from data_reader import summarize_records

DEMO_EVENTS: list[dict[str, Any]] = [
    {
        "timestamp": "2026-12-03T08:40:12.104512+00:00",
        "event_type": "device_connected",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-1",
            "vendor_id": "046d",
            "product_id": "c31c",
        },
        "input_device": None,
        "severity": "info",
        "indicators": [
            {
                "id": "new_hid_device",
                "category": "device",
                "severity": "info",
                "description": (
                    "A new USB HID device was connected. "
                    "A new HID device is not suspicious by itself."
                ),
                "evidence": {
                    "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-1",
                    "vendor_id": "046d",
                    "product_id": "c31c",
                    "is_hid": True,
                },
            }
        ],
        "behavior_summary": None,
    },
    {
        "timestamp": "2026-12-03T08:45:12.441920+00:00",
        "event_type": "behavior_report",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-1",
            "vendor_id": "046d",
            "product_id": "c31c",
        },
        "input_device": "/dev/input/event4",
        "severity": "info",
        "indicators": [],
        "behavior_summary": {
            "connected_at": "2026-12-03 10:40:12",
            "duration_minutes": 5.0,
            "total_keys": 42,
            "estimated_wpm": 34.5,
            "keystroke_error": None,
            "network_events": 0,
            "permission_events": 0,
            "process_events": 0,
        },
    },
    {
        "timestamp": "2026-12-03T08:48:05.018200+00:00",
        "event_type": "device_disconnected",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-1",
            "vendor_id": "046d",
            "product_id": "c31c",
        },
        "input_device": None,
        "severity": "info",
        "indicators": [],
        "behavior_summary": None,
    },
    {
        "timestamp": "2026-12-03T09:02:19.772100+00:00",
        "event_type": "device_connected",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3",
            "vendor_id": "17ef",
            "product_id": "6019",
        },
        "input_device": None,
        "severity": "info",
        "indicators": [
            {
                "id": "new_hid_device",
                "category": "device",
                "severity": "info",
                "description": (
                    "A new USB HID device was connected. "
                    "A new HID device is not suspicious by itself."
                ),
                "evidence": {
                    "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3",
                    "vendor_id": "17ef",
                    "product_id": "6019",
                    "is_hid": True,
                },
            }
        ],
        "behavior_summary": None,
    },
    {
        "timestamp": "2026-12-03T09:07:20.119044+00:00",
        "event_type": "behavior_report",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3",
            "vendor_id": "17ef",
            "product_id": "6019",
        },
        "input_device": "/dev/input/event6",
        "severity": "low",
        "indicators": [
            {
                "id": "typing_started_immediately",
                "category": "keystroke",
                "severity": "low",
                "description": (
                    "Typing began within 3 seconds of the device being plugged in."
                ),
                "evidence": {
                    "started_immediately": True,
                },
            }
        ],
        "behavior_summary": {
            "connected_at": "2026-12-03 11:02:19",
            "duration_minutes": 5.0,
            "total_keys": 27,
            "estimated_wpm": 48.0,
            "keystroke_error": None,
            "network_events": 0,
            "permission_events": 0,
            "process_events": 0,
        },
    },
    {
        "timestamp": "2026-12-03T09:15:42.123456+00:00",
        "event_type": "device_connected",
        "device": {
            "device_path": "/sys/devices/pci0000:00/usb1/1-2",
            "vendor_id": "2341",
            "product_id": "8036",
        },
        "input_device": None,
        "severity": "info",
        "indicators": [
            {
                "id": "new_hid_device",
                "category": "device",
                "severity": "info",
                "description": (
                    "A new USB HID device was connected. "
                    "A new HID device is not suspicious by itself."
                ),
                "evidence": {
                    "device_path": "/sys/devices/pci0000:00/usb1/1-2",
                    "vendor_id": "2341",
                    "product_id": "8036",
                    "is_hid": True,
                },
            },
            {
                "id": "composite_device",
                "category": "device",
                "severity": "info",
                "description": (
                    "The connected USB device is composite (more than one "
                    "interface). A composite device is not suspicious by itself."
                ),
                "evidence": {
                    "device_path": "/sys/devices/pci0000:00/usb1/1-2",
                    "is_composite": True,
                },
            },
        ],
        "behavior_summary": None,
    },
    {
        "timestamp": "2026-12-03T09:20:43.882019+00:00",
        "event_type": "behavior_report",
        "device": {
            "device_path": "/sys/devices/pci0000:00/usb1/1-2",
            "vendor_id": "2341",
            "product_id": "8036",
        },
        "input_device": "/dev/input/event5",
        "severity": "high",
        "indicators": [
            {
                "id": "high_typing_speed",
                "category": "keystroke",
                "severity": "medium",
                "description": (
                    "Typing speed was estimated at 88.4 WPM (threshold 60) "
                    "from a sufficient sample. Fast typing alone is not proof "
                    "of malicious activity."
                ),
                "evidence": {
                    "estimated_wpm": 88.4,
                    "sample_sufficient": True,
                },
            },
            {
                "id": "regular_key_timing",
                "category": "keystroke",
                "severity": "medium",
                "description": (
                    "Key press intervals were unusually regular (a robotic pattern). "
                    "Regular timing alone is not proof of malicious activity."
                ),
                "evidence": {
                    "regular_timing": True,
                },
            },
            {
                "id": "typing_started_immediately",
                "category": "keystroke",
                "severity": "low",
                "description": (
                    "Typing began within 3 seconds of the device being plugged in."
                ),
                "evidence": {
                    "started_immediately": True,
                },
            },
            {
                "id": "network_tool_near_plug",
                "category": "network",
                "severity": "medium",
                "description": (
                    "A network tool process ('curl') was observed 3.2 seconds after "
                    "plug-in. This only means a process such as curl or wget was "
                    "seen; it does not prove that a network connection occurred."
                ),
                "evidence": {
                    "signal": "network_tool_process_seen",
                    "tool": "curl",
                    "seconds_after_plug": 3.2,
                },
            },
            {
                "id": "interpreter_near_plug",
                "category": "process",
                "severity": "low",
                "description": (
                    "An interpreter process ('bash') was observed 1.4 seconds after "
                    "plug-in. Observing an interpreter does not prove that a "
                    "malicious script ran."
                ),
                "evidence": {
                    "signal": "interpreter_process_seen",
                    "process": "bash",
                    "seconds_after_plug": 1.4,
                },
            },
            {
                "id": "permission_tool_near_plug",
                "category": "permission",
                "severity": "low",
                "description": (
                    "A permission tool process ('chmod') was observed 5.1 seconds "
                    "after plug-in. Observing chmod does not prove that file "
                    "permissions were actually changed."
                ),
                "evidence": {
                    "signal": "permission_tool_process_seen",
                    "tool": "chmod",
                    "seconds_after_plug": 5.1,
                },
            },
        ],
        "behavior_summary": {
            "connected_at": "2026-12-03 11:15:42",
            "duration_minutes": 4.92,
            "total_keys": 114,
            "estimated_wpm": 88.4,
            "keystroke_error": None,
            "network_events": 1,
            "permission_events": 1,
            "process_events": 1,
        },
    },
    {
        "timestamp": "2026-12-03T09:21:07.654321+00:00",
        "event_type": "device_disconnected",
        "device": {
            "device_path": "/sys/devices/pci0000:00/usb1/1-2",
            "vendor_id": "2341",
            "product_id": "8036",
        },
        "input_device": None,
        "severity": "info",
        "indicators": [],
        "behavior_summary": None,
    },
    {
        "timestamp": "2026-12-03T09:24:11.003112+00:00",
        "event_type": "behavior_report",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3",
            "vendor_id": "17ef",
            "product_id": "6019",
        },
        "input_device": "/dev/input/event6",
        "severity": "medium",
        "indicators": [
            {
                "id": "high_typing_speed",
                "category": "keystroke",
                "severity": "medium",
                "description": (
                    "Typing speed was estimated at 64.2 WPM (threshold 60) "
                    "from a sufficient sample. Fast typing alone is not proof "
                    "of malicious activity."
                ),
                "evidence": {
                    "estimated_wpm": 64.2,
                    "sample_sufficient": True,
                },
            }
        ],
        "behavior_summary": {
            "connected_at": "2026-12-03 11:19:10",
            "duration_minutes": 5.0,
            "total_keys": 95,
            "estimated_wpm": 64.2,
            "keystroke_error": None,
            "network_events": 0,
            "permission_events": 0,
            "process_events": 0,
        },
    },
    {
        "timestamp": "2026-12-03T09:29:15.402190+00:00",
        "event_type": "behavior_report",
        "device": {
            "device_path": "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3",
            "vendor_id": "17ef",
            "product_id": "6019",
        },
        "input_device": "/dev/input/event6",
        "severity": "info",
        "indicators": [],
        "behavior_summary": {
            "connected_at": "2026-12-03 11:24:15",
            "duration_minutes": 5.0,
            "total_keys": 51,
            "estimated_wpm": 39.0,
            "keystroke_error": None,
            "network_events": 0,
            "permission_events": 0,
            "process_events": 0,
        },
    },
]


def get_demo_payload() -> dict[str, Any]:
    """Build a dashboard response payload from synthetic demo events."""
    wrapped = [
        {"line_number": idx + 1, "event": event}
        for idx, event in enumerate(DEMO_EVENTS)
    ]

    return {
        "status": "ok",
        "is_demo": True,
        "source": {
            "mode": "demo",
            "path": "synthetic://demo_data.py",
            "file_exists": False,
            "readable": True,
            "file_size_bytes": None,
            "modified_at_utc": None,
        },
        "events": wrapped,
        "invalid_lines": [],
        "invalid_line_count": 0,
        "last_line_incomplete": False,
        "error_message": None,
        "stats": summarize_records(wrapped),
    }
