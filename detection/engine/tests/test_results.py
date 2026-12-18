"""Focused unit tests for detection.engine.results.

All file writes go to temporary directories; the repository's default
output path is never created or written by these tests.
"""

import json
import shutil
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path

from detection.engine import results


FULL_DEVICE = {
    "device_path": "/sys/devices/pci0000.00/usb1/1-2",
    "vendor_id": "2341", "product_id": "8036",
    "manufacturer": "Arduino", "product": "Arduino Leonardo",
    "serial_number": "ABC123", "interfaces": [],
}
FULL_BEHAVIOR = {
    "device_path": "/dev/input/event5",
    "session": {"connected_at": "2026-12-02 10:00:00",
                "window_minutes": 5, "duration_minutes": 4.85},
    "keystroke_analysis": {"total_keys": 80, "estimated_wpm": 75.0,
                           "sample_sufficient": True},
    "network_activity": [{"signal": "tcp_connection_established",
                          "seconds_after_plug": 3.0, "remote_port": 443}],
    "permission_changes": [],
    "process_executions": [{"signal": "interpreter_process_seen",
                            "seconds_after_plug": 1.0, "process": "sh"}],
}
INDICATORS = [{"id": "high_typing_speed", "category": "keystroke",
               "severity": "medium", "description": "fast typing",
               "evidence": {"estimated_wpm": 75.0}}]


class BuildResultTests(unittest.TestCase):

    def test_result_contains_all_expected_fields(self):
        result = results.build_result(
            "behavior_report", "medium", INDICATORS,
            device=FULL_DEVICE, input_device="/dev/input/event5",
            behavior=FULL_BEHAVIOR,
        )
        self.assertEqual(
            set(result),
            {"timestamp", "event_type", "device", "input_device",
             "severity", "indicators", "behavior_summary"},
        )
        self.assertEqual(result["event_type"], "behavior_report")
        self.assertEqual(result["severity"], "medium")
        self.assertIs(result["indicators"], INDICATORS)
        self.assertEqual(result["input_device"], "/dev/input/event5")

    def test_timestamp_is_utc_iso(self):
        result = results.build_result("device_connected", "info", [])
        parsed = datetime.fromisoformat(result["timestamp"])
        self.assertIsNotNone(parsed.tzinfo)
        self.assertTrue(result["timestamp"].endswith("+00:00"))

    def test_device_identity_is_three_field_subset(self):
        result = results.build_result(
            "device_connected", "info", [], device=FULL_DEVICE)
        self.assertEqual(
            set(result["device"]),
            {"device_path", "vendor_id", "product_id"},
        )
        self.assertEqual(result["device"]["vendor_id"], "2341")
        self.assertNotIn("manufacturer", result["device"])

    def test_behavior_summary_is_condensed(self):
        result = results.build_result(
            "behavior_report", "medium", INDICATORS, behavior=FULL_BEHAVIOR)
        summary = result["behavior_summary"]
        self.assertEqual(summary["duration_minutes"], 4.85)
        self.assertEqual(summary["total_keys"], 80)
        self.assertEqual(summary["estimated_wpm"], 75.0)
        self.assertEqual(summary["network_events"], 1)
        self.assertEqual(summary["permission_events"], 0)
        self.assertEqual(summary["process_events"], 1)
        self.assertIsNone(summary["keystroke_error"])
        # The raw report structures must not be dumped.
        self.assertNotIn("keystroke_analysis", summary)
        self.assertNotIn("network_activity", summary)

    def test_missing_arguments_become_null(self):
        result = results.build_result("device_disconnected", "info", [])
        self.assertIsNone(result["device"])
        self.assertIsNone(result["input_device"])
        self.assertIsNone(result["behavior_summary"])

    def test_none_indicators_become_empty_list(self):
        result = results.build_result("device_disconnected", "info", None)
        self.assertEqual(result["indicators"], [])

    def test_keystroke_error_is_captured(self):
        behavior = {
            "session": {},
            "keystroke_analysis": {"error": "no device"},
            "network_activity": [], "permission_changes": [],
            "process_executions": [],
        }
        result = results.build_result(
            "behavior_report", "info", [], behavior=behavior)
        summary = result["behavior_summary"]
        self.assertEqual(summary["keystroke_error"], "no device")
        self.assertIsNone(summary["total_keys"])
        self.assertEqual(summary["network_events"], 0)

    def test_output_is_json_serialisable(self):
        result = results.build_result(
            "behavior_report", "medium", INDICATORS,
            device=FULL_DEVICE, input_device="/dev/input/event5",
            behavior=FULL_BEHAVIOR,
        )
        json.dumps(result)


class DeviceIdentityTests(unittest.TestCase):

    def test_full_device_returns_identity_fields(self):
        identity = results._device_identity(FULL_DEVICE)
        self.assertEqual(
            set(identity), {"device_path", "vendor_id", "product_id"})

    def test_none_device_returns_none(self):
        self.assertIsNone(results._device_identity(None))

    def test_empty_device_returns_none(self):
        self.assertIsNone(results._device_identity({}))


class ResultWriterTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test-results-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_write_creates_directories_and_appends(self):
        out = self.tmp / "nested" / "deeper" / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)

        self.assertTrue(
            writer.write(results.build_result("device_connected", "info", [])))
        self.assertTrue(
            writer.write(results.build_result("device_disconnected",
                                              "info", [])))
        self.assertTrue(out.exists())
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 2)

    def test_written_lines_round_trip_as_json(self):
        out = self.tmp / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)
        writer.write(results.build_result(
            "behavior_report", "medium", INDICATORS,
            device=FULL_DEVICE, input_device="/dev/input/event5",
            behavior=FULL_BEHAVIOR))

        parsed = json.loads(out.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(parsed["severity"], "medium")
        self.assertEqual(parsed["indicators"][0]["id"], "high_typing_speed")
        self.assertEqual(parsed["device"]["product_id"], "8036")

    def test_file_ends_with_newline(self):
        out = self.tmp / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)
        writer.write(results.build_result("device_connected", "info", []))
        self.assertTrue(out.read_text(encoding="utf-8").endswith("\n"))

    def test_non_serialisable_result_returns_false(self):
        out = self.tmp / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)
        self.assertFalse(writer.write({"bad": object()}))

    def test_non_serialisable_result_writes_nothing(self):
        out = self.tmp / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)
        writer.write(results.build_result("device_connected", "info", []))
        size_before = out.stat().st_size

        writer.write({"bad": object()})
        self.assertEqual(out.stat().st_size, size_before)

    def test_unwritable_path_returns_false(self):
        # The parent of the output path is an existing file, so mkdir must
        # fail - the writer must report False instead of raising.
        blocked = self.tmp / "a_file.txt"
        blocked.write_text("x", encoding="utf-8")
        writer = results.ResultWriter(output_path=blocked / "out.jsonl")
        self.assertFalse(
            writer.write(results.build_result("device_connected", "info", [])))

    def test_concurrent_writes_from_many_threads(self):
        out = self.tmp / "threads" / "detection_results.jsonl"
        writer = results.ResultWriter(output_path=out)
        result = results.build_result("device_disconnected", "info", [])
        errors = []

        def hammer():
            try:
                for _ in range(5):
                    if writer.write(result) is not True:
                        errors.append("write returned False")
            except Exception as exc:  # noqa: BLE001
                errors.append(str(exc))

        threads = [threading.Thread(target=hammer) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        lines = out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(errors, [])
        self.assertEqual(len(lines), 40)
        for line in lines:
            json.loads(line)

    def test_default_output_path_is_engine_output_file(self):
        # Construction only - no write, so no directory is created.
        writer = results.ResultWriter()
        self.assertEqual(writer.output_path, results.DEFAULT_OUTPUT_PATH)
        self.assertEqual(writer.output_path.name, "detection_results.jsonl")
        self.assertEqual(writer.output_path.parent.name, "output")
        self.assertEqual(
            writer.output_path.parent.parent,
            Path(results.__file__).resolve().parent,
        )


if __name__ == "__main__":
    unittest.main()
