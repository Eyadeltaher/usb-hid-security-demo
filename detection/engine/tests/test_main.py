"""Focused unit tests for detection.engine.main (Main Integration phase).

Uses fake queues, fake session managers, a fake ``evdev`` module,
temporary files and a temporary AF_UNIX socket: no Enumeration process,
real input device or hardware is touched.  The socket-consumer tests are
skipped explicitly where AF_UNIX sockets are unsupported.
"""

import json
import queue
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from detection.engine.main import (
    POLL_SECONDS,
    backfill_registry,
    consume_events,
    dispatcher_loop,
    input_discovery_loop,
    make_behavior_report_handler,
)
from detection.engine.registry import DeviceRegistry
from detection.engine.results import ResultWriter

LETTER_KEY_CODES = [100 + index for index in range(13)]  # KEY_A..KEY_M


# --- helpers ----------------------------------------------------------------

def wait_for(predicate, timeout=3.0):
    """Poll *predicate* until it is true or the timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def connect_event(device_path, is_hid=True, is_composite=False):
    """A minimal ``device_connected`` event like Enumeration publishes it."""
    return {
        "event": "device_connected",
        "timestamp": "2026-12-02T10:00:00+00:00",
        "device": {
            "device_path": device_path,
            "vendor_id": "1111",
            "product_id": "2222",
        },
        "classification": {"is_hid": is_hid, "is_composite": is_composite},
        "history": {"connection_count": 1},
    }


def disconnect_event(device_path):
    """A minimal ``device_disconnected`` event like Enumeration publishes it."""
    return {
        "event": "device_disconnected",
        "timestamp": "2026-12-02T10:05:00+00:00",
        "device": {"device_path": device_path},
    }


def behavior_report(evdev_path="/dev/input/event5"):
    """A completed BehaviorManager report with one low-severity finding."""
    return {
        "device_path": evdev_path,
        "session": {
            "connected_at": "2026-12-02T10:00:00+00:00",
            "duration_minutes": 5.0,
        },
        "keystroke_analysis": {
            "total_keys": 120,
            "estimated_wpm": 42.0,
            "sample_sufficient": True,
            "regular_timing": False,
            "started_immediately": True,
        },
        "network_activity": [],
        "permission_changes": [],
        "process_executions": [],
    }


def read_jsonl(path):
    """Read a JSONL file, ignoring a partially written trailing line."""
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:
            pass
    return records


class FakeSessionManager:
    """Records start/stop calls instead of running Behavior analysis."""

    def __init__(self):
        self.started = []
        self.stopped = []

    def start_session(self, evdev_path, device_path):
        self.started.append((evdev_path, device_path))
        return True

    def stop_session(self, evdev_path):
        self.stopped.append(evdev_path)
        return True


# --- socket consumer -----------------------------------------------------------

class ConsumeEventsTests(unittest.TestCase):
    """``consume_events()`` over a real temporary AF_UNIX socket.

    The client side plays the role of the Enumeration publisher (one
    connection per event, a single JSON line each).  No Enumeration
    process, USB hardware, evdev or root privileges are required, and the
    tests are skipped where AF_UNIX sockets cannot be bound.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test-sock-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.sock_path = self.tmp / "consumer.sock"
        self.queue = queue.Queue()
        self.stop = threading.Event()
        self.thread = None

        self._require_af_unix()

        patcher = patch("detection.engine.main.SOCKET_PATH", str(self.sock_path))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _require_af_unix(self):
        """Skip the test where AF_UNIX sockets cannot be created/bound."""
        if not hasattr(socket, "AF_UNIX"):
            self.skipTest("AF_UNIX sockets are unavailable on this platform")
        probe = self.tmp / "probe.sock"
        try:
            probe_socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe_socket.bind(str(probe))
            finally:
                probe_socket.close()
        except OSError as error:
            self.skipTest(f"AF_UNIX bind failed on this platform: {error}")

    def start_consumer(self):
        """Start ``consume_events()`` in a thread; wait until it is bound."""
        self.thread = threading.Thread(
            target=consume_events, args=(self.stop, self.queue),
            name="consumer-under-test",
        )
        self.thread.start()
        self.assertTrue(wait_for(lambda: self.sock_path.exists()))

    def connect_client(self):
        """Connect a client, retrying while the consumer binds/listens."""
        deadline = time.monotonic() + 3.0
        while True:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                client.connect(str(self.sock_path))
                return client
            except OSError:
                client.close()
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)

    def send(self, payload):
        """Send *payload* (str or bytes) on a fresh connection, then close."""
        data = payload.encode("utf-8") if isinstance(payload, str) else payload
        with self.connect_client() as client:
            client.sendall(data)

    def queued(self):
        """Drain and return everything currently in the queue."""
        items = []
        while True:
            try:
                items.append(self.queue.get_nowait())
            except queue.Empty:
                return items

    def tearDown(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=POLL_SECONDS + 2.0)
            self.assertFalse(self.thread.is_alive())

    # --- scenarios ----------------------------------------------------------

    def test_valid_event_is_parsed_and_queued(self):
        self.start_consumer()
        event = connect_event("/sys/usb/1-2")
        self.send(json.dumps(event) + "\n")

        self.assertTrue(wait_for(lambda: not self.queue.empty()))
        self.assertEqual(self.queued(), [event])
        self.assertTrue(self.thread.is_alive())

    def test_multiple_newline_separated_events_are_queued(self):
        self.start_consumer()
        first = connect_event("/sys/usb/1-2")
        second = disconnect_event("/sys/usb/1-2")
        third = connect_event("/sys/usb/1-3")
        # One connection carrying two lines, then a second connection (the
        # Enumeration publisher opens one connection per event).
        self.send(json.dumps(first) + "\n" + json.dumps(second) + "\n")
        self.send(json.dumps(third) + "\n")

        self.assertTrue(wait_for(lambda: self.queue.qsize() >= 3))
        self.assertEqual(self.queued(), [first, second, third])
        self.assertTrue(self.thread.is_alive())

    def test_malformed_json_lines_are_ignored(self):
        self.start_consumer()
        good = connect_event("/sys/usb/1-2")
        self.send("{ this is not json\n")
        self.send(b"\xff\xfe not utf-8 \n")
        self.send("also not json ]\n")
        self.send(json.dumps(good) + "\n")

        self.assertTrue(wait_for(lambda: not self.queue.empty()))
        self.assertEqual(self.queued(), [good])
        # The consumer survived every bad line and still accepts events.
        self.assertTrue(self.thread.is_alive())
        another = disconnect_event("/sys/usb/1-2")
        self.send(json.dumps(another) + "\n")
        self.assertTrue(wait_for(lambda: not self.queue.empty()))
        self.assertEqual(self.queued(), [another])

    def test_non_dictionary_json_values_are_ignored(self):
        self.start_consumer()
        for value in ("[1, 2, 3]", '"just a string"', "42", "null", "true"):
            self.send(value + "\n")
        event = connect_event("/sys/usb/1-2")
        self.send(json.dumps(event) + "\n")

        # The object is sent last: once it arrives, every earlier line has
        # already been processed and dropped.
        self.assertTrue(wait_for(lambda: not self.queue.empty()))
        self.assertEqual(self.queued(), [event])
        self.assertTrue(self.thread.is_alive())

    def test_stops_cleanly_when_stop_event_is_set(self):
        self.start_consumer()
        self.assertTrue(self.thread.is_alive())

        self.stop.set()
        self.thread.join(timeout=POLL_SECONDS + 2.0)

        self.assertFalse(self.thread.is_alive())

    def test_socket_file_removed_when_consumer_exits(self):
        self.start_consumer()
        self.assertTrue(self.sock_path.exists())

        self.stop.set()
        self.thread.join(timeout=POLL_SECONDS + 2.0)

        self.assertFalse(self.thread.is_alive())
        self.assertFalse(self.sock_path.exists())

    def test_survives_client_disconnect_and_recv_timeout(self):
        self.start_consumer()

        # A silent client: the 1.0 s connection recv timeout must return
        # the consumer to its accept loop.
        silent = self.connect_client()
        self.addCleanup(silent.close)

        # A client that disconnects mid-message: the partial line is
        # dropped and the consumer keeps running.
        partial = self.connect_client()
        partial.sendall(b'{"event": "device_conn')
        partial.close()

        # A later valid event must still be accepted.
        event = connect_event("/sys/usb/1-2")
        self.send(json.dumps(event) + "\n")

        self.assertTrue(wait_for(lambda: not self.queue.empty()))
        self.assertEqual(self.queued(), [event])
        self.assertTrue(self.thread.is_alive())


# --- make_behavior_report_handler -------------------------------------------

class BehaviorReportHandlerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test-main-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.registry = DeviceRegistry()
        self.writer = ResultWriter(self.tmp / "detection_results.jsonl")

    def test_handler_builds_and_writes_expected_result(self):
        self.registry.add_device(connect_event("/sys/bus/usb/devices/1-2"))
        handler = make_behavior_report_handler(self.registry, self.writer)

        handler("/dev/input/event5", "/sys/bus/usb/devices/1-2", behavior_report())

        records = read_jsonl(self.tmp / "detection_results.jsonl")
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["event_type"], "behavior_report")
        self.assertEqual(record["severity"], "low")
        self.assertEqual(record["input_device"], "/dev/input/event5")
        self.assertEqual(
            record["device"],
            {
                "device_path": "/sys/bus/usb/devices/1-2",
                "vendor_id": "1111",
                "product_id": "2222",
            },
        )
        indicator_ids = [indicator["id"] for indicator in record["indicators"]]
        self.assertIn("typing_started_immediately", indicator_ids)
        self.assertEqual(record["behavior_summary"]["total_keys"], 120)

    def test_handler_evaluates_every_permission_event(self):
        # The whole report reaches evaluate_behavior_report(), so every
        # permission event becomes its own indicator in the written record.
        self.registry.add_device(connect_event("/sys/bus/usb/devices/1-2"))
        handler = make_behavior_report_handler(self.registry, self.writer)

        report = behavior_report()
        report["permission_changes"] = [
            {"signal": "file_permissions_changed", "file": "/tmp/a",
             "old_mode": "0o644", "new_mode": "0o777",
             "seconds_after_plug": 3.0},
            {"signal": "file_permissions_changed", "file": "/tmp/b",
             "old_mode": "0o600", "new_mode": "0o644",
             "seconds_after_plug": 7.0},
        ]
        handler("/dev/input/event5", "/sys/bus/usb/devices/1-2", report)

        records = read_jsonl(self.tmp / "detection_results.jsonl")
        self.assertEqual(len(records), 1)
        permission_indicators = [
            indicator for indicator in records[0]["indicators"]
            if indicator["id"] == "file_permissions_changed"
        ]
        self.assertEqual(len(permission_indicators), 2)
        # Risky change (medium) plus typing_started_immediately (low):
        # a single medium category stays medium.
        self.assertEqual(records[0]["severity"], "medium")
        self.assertEqual(
            records[0]["behavior_summary"]["permission_events"], 2)

    def test_handler_does_not_crash_when_write_fails(self):
        # A file where a directory should be: write() returns False and the
        # handler must not raise, so the session worker keeps running.
        blocked = self.tmp / "blocked"
        blocked.write_text("not a directory", encoding="utf-8")
        handler = make_behavior_report_handler(
            self.registry, ResultWriter(blocked / "results.jsonl")
        )

        handler("/dev/input/event5", "/sys/bus/absent", behavior_report())


# --- backfill ---------------------------------------------------------------

class BackfillTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test-main-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.registry = DeviceRegistry()

    def test_backfill_processes_events_in_order(self):
        path = self.tmp / "device_events.jsonl"
        path.write_text(
            "\n".join([
                json.dumps(connect_event("/sys/usb/1-1")),        # A connected
                "{ this line is not json",                        # malformed: skipped
                json.dumps(disconnect_event("/sys/usb/1-3")),     # C not known yet: no-op
                json.dumps(connect_event("/sys/usb/1-3")),        # C after its disconnect
                json.dumps(connect_event("/sys/usb/1-2")),        # B connected
                "[1, 2, 3]",                                     # invalid: not an event
                json.dumps({"event": "device_disconnected", "device": {}}),  # no path
                json.dumps(disconnect_event("/sys/usb/1-1")),     # A removed last
                "",
            ]),
            encoding="utf-8",
        )

        backfill_registry(self.registry, jsonl_path=path)

        # Last valid event per device wins, original order preserved.
        self.assertIsNone(self.registry.get_device("/sys/usb/1-1"))
        self.assertIsNotNone(self.registry.get_device("/sys/usb/1-2"))
        self.assertIsNotNone(self.registry.get_device("/sys/usb/1-3"))
        # Backfill never starts behavior sessions.
        self.assertEqual(self.registry.active_sessions(), {})

    def test_backfill_skips_entirely_invalid_file(self):
        path = self.tmp / "junk.jsonl"
        path.write_text("not json\n{broken\n[1, 2]\n", encoding="utf-8")

        backfill_registry(self.registry, jsonl_path=path)

        self.assertEqual(self.registry.connected_devices(), {})

    def test_backfill_missing_file_is_harmless(self):
        backfill_registry(self.registry, jsonl_path=self.tmp / "does_not_exist.jsonl")

        self.assertEqual(self.registry.connected_devices(), {})

    def test_backfill_default_path_does_not_crash(self):
        # Default: detection/enumeration/output/device_events.jsonl.  It may
        # or may not exist yet; either way backfill must not raise.
        backfill_registry(self.registry)

    def test_backfill_treats_malformed_nested_device_as_absent(self):
        # Truthy non-dict device values used to raise AttributeError during
        # startup; they are treated as "no device_path" and skipped.
        path = self.tmp / "device_events.jsonl"
        path.write_text(
            "\n".join([
                json.dumps({"event": "device_connected", "device": "not-a-dict"}),
                json.dumps({"event": "device_disconnected", "device": ["/sys/x"]}),
            ]),
            encoding="utf-8",
        )

        backfill_registry(self.registry, jsonl_path=path)

        self.assertEqual(self.registry.connected_devices(), {})


# --- dispatcher ---------------------------------------------------------------

class DispatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test-main-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.registry = DeviceRegistry()
        self.writer = ResultWriter(self.tmp / "detection_results.jsonl")
        self.sessions = FakeSessionManager()
        self.queue = queue.Queue()
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=dispatcher_loop,
            args=(self.stop, self.queue, self.registry, self.sessions, self.writer),
            name="dispatcher-under-test",
        )
        self.thread.start()

    def tearDown(self):
        self.stop.set()
        self.thread.join(timeout=3.0)
        self.assertFalse(self.thread.is_alive())

    def records(self):
        return read_jsonl(self.tmp / "detection_results.jsonl")

    def test_connect_starts_pending_session_and_writes_result(self):
        # Keyboard already discovered, USB not plugged in yet (pending).
        self.registry.note_input("/dev/input/event5", "/sys/usb/1-2")
        self.queue.put(connect_event("/sys/usb/1-2"))

        self.assertTrue(wait_for(lambda: len(self.records()) == 1))
        self.assertEqual(
            self.sessions.started, [("/dev/input/event5", "/sys/usb/1-2")]
        )
        record = self.records()[0]
        self.assertEqual(record["event_type"], "device_connected")
        self.assertEqual(record["severity"], "info")
        self.assertEqual(record["device"]["vendor_id"], "1111")

    def test_duplicate_connect_does_not_write_again(self):
        self.queue.put(connect_event("/sys/usb/1-2"))
        self.queue.put(connect_event("/sys/usb/1-2"))   # snapshot repeat
        self.queue.put(disconnect_event("/sys/usb/1-2"))  # sync point

        self.assertTrue(wait_for(lambda: len(self.records()) == 2))
        event_types = [record["event_type"] for record in self.records()]
        self.assertEqual(
            event_types, ["device_connected", "device_disconnected"]
        )

    def test_disconnect_stops_retired_sessions_and_records_event(self):
        # Connected device with a correlated keyboard and a running session.
        self.registry.add_device(connect_event("/sys/usb/1-2"))
        self.registry.note_input("/dev/input/event5", "/sys/usb/1-2")
        self.registry.mark_session_started("/dev/input/event5", "/sys/usb/1-2")

        self.queue.put(disconnect_event("/sys/usb/1-2"))

        self.assertTrue(wait_for(lambda: len(self.records()) == 1))
        self.assertEqual(self.sessions.stopped, ["/dev/input/event5"])
        self.assertIsNone(self.registry.get_device("/sys/usb/1-2"))
        self.assertEqual(self.registry.input_nodes(), {})

        record = self.records()[0]
        self.assertEqual(record["event_type"], "device_disconnected")
        self.assertEqual(record["severity"], "info")
        self.assertEqual(record["indicators"], [])

    def test_unknown_event_does_not_crash_dispatcher(self):
        self.queue.put({"event": "something_new", "device": {"device_path": "/x"}})
        self.queue.put(connect_event("/sys/usb/2-1"))  # proves the loop survived

        self.assertTrue(wait_for(lambda: len(self.records()) == 1))
        self.assertTrue(self.thread.is_alive())
        self.assertEqual(self.records()[0]["event_type"], "device_connected")

    def test_malformed_nested_device_does_not_crash_dispatcher(self):
        # A truthy non-dict device has no device_path: its record is
        # skipped, but the dispatcher must survive and keep processing.
        self.queue.put({
            "event": "device_connected",
            "device": "not-a-device",
            "classification": {"is_hid": True},
        })
        self.queue.put(connect_event("/sys/usb/3-1"))  # proves the loop survived

        self.assertTrue(wait_for(lambda: len(self.records()) == 1))
        self.assertTrue(self.thread.is_alive())
        record = self.records()[0]
        self.assertEqual(record["event_type"], "device_connected")
        self.assertEqual(record["device"]["device_path"], "/sys/usb/3-1")

    def test_malformed_classification_does_not_crash_dispatcher(self):
        # A truthy non-dict classification is treated as absent: the record
        # is still written, at severity info with no indicators.
        self.queue.put({
            "event": "device_connected",
            "device": {"device_path": "/sys/usb/4-1",
                       "vendor_id": "1111", "product_id": "2222"},
            "classification": "HID",
        })

        self.assertTrue(wait_for(lambda: len(self.records()) == 1))
        self.assertTrue(self.thread.is_alive())
        record = self.records()[0]
        self.assertEqual(record["event_type"], "device_connected")
        self.assertEqual(record["severity"], "info")
        self.assertEqual(record["indicators"], [])


# --- input discovery -----------------------------------------------------------

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.registry = DeviceRegistry()
        self.registry.add_device(connect_event("/sys/usb/1-2"))  # HID connected
        self.sessions = FakeSessionManager()
        self.stop = threading.Event()
        self.thread = None

        # Mutable fake evdev state: paths and keymaps change while running.
        # fail_once: paths whose next InputDevice() open raises OSError.
        # cap_fail: paths whose capabilities() always raises OSError.
        # closed: records close() calls so tests can assert cleanup.
        self.state = {
            "paths": [],
            "keymap": {},
            "fail_once": set(),
            "cap_fail": set(),
            "closed": [],
        }
        self.resolve_map = {}
        self._install_fake_evdev()

    def tearDown(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=3.0)
            self.assertFalse(self.thread.is_alive())

    def _install_fake_evdev(self):
        module = types.ModuleType("evdev")

        class EvdevError(Exception):
            pass

        module.EvdevError = EvdevError
        module.list_devices = lambda: list(self.state["paths"])

        ecodes = types.ModuleType("ecodes")
        ecodes.EV_KEY = 1
        for index, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
            setattr(ecodes, f"KEY_{letter}", 100 + index)
        module.ecodes = ecodes

        state = self.state

        class InputDevice:
            def __init__(self, path):
                if path in state["fail_once"]:
                    state["fail_once"].discard(path)
                    raise OSError(f"{path} is temporarily unreadable")
                if path not in state["keymap"]:
                    raise OSError(f"{path} is gone")
                self._path = path

            def capabilities(self):
                if self._path in state["cap_fail"]:
                    raise OSError(f"{self._path} capabilities unreadable")
                return {1: list(state["keymap"][self._path])}

            def close(self):
                state["closed"].append(self._path)

        module.InputDevice = InputDevice

        previous = sys.modules.get("evdev")
        sys.modules["evdev"] = module

        def restore():
            if previous is None:
                sys.modules.pop("evdev", None)
            else:
                sys.modules["evdev"] = previous

        self.addCleanup(restore)

    def fake_resolve(self, evdev_path):
        return self.resolve_map.get(evdev_path)

    def run_discovery(self, predicate, extra_wait=0.0):
        """Run the loop under a patched resolver until *predicate* holds."""
        with patch(
            "detection.engine.correlation.resolve_usb_parent",
            new=self.fake_resolve,
        ):
            self.thread = threading.Thread(
                target=input_discovery_loop,
                args=(self.stop, self.registry, self.sessions),
                name="discovery-under-test",
            )
            self.thread.start()
            found = wait_for(predicate)
            if extra_wait:
                time.sleep(extra_wait)
            self.stop.set()
            self.thread.join(timeout=3.0)
        self.assertTrue(found)
        self.assertFalse(self.thread.is_alive())

    def test_starts_sessions_only_for_correlated_usb_keyboards(self):
        keyboard = "/dev/input/event5"
        mouse = "/dev/input/event6"
        bluetooth = "/dev/input/event7"
        self.state["paths"] = [keyboard, mouse, bluetooth]
        self.state["keymap"] = {
            keyboard: LETTER_KEY_CODES,   # real keyboard
            mouse: [1, 2, 3],             # no letter keys: not a keyboard
            bluetooth: LETTER_KEY_CODES,  # keyboard, but not USB
        }
        # The mouse would correlate if the keyboard filter broke; the
        # Bluetooth keyboard has no USB parent.
        self.resolve_map = {
            keyboard: "/sys/usb/1-2",
            mouse: "/sys/usb/1-2",
            bluetooth: None,
        }

        self.run_discovery(
            lambda: len(self.sessions.started) == 1,
            extra_wait=POLL_SECONDS * 2 + 0.1,  # several polling cycles
        )

        self.assertEqual(self.sessions.started, [(keyboard, "/sys/usb/1-2")])
        # Nodes are processed once, not on every polling cycle.
        self.assertEqual(len(self.sessions.started), 1)
        self.assertEqual(set(self.registry.input_nodes()), {keyboard})

    def test_disappearing_input_node_stops_session_and_clears_tracking(self):
        keyboard = "/dev/input/event5"
        self.state["paths"] = [keyboard]
        self.state["keymap"] = {keyboard: LETTER_KEY_CODES}
        self.resolve_map = {keyboard: "/sys/usb/1-2"}

        with patch(
            "detection.engine.correlation.resolve_usb_parent",
            new=self.fake_resolve,
        ):
            self.thread = threading.Thread(
                target=input_discovery_loop,
                args=(self.stop, self.registry, self.sessions),
                name="discovery-under-test",
            )
            self.thread.start()
            self.assertTrue(wait_for(lambda: len(self.sessions.started) == 1))

            # The keyboard disappears from the system.
            self.state["paths"] = []
            self.assertTrue(wait_for(
                lambda: self.sessions.stopped == [keyboard]
                and keyboard not in self.registry.input_nodes()
            ))
            self.stop.set()
            self.thread.join(timeout=3.0)

        self.assertFalse(self.thread.is_alive())
        # The USB device itself stays tracked.
        self.assertIsNotNone(self.registry.get_device("/sys/usb/1-2"))

    def test_failed_open_is_retried_next_cycle(self):
        keyboard = "/dev/input/event5"
        self.state["paths"] = [keyboard]
        self.state["keymap"] = {keyboard: LETTER_KEY_CODES}
        self.resolve_map = {keyboard: "/sys/usb/1-2"}
        # The first open attempt fails (udev permission race); the next
        # polling cycle succeeds.
        self.state["fail_once"].add(keyboard)

        self.run_discovery(lambda: len(self.sessions.started) == 1)

        # The failure really happened (it was consumed) and the retry worked.
        self.assertEqual(self.state["fail_once"], set())
        self.assertEqual(self.sessions.started, [(keyboard, "/sys/usb/1-2")])

    def test_device_is_closed_when_capabilities_raise(self):
        keyboard = "/dev/input/event5"
        self.state["paths"] = [keyboard]
        self.state["keymap"] = {keyboard: LETTER_KEY_CODES}
        self.resolve_map = {keyboard: "/sys/usb/1-2"}
        self.state["cap_fail"].add(keyboard)

        self.run_discovery(lambda: keyboard in self.state["closed"])

        # close() ran even though capabilities() raised.
        self.assertIn(keyboard, self.state["closed"])
        # The node was never successfully inspected: no session.
        self.assertEqual(self.sessions.started, [])


# --- registry.remove_input ------------------------------------------------------

class RemoveInputTests(unittest.TestCase):
    def test_remove_input_keeps_other_nodes_and_usb_device(self):
        registry = DeviceRegistry()
        registry.add_device(connect_event("/sys/usb/1-2"))
        registry.note_input("/dev/input/event5", "/sys/usb/1-2")  # correlated
        registry.note_input("/dev/input/event7", "/sys/usb/1-2")  # same USB device
        registry.note_input("/dev/input/event9", "/sys/usb/other")  # pending
        registry.mark_session_started("/dev/input/event5", "/sys/usb/1-2")

        registry.remove_input("/dev/input/event5")

        self.assertNotIn("/dev/input/event5", registry.input_nodes())
        # Other nodes are untouched, even on another USB device.
        self.assertIn("/dev/input/event7", registry.input_nodes())
        self.assertIn("/dev/input/event9", registry.pending_inputs())
        self.assertIsNotNone(registry.get_device("/sys/usb/1-2"))
        # Session bookkeeping belongs to SessionManager and stays untouched.
        self.assertIn("/dev/input/event5", registry.active_sessions())

        # A node's own pending entry is dropped when that node disappears.
        registry.remove_input("/dev/input/event9")
        self.assertNotIn("/dev/input/event9", registry.pending_inputs())

    def test_remove_input_ignores_empty_path(self):
        registry = DeviceRegistry()
        registry.remove_input(None)
        registry.remove_input("")

        self.assertEqual(registry.input_nodes(), {})
        self.assertEqual(registry.pending_inputs(), {})


# --- shutdown ------------------------------------------------------------------

class ShutdownTests(unittest.TestCase):
    def test_dispatcher_stops_promptly_on_stop_signal(self):
        tmp = Path(tempfile.mkdtemp(prefix="test-main-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        stop = threading.Event()
        thread = threading.Thread(
            target=dispatcher_loop,
            args=(
                stop,
                queue.Queue(),
                DeviceRegistry(),
                FakeSessionManager(),
                ResultWriter(tmp / "results.jsonl"),
            ),
        )
        thread.start()

        stop.set()
        thread.join(timeout=POLL_SECONDS + 1.0)

        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
