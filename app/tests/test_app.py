"""Unit and integration tests for the USB HID Security Demo Dashboard."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import data_reader  # noqa: E402
import demo_data  # noqa: E402
import server  # noqa: E402


def make_event(
    event_type: str = "device_connected",
    severity: str = "info",
    timestamp: str = "2026-12-03T09:15:42.123456+00:00",
    device_path: str | None = "/sys/devices/pci0000:00/usb1/1-2",
    vendor_id: str | None = "2341",
    product_id: str | None = "8036",
    input_device: str | None = None,
    indicators: list | None = None,
    behavior_summary: dict | None = None,
) -> dict:
    device = (
        None
        if device_path is None and vendor_id is None and product_id is None
        else {
            "device_path": device_path,
            "vendor_id": vendor_id,
            "product_id": product_id,
        }
    )
    return {
        "timestamp": timestamp,
        "event_type": event_type,
        "device": device,
        "input_device": input_device,
        "severity": severity,
        "indicators": [] if indicators is None else indicators,
        "behavior_summary": behavior_summary,
    }


class DataReaderTests(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test-dashboard-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_missing_file_returns_missing_status(self) -> None:
        result = data_reader.read_detection_results(self.tmp / "nonexistent.jsonl")
        self.assertEqual(result["status"], "missing")
        self.assertFalse(result["source"]["file_exists"])
        self.assertEqual(result["events"], [])
        self.assertEqual(result["stats"]["overall_status"], "idle")

    def test_empty_file_returns_empty_status(self) -> None:
        path = self.tmp / "detection_results.jsonl"
        path.write_text("\n   \n\t\n", encoding="utf-8")
        result = data_reader.read_detection_results(path)
        self.assertEqual(result["status"], "empty")
        self.assertTrue(result["source"]["file_exists"])
        self.assertTrue(result["source"]["readable"])
        self.assertEqual(result["events"], [])

    def test_directory_path_returns_read_error(self) -> None:
        result = data_reader.read_detection_results(self.tmp)
        self.assertEqual(result["status"], "read_error")
        self.assertIsNotNone(result["error_message"])

    def test_tolerates_blank_lines_and_incomplete_last_line(self) -> None:
        path = self.tmp / "detection_results.jsonl"
        ev1 = make_event("device_connected", "info")
        ev2 = make_event(
            "behavior_report",
            "high",
            timestamp="2026-12-03T09:20:42+00:00",
            input_device="/dev/input/event5",
            behavior_summary={
                "connected_at": "2026-12-03 11:15:42",
                "duration_minutes": 4.9,
                "total_keys": None,
                "estimated_wpm": None,
                "keystroke_error": "device unavailable",
                "network_events": 1,
                "permission_events": 0,
                "process_events": 0,
            },
        )
        content = (
            json.dumps(ev1)
            + "\n\n"
            + json.dumps(ev2)
            + "\n"
            + '{"timestamp": "2026-12-03T09:21:00'
        )
        path.write_text(content, encoding="utf-8")

        result = data_reader.read_detection_results(path)
        self.assertEqual(result["status"], "partial_error")
        self.assertTrue(result["last_line_incomplete"])
        self.assertEqual(result["invalid_line_count"], 1)
        self.assertEqual(len(result["events"]), 2)
        self.assertEqual(
            result["events"][1]["event"]["behavior_summary"]["keystroke_error"],
            "device unavailable",
        )
        self.assertIsNone(
            result["events"][1]["event"]["behavior_summary"]["total_keys"]
        )

    def test_all_invalid_lines_returns_invalid_data(self) -> None:
        path = self.tmp / "detection_results.jsonl"
        path.write_text("not json\n[1, 2, 3]\n{\"event_type\": \"unknown\"}\n", encoding="utf-8")

        result = data_reader.read_detection_results(path)
        self.assertEqual(result["status"], "invalid_data")
        self.assertEqual(result["invalid_line_count"], 3)
        self.assertEqual(result["events"], [])

    def test_tracks_connected_devices_across_history(self) -> None:
        path = self.tmp / "detection_results.jsonl"
        lines = [
            make_event("device_connected", "info", device_path="/sys/usb/1-1", vendor_id="046d", product_id="c31c"),
            make_event("device_disconnected", "info", timestamp="2026-12-03T09:16:00+00:00", device_path="/sys/usb/1-1", vendor_id="046d", product_id="c31c"),
            make_event("device_connected", "info", timestamp="2026-12-03T09:17:00+00:00", device_path="/sys/usb/1-2", vendor_id="2341", product_id="8036"),
            make_event("behavior_report", "medium", timestamp="2026-12-03T09:22:00+00:00", device_path="/sys/usb/1-2", vendor_id="2341", product_id="8036", input_device="/dev/input/event5"),
        ]
        path.write_text("\n".join(json.dumps(item) for item in lines) + "\n", encoding="utf-8")

        result = data_reader.read_detection_results(path)
        self.assertEqual(result["status"], "ok")
        stats = result["stats"]
        self.assertEqual(stats["total_events"], 4)
        self.assertEqual(stats["connected_devices_count"], 1)
        self.assertEqual(stats["connected_devices"][0]["device_path"], "/sys/usb/1-2")
        self.assertEqual(stats["connected_devices"][0]["input_device"], "/dev/input/event5")
        self.assertEqual(stats["overall_status"], "warning")


class DemoDataTests(unittest.TestCase):

    def test_demo_payload_is_marked_and_schema_valid(self) -> None:
        payload = demo_data.get_demo_payload()
        self.assertTrue(payload["is_demo"])
        self.assertEqual(payload["source"]["mode"], "demo")
        self.assertGreater(len(payload["events"]), 0)
        for item in payload["events"]:
            ok, reason = data_reader._is_valid_record(item["event"])
            self.assertTrue(ok, msg=f"Invalid demo event: {reason}")


class ServerTests(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test-server-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data_file = self.tmp / "detection_results.jsonl"
        self.data_file.write_text(
            json.dumps(make_event("device_connected", "info")) + "\n",
            encoding="utf-8",
        )
        self.srv = server.create_server(
            host="127.0.0.1", port=0, data_file=self.data_file
        )
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.thread.join(timeout=5)

    def test_serves_static_index_and_assets(self) -> None:
        for path, expected_ct in (
            ("/", "text/html"),
            ("/styles.css", "text/css"),
            ("/app.js", "application/javascript"),
            ("/charts.js", "application/javascript"),
        ):
            with urlopen(f"{self.base_url}{path}") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn(expected_ct, resp.headers.get("Content-Type", ""))

    def test_api_events_and_demo_and_health(self) -> None:
        with urlopen(f"{self.base_url}/api/events") as resp:
            events_payload = json.loads(resp.read().decode("utf-8"))
        self.assertFalse(events_payload["is_demo"])
        self.assertEqual(events_payload["status"], "ok")
        self.assertEqual(len(events_payload["events"]), 1)

        with urlopen(f"{self.base_url}/api/demo") as resp:
            demo_payload = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(demo_payload["is_demo"])

        with urlopen(f"{self.base_url}/api/health") as resp:
            health_payload = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(health_payload["status"], "ok")
        self.assertTrue(health_payload["file_exists"])

    def test_blocks_path_traversal(self) -> None:
        with self.assertRaises(HTTPError) as ctx:
            urlopen(f"{self.base_url}/../server.py")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
