"""Focused unit tests for detection.engine.rules.

Rules are pure functions over plain dicts: no evdev/psutil import and no
real USB hardware needed.
"""

import json
import unittest

from detection.engine import rules


def make_report(**overrides):
    """A minimal BehaviorManager report; override only what a test needs."""
    report = {
        "device_path": "/dev/input/event5",
        "session": {"window_minutes": 5, "duration_minutes": 5.0},
        "keystroke_analysis": {},
        "network_activity": [],
        "permission_changes": [],
        "process_executions": [],
    }
    report.update(overrides)
    return report


class DeviceEventTests(unittest.TestCase):

    def test_new_hid_device_is_informational(self):
        result = rules.evaluate_device_event({
            "event": "device_connected",
            "device": {"device_path": "/sys/devices/usb1/1-2",
                       "vendor_id": "2341", "product_id": "8036"},
            "classification": {"device_types": ["HID"],
                               "is_hid": True, "is_composite": False},
        })
        self.assertEqual(result["severity"], "info")
        self.assertEqual(len(result["indicators"]), 1)
        indicator = result["indicators"][0]
        self.assertEqual(indicator["id"], "new_hid_device")
        self.assertEqual(indicator["severity"], "info")
        self.assertEqual(
            set(indicator),
            {"id", "category", "severity", "description", "evidence"},
        )
        self.assertEqual(indicator["evidence"]["vendor_id"], "2341")
        self.assertEqual(indicator["evidence"]["product_id"], "8036")

    def test_composite_device_is_informational(self):
        result = rules.evaluate_device_event({
            "event": "device_connected",
            "device": {"device_path": "/sys/x"},
            "classification": {"is_hid": True, "is_composite": True},
        })
        self.assertEqual(result["severity"], "info")
        self.assertEqual(len(result["indicators"]), 2)
        ids = [indicator["id"] for indicator in result["indicators"]]
        self.assertIn("composite_device", ids)

    def test_disconnect_event_has_no_indicators(self):
        result = rules.evaluate_device_event({
            "event": "device_disconnected",
            "device": {"device_path": "/sys/x"},
        })
        self.assertEqual(result, {"severity": "info", "indicators": []})

    def test_non_hid_connect_has_no_indicators(self):
        result = rules.evaluate_device_event({
            "event": "device_connected",
            "device": {"device_path": "/sys/x"},
            "classification": {"is_hid": False, "is_composite": False},
        })
        self.assertEqual(result, {"severity": "info", "indicators": []})

    def test_non_dict_classification_does_not_crash(self):
        # A truthy non-dict classification used to raise AttributeError and
        # could terminate the dispatcher thread; it is treated as absent.
        for malformed in ("HID", ["HID"], 42, True, []):
            result = rules.evaluate_device_event({
                "event": "device_connected",
                "device": {"device_path": "/sys/x"},
                "classification": malformed,
            })
            self.assertEqual(result, {"severity": "info", "indicators": []})

    def test_non_dict_device_does_not_crash(self):
        # The classification says HID, but the device identity is unusable:
        # the indicator is still produced with null evidence fields.
        for malformed in ("not-a-device", ["/sys/x"], 42):
            result = rules.evaluate_device_event({
                "event": "device_connected",
                "device": malformed,
                "classification": {"is_hid": True, "is_composite": False},
            })
            self.assertEqual(result["severity"], "info")
            self.assertEqual(len(result["indicators"]), 1)
            indicator = result["indicators"][0]
            self.assertEqual(indicator["id"], "new_hid_device")
            self.assertIsNone(indicator["evidence"]["device_path"])
            self.assertIsNone(indicator["evidence"]["vendor_id"])
            self.assertIsNone(indicator["evidence"]["product_id"])


class KeystrokeRuleTests(unittest.TestCase):

    def test_high_wpm_with_sufficient_sample_is_medium(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={
                "total_keys": 80, "estimated_wpm": 75.0,
                "sample_sufficient": True, "regular_timing": False,
                "started_immediately": False,
            }))
        self.assertEqual(result["severity"], "medium")
        self.assertEqual(result["indicators"][0]["id"], "high_typing_speed")

    def test_high_wpm_without_sufficient_sample_is_ignored(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={
                "estimated_wpm": 75.0, "sample_sufficient": False,
                "regular_timing": False, "started_immediately": False,
            }))
        self.assertEqual(result, {"severity": "info", "indicators": []})

    def test_regular_timing_is_medium(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={
                "estimated_wpm": 45.0, "sample_sufficient": True,
                "regular_timing": True, "started_immediately": False,
            }))
        self.assertEqual(result["severity"], "medium")
        self.assertEqual(result["indicators"][0]["id"], "regular_key_timing")

    def test_started_immediately_is_low(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={
                "estimated_wpm": 45.0, "sample_sufficient": True,
                "regular_timing": False, "started_immediately": True,
            }))
        self.assertEqual(result["severity"], "low")
        self.assertEqual(result["indicators"][0]["severity"], "low")

    def test_error_keystroke_analysis_is_safe(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"error": "device unavailable"}))
        self.assertEqual(result, {"severity": "info", "indicators": []})

    def test_missing_wpm_is_safe(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"sample_sufficient": True,
                                "estimated_wpm": None}))
        self.assertEqual(result, {"severity": "info", "indicators": []})


class NearPlugRuleTests(unittest.TestCase):

    def test_near_plug_tcp_connection_is_medium_with_caveat(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 4.5,
                               "pid": 1234,
                               "local_address": "192.168.1.10",
                               "local_port": 51234,
                               "remote_address": "93.184.216.34",
                               "remote_port": 443}]))
        self.assertEqual(result["severity"], "medium")
        indicator = result["indicators"][0]
        self.assertEqual(indicator["id"], "tcp_connection_established")
        self.assertEqual(indicator["category"], "network")
        self.assertEqual(indicator["severity"], "medium")
        self.assertIn("does not prove", indicator["description"])
        self.assertEqual(indicator["evidence"]["remote_port"], 443)
        self.assertEqual(indicator["evidence"]["seconds_after_plug"], 4.5)

    def test_later_tcp_connection_is_low(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 30.0}]))
        self.assertEqual(result["severity"], "low")
        self.assertEqual(result["indicators"][0]["severity"], "low")

    def test_tcp_connection_at_exactly_ten_seconds_is_medium(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 10.0}]))
        self.assertEqual(result["severity"], "medium")

    def test_tcp_connection_without_seconds_is_low(self):
        # Conservative: the near-plug window cannot be confirmed.
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "tcp_connection_established"}]))
        self.assertEqual(result["severity"], "low")

    def test_interpreter_within_window_is_low_with_caveat(self):
        result = rules.evaluate_behavior_report(make_report(
            process_executions=[{"signal": "interpreter_process_seen",
                                 "seconds_after_plug": 2.0,
                                 "process": "python3"}]))
        self.assertEqual(result["severity"], "low")
        self.assertIn("does not prove that a malicious script ran",
                      result["indicators"][0]["description"])

    def test_interpreter_outside_window_is_ignored(self):
        result = rules.evaluate_behavior_report(make_report(
            process_executions=[{"signal": "interpreter_process_seen",
                                 "seconds_after_plug": 30.0,
                                 "process": "bash"}]))
        self.assertEqual(result["indicators"], [])

    def test_benign_permission_change_is_low_with_caveat(self):
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/tmp/notes.txt",
                                 "old_mode": "0o644", "new_mode": "0o600",
                                 "seconds_after_plug": 8.0}]))
        self.assertEqual(result["severity"], "low")
        indicator = result["indicators"][0]
        self.assertEqual(indicator["id"], "file_permissions_changed")
        self.assertEqual(indicator["severity"], "low")
        self.assertIn("does not prove", indicator["description"])

    def test_risky_permission_change_is_medium(self):
        # New mode grants others write access (world-writable).
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/tmp/dropper",
                                 "old_mode": "0o644", "new_mode": "0o777",
                                 "seconds_after_plug": 8.0}]))
        self.assertEqual(result["severity"], "medium")
        self.assertEqual(result["indicators"][0]["severity"], "medium")

    def test_permission_change_without_new_mode_is_low(self):
        # Without the observed mode the risky check cannot be confirmed.
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/tmp/notes.txt",
                                 "seconds_after_plug": 5.0}]))
        self.assertEqual(result["severity"], "low")

    def test_multiple_permission_events_produce_multiple_indicators(self):
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[
                {"signal": "file_permissions_changed", "file": "/tmp/a",
                 "old_mode": "0o644", "new_mode": "0o777",
                 "seconds_after_plug": 3.0},
                {"signal": "file_permissions_changed", "file": "/tmp/b",
                 "old_mode": "0o600", "new_mode": "0o644",
                 "seconds_after_plug": 7.0},
            ]))
        self.assertEqual(len(result["indicators"]), 2)
        severities = [indicator["severity"]
                      for indicator in result["indicators"]]
        self.assertEqual(severities, ["medium", "low"])

    def test_multiple_network_events_produce_multiple_indicators(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[
                {"signal": "tcp_connection_established",
                 "seconds_after_plug": 2.0},
                {"signal": "tcp_connection_established",
                 "seconds_after_plug": 30.0},
            ]))
        self.assertEqual(len(result["indicators"]), 2)
        severities = [indicator["severity"]
                      for indicator in result["indicators"]]
        self.assertEqual(severities, ["medium", "low"])


class AggregationTests(unittest.TestCase):

    def test_no_indicators_is_info(self):
        result = rules.evaluate_behavior_report(make_report())
        self.assertEqual(result["severity"], "info")

    def test_only_low_indicators_is_low(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"started_immediately": True},
            process_executions=[{"signal": "interpreter_process_seen",
                                 "seconds_after_plug": 1.0, "process": "sh"}]))
        self.assertEqual(result["severity"], "low")

    def test_single_medium_is_medium(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True,
                                "started_immediately": True}))
        self.assertEqual(result["severity"], "medium")

    def test_two_mediums_from_same_category_stay_medium(self):
        # Fast typing + regular timing come from the same observation
        # source, so they are not independent enough for a high verdict.
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True,
                                "regular_timing": True}))
        self.assertEqual(result["severity"], "medium")

    def test_independent_mediums_raise_to_high(self):
        # A risky permission change plus a near-plug TCP connection are
        # two independent medium observations.
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/tmp/dropper",
                                 "old_mode": "0o644", "new_mode": "0o777",
                                 "seconds_after_plug": 3.0}],
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 3.0}]))
        self.assertEqual(result["severity"], "high")

    def test_keystroke_medium_plus_risky_permission_medium_is_high(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True},
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/home/user/.bashrc",
                                 "old_mode": "0o644", "new_mode": "0o777",
                                 "seconds_after_plug": 12.0}]))
        self.assertEqual(result["severity"], "high")

    def test_keystroke_medium_plus_near_plug_tcp_medium_is_high(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True},
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 2.0}]))
        self.assertEqual(result["severity"], "high")

    def test_high_survives_mixed_low_indicators(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"regular_timing": True,
                                "started_immediately": True},
            permission_changes=[{"signal": "file_permissions_changed",
                                 "file": "/tmp/dropper",
                                 "old_mode": "0o644", "new_mode": "0o777",
                                 "seconds_after_plug": 4.0}],
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 30.0}],
            process_executions=[{"signal": "interpreter_process_seen",
                                 "seconds_after_plug": 1.0,
                                 "process": "sh"}]))
        self.assertEqual(result["severity"], "high")


class SerialisationTests(unittest.TestCase):

    def test_results_are_json_serialisable(self):
        device_result = rules.evaluate_device_event({
            "device": {"device_path": "/sys/x"},
            "classification": {"is_hid": True, "is_composite": True},
        })
        behavior_result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True},
            network_activity=[{"signal": "tcp_connection_established",
                               "seconds_after_plug": 3.0}]))
        json.dumps(device_result)
        json.dumps(behavior_result)


if __name__ == "__main__":
    unittest.main()
