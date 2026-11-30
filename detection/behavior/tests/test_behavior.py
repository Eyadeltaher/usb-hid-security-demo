import json
import sys
import unittest
from unittest.mock import patch

import evdev
from evdev import ecodes

from detection.behavior.behavior_manager import BehaviorManager
from detection.behavior.monitors.network_monitor import NetworkMonitor
from detection.behavior.monitors.permission_monitor import PermissionMonitor
from detection.behavior.monitors.process_monitor import ProcessMonitor
from detection.behavior.session_tracker import SessionTracker


LETTER_KEYS = {
    getattr(ecodes, f"KEY_{letter}")
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
}


class FakeSession:
    """Lets a monitor run for one quick test pass."""

    start_seconds = 0

    def __init__(self):
        self.checks = 0

    def is_active(self):
        self.checks += 1
        return self.checks == 1


class FakeProcess:
    def __init__(self, process_id, name):
        self.info = {
            "pid": process_id,
            "name": name
        }


def choose_keyboard():
    keyboards = []

    for path in evdev.list_devices():
        device = None

        try:
            device = evdev.InputDevice(path)
            key_codes = set(
                device.capabilities().get(ecodes.EV_KEY, [])
            )

            if len(key_codes.intersection(LETTER_KEYS)) >= 10:
                keyboards.append((path, device.name))

        except (OSError, evdev.EvdevError):
            continue

        finally:
            if device is not None:
                device.close()

    if not keyboards:
        print("No readable keyboard devices were found.")
        return None

    print("Available keyboards:")
    for number, (path, name) in enumerate(keyboards, start=1):
        print(f"{number}. {name} - {path}")

    choice = input("Choose a keyboard number: ").strip()

    if not choice.isdigit():
        print("Please enter a number from the list.")
        return None

    index = int(choice) - 1
    if index < 0 or index >= len(keyboards):
        print("That number is not in the list.")
        return None

    return keyboards[index][0]


def run_live_keyboard_test():
    keyboard_path = choose_keyboard()
    if keyboard_path is None:
        return

    print("Live test started. Type harmless text in a text editor.")
    print("The test will run for about 30 seconds.")

    manager = BehaviorManager(session_minutes=0.5)
    report = manager.run_behavior_analysis(keyboard_path)

    print("\nLive test results:")
    print(json.dumps(report, indent=2))


class BehaviorTests(unittest.TestCase):
    def test_session_can_start_and_stop(self):
        session = SessionTracker(session_minutes=1)

        session.start_session()
        self.assertTrue(session.is_active())

        session.end_session()
        self.assertFalse(session.is_active())

    def test_process_monitor_finds_interpreter(self):
        monitor = ProcessMonitor(FakeSession())
        fake_processes = [
            FakeProcess(1, "bash"),
            FakeProcess(2, "firefox")
        ]

        with patch(
            "detection.behavior.monitors.process_monitor.psutil.process_iter",
            return_value=fake_processes
        ), patch(
            "detection.behavior.monitors.process_monitor.time.sleep"
        ):
            monitor.monitor_process_activity()

        self.assertEqual(len(monitor.get_results()), 1)
        self.assertEqual(monitor.get_results()[0]["process"], "bash")

    def test_network_monitor_finds_tool_name(self):
        monitor = NetworkMonitor(FakeSession())
        fake_processes = [
            FakeProcess(1, "curl"),
            FakeProcess(2, "firefox")
        ]

        with patch(
            "detection.behavior.monitors.network_monitor.psutil.process_iter",
            return_value=fake_processes
        ), patch(
            "detection.behavior.monitors.network_monitor.time.sleep"
        ):
            monitor.monitor_network_activity()

        self.assertEqual(len(monitor.get_results()), 1)
        self.assertEqual(monitor.get_results()[0]["tool"], "curl")

    def test_permission_monitor_finds_chmod(self):
        monitor = PermissionMonitor(FakeSession())
        fake_processes = [
            FakeProcess(1, "chmod"),
            FakeProcess(2, "firefox")
        ]

        with patch(
            "detection.behavior.monitors.permission_monitor.psutil.process_iter",
            return_value=fake_processes
        ), patch(
            "detection.behavior.monitors.permission_monitor.time.sleep"
        ):
            monitor.monitor_process_activity()

        self.assertEqual(len(monitor.get_results()), 1)
        self.assertEqual(monitor.get_results()[0]["tool"], "chmod")


if __name__ == "__main__":
    if "--live-keyboard" in sys.argv:
        run_live_keyboard_test()
    else:
        unittest.main()