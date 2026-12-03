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

    def test_network_tool_within_window_is_medium_with_caveat(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 4.5, "tool": "curl"}]))
        self.assertEqual(result["severity"], "medium")
        indicator = result["indicators"][0]
        self.assertEqual(indicator["id"], "network_tool_near_plug")
        self.assertIn("does not prove that a network connection occurred",
                      indicator["description"])
        self.assertEqual(indicator["evidence"]["tool"], "curl")
        self.assertEqual(indicator["evidence"]["seconds_after_plug"], 4.5)

    def test_network_tool_outside_window_is_ignored(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 15.0, "tool": "curl"}]))
        self.assertEqual(result["indicators"], [])

    def test_network_tool_at_exactly_ten_seconds_counts(self):
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 10.0, "tool": "nc"}]))
        self.assertEqual(result["severity"], "medium")

    def test_network_tool_without_seconds_is_ignored(self):
        # Conservative: the 10 s window cannot be confirmed.
        result = rules.evaluate_behavior_report(make_report(
            network_activity=[{"signal": "network_tool_process_seen",
                               "tool": "wget"}]))
        self.assertEqual(result["indicators"], [])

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

    def test_chmod_within_window_is_low_with_caveat(self):
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "permission_tool_process_seen",
                                 "seconds_after_plug": 8.0, "tool": "chmod"}]))
        self.assertEqual(result["severity"], "low")
        self.assertIn(
            "does not prove that file permissions were actually changed",
            result["indicators"][0]["description"])

    def test_chmod_outside_window_is_ignored(self):
        result = rules.evaluate_behavior_report(make_report(
            permission_changes=[{"signal": "permission_tool_process_seen",
                                 "seconds_after_plug": 55.0, "tool": "chmod"}]))
        self.assertEqual(result["indicators"], [])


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
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"estimated_wpm": 75.0,
                                "sample_sufficient": True},
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 3.0, "tool": "curl"}]))
        self.assertEqual(result["severity"], "high")

    def test_high_survives_mixed_low_indicators(self):
        result = rules.evaluate_behavior_report(make_report(
            keystroke_analysis={"regular_timing": True},
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 3.0, "tool": "wget"}],
            permission_changes=[{"signal": "permission_tool_process_seen",
                                 "seconds_after_plug": 4.0, "tool": "chmod"}]))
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
            network_activity=[{"signal": "network_tool_process_seen",
                               "seconds_after_plug": 3.0, "tool": "curl"}]))
        json.dumps(device_result)
        json.dumps(behavior_result)


if __name__ == "__main__":
    unittest.main()
