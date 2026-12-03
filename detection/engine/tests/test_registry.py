"""Unit tests for detection.engine.registry.

No hardware required: device paths are plain strings and connect events are
built by a local helper mirroring the real Enumeration event schema.
"""

import unittest

from detection.engine.registry import DeviceRegistry

USB_PATH = "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-2"
USB_PATH_OTHER_PORT = "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3"
EVDEV = "/dev/input/event5"
EVDEV_2 = "/dev/input/event6"
EVDEV_3 = "/dev/input/event7"


def connect_event(device_path=USB_PATH, is_hid=True, is_composite=False,
                  previously_seen=False, connection_count=1):
    """Build a device_connected event shaped like the real producer's output."""
    return {
        "event": "device_connected",
        "timestamp": "2026-12-02T10:00:00+00:00",
        "device": {
            "device_path": device_path,
            "vendor_id": "2341",
            "product_id": "8037",
            "manufacturer": "Arduino",
            "product": "Leonardo",
            "serial_number": None,
            "interfaces": [
                {"name": "1-2:1.0", "class": "03", "subclass": "01",
                 "protocol": "01", "type": "HID"}
            ],
        },
        "classification": {
            "device_types": ["HID"] if is_hid else ["Mass Storage"],
            "is_hid": is_hid,
            "is_storage": not is_hid,
            "is_composite": is_composite,
        },
        "history": {
            "previously_seen": previously_seen,
            "connection_count": connection_count,
            "first_seen": "2026-12-02T10:00:00+00:00",
        },
    }


class StoreAndReadTests(unittest.TestCase):

    def setUp(self):
        self.registry = DeviceRegistry()

    def test_add_device_stores_event(self):
        self.assertEqual(self.registry.add_device(connect_event()), [])
        self.assertIsNotNone(self.registry.get_device(USB_PATH))
        self.assertIn(USB_PATH, self.registry.connected_devices())

    def test_add_device_requires_device_path(self):
        self.assertEqual(self.registry.add_device({"event": "device_connected"}), [])
        self.assertEqual(self.registry.add_device({}), [])
        self.assertEqual(self.registry.add_device("not a dict"), [])
        self.assertEqual(self.registry.connected_devices(), {})

    def test_get_device_returns_copy_of_outer_dict(self):
        self.registry.add_device(connect_event())
        got = self.registry.get_device(USB_PATH)
        got["event"] = "tampered"
        self.assertEqual(self.registry.get_device(USB_PATH)["event"], "device_connected")

    def test_get_device_unknown_or_empty(self):
        self.assertIsNone(self.registry.get_device("/sys/devices/nope"))
        self.assertIsNone(self.registry.get_device(None))

    def test_read_methods_return_copies(self):
        self.registry.add_device(connect_event())
        self.registry.note_input(EVDEV, USB_PATH)

        devices = self.registry.connected_devices()
        nodes = self.registry.input_nodes()
        pending = self.registry.pending_inputs()
        sessions = self.registry.active_sessions()

        devices.clear()
        nodes.clear()
        pending.clear()
        sessions.clear()

        self.assertIn(USB_PATH, self.registry.connected_devices())
        self.assertIn(EVDEV, self.registry.input_nodes())
        self.assertEqual(self.registry.pending_inputs(), {})
        self.assertEqual(self.registry.active_sessions(), {})


class CorrelationOrderingTests(unittest.TestCase):
    """USB and input events may arrive in either order."""

    def setUp(self):
        self.registry = DeviceRegistry()

    def test_connect_before_input(self):
        self.assertEqual(self.registry.add_device(connect_event()), [])
        state, path = self.registry.note_input(EVDEV, USB_PATH)
        self.assertEqual((state, path), ("correlated", USB_PATH))
        self.assertEqual(self.registry.input_nodes(), {EVDEV: {"device_path": USB_PATH}})

    def test_input_before_connect(self):
        state, path = self.registry.note_input(EVDEV, USB_PATH)
        self.assertEqual((state, path), ("pending", None))
        self.assertEqual(self.registry.pending_inputs(), {EVDEV: USB_PATH})

        ready = self.registry.add_device(connect_event())
        self.assertEqual(ready, [EVDEV])
        self.assertEqual(self.registry.pending_inputs(), {})
        self.assertEqual(self.registry.input_nodes(), {EVDEV: {"device_path": USB_PATH}})

    def test_non_usb_input_is_not_tracked(self):
        state, path = self.registry.note_input(EVDEV, None)
        self.assertEqual((state, path), ("non_usb", None))
        self.assertEqual(self.registry.pending_inputs(), {})
        self.assertEqual(self.registry.input_nodes(), {})

    def test_duplicate_note_input(self):
        self.registry.add_device(connect_event())
        self.assertEqual(self.registry.note_input(EVDEV, USB_PATH)[0], "correlated")
        self.assertEqual(self.registry.note_input(EVDEV, USB_PATH)[0], "duplicate")
        # Duplicate while pending:
        self.registry.note_input(EVDEV_2, USB_PATH_OTHER_PORT)
        self.assertEqual(self.registry.note_input(EVDEV_2, USB_PATH_OTHER_PORT)[0], "duplicate")

    def test_non_hid_device_is_ignored(self):
        self.registry.add_device(connect_event(is_hid=False))
        state, _ = self.registry.note_input(EVDEV, USB_PATH)
        self.assertEqual(state, "ignored")
        self.assertEqual(self.registry.input_nodes(), {})

    def test_pending_dropped_when_device_is_not_hid(self):
        self.assertEqual(self.registry.note_input(EVDEV, USB_PATH)[0], "pending")
        ready = self.registry.add_device(connect_event(is_hid=False))
        self.assertEqual(ready, [])
        self.assertEqual(self.registry.pending_inputs(), {})
        self.assertEqual(self.registry.input_nodes(), {})

    def test_no_vid_pid_matching_across_ports(self):
        # Same VID:PID, different sysfs path -> must stay pending, not correlate.
        self.registry.add_device(connect_event(device_path=USB_PATH))
        state, _ = self.registry.note_input(EVDEV, USB_PATH_OTHER_PORT)
        self.assertEqual(state, "pending")
        self.assertEqual(self.registry.input_nodes(), {})

    def test_add_event_without_classification_does_not_correlate(self):
        event = connect_event()
        event.pop("classification")
        self.registry.add_device(event)
        self.assertEqual(self.registry.note_input(EVDEV, USB_PATH)[0], "ignored")


class DisconnectTests(unittest.TestCase):

    def setUp(self):
        self.registry = DeviceRegistry()
        self.registry.add_device(connect_event())
        self.registry.note_input(EVDEV, USB_PATH)                 # correlated
        self.registry.note_input(EVDEV_2, None)                   # non-USB
        self.registry.note_input(EVDEV_3, USB_PATH_OTHER_PORT)     # pending other device

    def test_remove_device_retires_correlated_nodes(self):
        retired = self.registry.remove_device(USB_PATH)
        self.assertEqual(retired, [EVDEV])
        self.assertIsNone(self.registry.get_device(USB_PATH))
        self.assertNotIn(EVDEV, self.registry.input_nodes())
        # Unrelated state untouched:
        self.assertEqual(self.registry.pending_inputs(), {EVDEV_3: USB_PATH_OTHER_PORT})

    def test_remove_device_clears_matching_pending(self):
        retired = self.registry.remove_device(USB_PATH_OTHER_PORT)
        self.assertEqual(retired, [])
        self.assertEqual(self.registry.pending_inputs(), {})

    def test_remove_unknown_device_is_noop(self):
        self.assertEqual(self.registry.remove_device("/sys/devices/nope"), [])

    def test_remove_without_path_is_safe(self):
        self.assertEqual(self.registry.remove_device(None), [])
        self.assertEqual(self.registry.remove_device(""), [])


class SessionRegistryTests(unittest.TestCase):

    def setUp(self):
        self.registry = DeviceRegistry()

    def test_duplicate_session_prevented(self):
        self.assertTrue(self.registry.mark_session_started(EVDEV, USB_PATH))
        self.assertFalse(self.registry.mark_session_started(EVDEV, USB_PATH))
        self.assertEqual(self.registry.active_sessions(), {EVDEV: USB_PATH})

    def test_session_finish_frees_slot(self):
        self.registry.mark_session_started(EVDEV, USB_PATH)
        self.registry.mark_session_finished(EVDEV)
        self.assertEqual(self.registry.active_sessions(), {})
        self.assertTrue(self.registry.mark_session_started(EVDEV, USB_PATH))

    def test_sessions_are_per_input_node(self):
        self.assertTrue(self.registry.mark_session_started(EVDEV, USB_PATH))
        self.assertTrue(self.registry.mark_session_started(EVDEV_2, USB_PATH))
        self.assertEqual(len(self.registry.active_sessions()), 2)

    def test_finish_unknown_session_is_noop(self):
        self.registry.mark_session_finished(EVDEV)  # must not raise
        self.assertEqual(self.registry.active_sessions(), {})

    def test_note_input_duplicate_while_session_active(self):
        self.registry.add_device(connect_event())
        self.registry.note_input(EVDEV, USB_PATH)
        self.registry.mark_session_started(EVDEV, USB_PATH)
        # Node retired by disconnect while session still winding down:
        self.registry.remove_device(USB_PATH)
        state, _ = self.registry.note_input(EVDEV, USB_PATH)
        self.assertEqual(state, "duplicate")


if __name__ == "__main__":
    unittest.main()
