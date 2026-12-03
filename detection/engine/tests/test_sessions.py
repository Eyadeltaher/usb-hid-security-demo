"""Focused unit tests for detection.engine.sessions.SessionManager.

A fake BehaviorManager factory is injected everywhere, so these tests never
import evdev/psutil and need no real USB hardware.
"""

import threading
import time
import unittest

from detection.engine.registry import DeviceRegistry
from detection.engine.sessions import SessionManager


def wait_for(predicate, timeout=2.0):
    """Poll *predicate* until true or *timeout* seconds; return its value."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class FakeSessionTracker:
    """Mimics detection.behavior.session_tracker.SessionTracker semantics."""

    def __init__(self):
        self.started = threading.Event()
        self.ended = threading.Event()

    def start_session(self):
        self.started.set()

    def end_session(self):
        # Like the real tracker: ending before starting is a no-op.
        if self.started.is_set():
            self.ended.set()

    def is_active(self):
        return self.started.is_set() and not self.ended.is_set()


class FakeBehaviorManager:
    """Mimics BehaviorManager.run_behavior_analysis blocking behaviour.

    ``hold_before_start=True`` makes ``run_behavior_analysis()`` block
    *before* it starts the tracker, which is exactly the window in which a
    ``SessionTracker.end_session()`` call is a no-op (the early-stop race).
    ``entered`` is set as soon as the worker is inside that window.
    """

    def __init__(self, window_seconds=0.3, error=None, hold_before_start=False):
        self.session_tracker = FakeSessionTracker()
        self.window_seconds = window_seconds
        self.error = error
        self.entered = threading.Event()
        self.release = threading.Event()
        if not hold_before_start:
            self.release.set()

    def run_behavior_analysis(self, device_path):
        self.entered.set()
        self.release.wait(timeout=5)  # gate controlled by the test
        self.session_tracker.start_session()
        if self.error is not None:
            raise self.error
        deadline = time.monotonic() + self.window_seconds
        while self.session_tracker.is_active() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.session_tracker.end_session()
        return {
            "device_path": device_path,
            "session": {"window_minutes": 5},
            "keystroke_analysis": {},
        }


class ReportCollector:
    """Thread-safe on_report callback recording (evdev, device, report)."""

    def __init__(self, fail=False):
        self._lock = threading.Lock()
        self.reports = []
        self.fail = fail

    def __call__(self, evdev_path, device_path, report):
        if self.fail:
            raise RuntimeError("on_report failed")
        with self._lock:
            self.reports.append((evdev_path, device_path, report))

    def evdev_paths(self):
        with self._lock:
            return [evdev for evdev, _device, _report in self.reports]


class SessionManagerTests(unittest.TestCase):

    def setUp(self):
        self.registry = DeviceRegistry()
        self.collector = ReportCollector()
        self.created = []  # (session_minutes, FakeBehaviorManager)

    def make_factory(self, window_seconds=0.3, error=None,
                     hold_before_start=False):
        """Build a fake factory that records every created manager."""

        def factory(session_minutes):
            manager = FakeBehaviorManager(
                window_seconds=window_seconds,
                error=error,
                hold_before_start=hold_before_start,
            )
            self.created.append((session_minutes, manager))
            return manager

        return factory

    def make_manager(self, window_seconds=0.3, error=None, registry="default",
                     session_minutes=5, on_report=None,
                     hold_before_start=False):
        if registry == "default":
            registry = self.registry
        return SessionManager(
            on_report=self.collector if on_report is None else on_report,
            registry=registry,
            behavior_factory=self.make_factory(
                window_seconds=window_seconds,
                error=error,
                hold_before_start=hold_before_start,
            ),
            session_minutes=session_minutes,
        )

    # --- start / report delivery ------------------------------------------

    def test_start_delivers_report_and_releases_slots(self):
        sm = self.make_manager(window_seconds=0.3)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertTrue(wait_for(lambda: len(self.collector.reports) == 1))

        evdev, device, report = self.collector.reports[0]
        self.assertEqual(evdev, "/dev/input/event5")
        self.assertEqual(device, "/sys/devices/usb1/1-2")
        self.assertEqual(report["device_path"], "/dev/input/event5")

        self.assertTrue(wait_for(lambda: sm.active_sessions() == set()))
        self.assertEqual(self.registry.active_sessions(), {})

    def test_start_passes_session_minutes_to_factory(self):
        sm = self.make_manager(window_seconds=0.3, session_minutes=7)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertTrue(wait_for(lambda: len(self.created) == 1))
        self.assertEqual(self.created[0][0], 7)
        sm.stop_session("/dev/input/event5")
        sm.join_all(timeout=5)

    def test_start_rejects_empty_paths(self):
        sm = self.make_manager()
        self.assertFalse(sm.start_session("", "/sys/devices/usb1/1-2"))
        self.assertFalse(sm.start_session("/dev/input/event5", ""))
        self.assertEqual(self.created, [])

    def test_active_sessions_returns_set(self):
        sm = self.make_manager()
        self.assertIsInstance(sm.active_sessions(), set)
        self.assertEqual(sm.active_sessions(), set())

    # --- duplicate prevention ---------------------------------------------

    def test_duplicate_start_same_evdev_rejected(self):
        sm = self.make_manager(window_seconds=0.3)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertFalse(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertEqual(len(self.created), 1)  # factory called once
        self.assertTrue(wait_for(lambda: len(self.collector.reports) == 1))

    def test_registry_claim_blocks_start(self):
        # A session slot claimed elsewhere (e.g. another SessionManager).
        self.registry.mark_session_started(
            "/dev/input/event5", "/sys/devices/usb1/1-2"
        )
        sm = self.make_manager()
        self.assertFalse(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertEqual(self.created, [])  # factory never called

    def test_local_duplicate_check_without_registry(self):
        sm = self.make_manager(window_seconds=5, registry=None)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertFalse(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        sm.stop_session("/dev/input/event5")
        sm.join_all(timeout=5)

    def test_concurrent_start_same_evdev_only_one_wins(self):
        sm = self.make_manager(window_seconds=5)
        barrier = threading.Barrier(2)
        results = []

        def try_start():
            barrier.wait()
            results.append(
                sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
            )

        threads = [threading.Thread(target=try_start) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)

        self.assertEqual(sorted(results), [False, True])
        sm.stop_session("/dev/input/event5")
        sm.join_all(timeout=5)

    # --- stopping ----------------------------------------------------------

    def test_stop_session_ends_early(self):
        sm = self.make_manager(window_seconds=30)  # long window: must stop
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        # Stop only after the worker has started the tracker (the real
        # end_session() is a no-op before start_session()).
        self.assertTrue(
            wait_for(lambda: self.created[0][1].session_tracker.started.is_set())
        )
        self.assertTrue(sm.stop_session("/dev/input/event5"))

        self.assertTrue(wait_for(lambda: len(self.collector.reports) == 1))
        self.assertTrue(wait_for(lambda: sm.active_sessions() == set()))
        self.assertEqual(self.registry.active_sessions(), {})

    def test_stop_unknown_session_returns_false(self):
        sm = self.make_manager()
        self.assertFalse(sm.stop_session("/dev/input/event99"))

    def test_early_stop_before_tracker_starts_is_not_lost(self):
        # Long window: if the stop request were lost, the report would only
        # arrive after 30 seconds and every wait below would time out.
        sm = self.make_manager(window_seconds=30, hold_before_start=True)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        manager = self.created[0][1]  # created synchronously in start_session

        # The worker is inside run_behavior_analysis() but the tracker has
        # NOT started yet: exactly the race window.
        self.assertTrue(manager.entered.wait(timeout=2))
        self.assertFalse(manager.session_tracker.started.is_set())

        # Stop now: SessionTracker.end_session() is a no-op in this window,
        # so without a persistent retry this request would be lost.
        self.assertTrue(sm.stop_session("/dev/input/event5"))
        self.assertFalse(manager.session_tracker.ended.is_set())

        # Let the tracker start; the pending stop must end it right away.
        manager.release.set()
        self.assertTrue(
            wait_for(lambda: manager.session_tracker.started.is_set())
        )
        self.assertTrue(
            wait_for(lambda: manager.session_tracker.ended.is_set())
        )
        self.assertTrue(wait_for(lambda: len(self.collector.reports) == 1))
        self.assertEqual(sm.active_sessions(), set())
        self.assertEqual(self.registry.active_sessions(), {})

    def test_stop_all_and_join_all_two_sessions(self):
        sm = self.make_manager(window_seconds=30, session_minutes=7)
        self.assertTrue(
            sm.start_session("/dev/input/event3", "/sys/devices/usb1/1-2")
        )
        self.assertTrue(
            sm.start_session("/dev/input/event7", "/sys/devices/usb1/1-2.1")
        )
        self.assertEqual(len(self.created), 2)
        # One BehaviorManager instance per session (never shared).
        self.assertIsNot(self.created[0][1], self.created[1][1])
        self.assertTrue(
            wait_for(
                lambda: all(
                    manager.session_tracker.started.is_set()
                    for _minutes, manager in self.created
                )
            )
        )

        sm.stop_all()
        sm.join_all(timeout=5)

        self.assertEqual(
            sorted(self.collector.evdev_paths()),
            ["/dev/input/event3", "/dev/input/event7"],
        )
        self.assertEqual(sm.active_sessions(), set())
        self.assertEqual(self.registry.active_sessions(), {})

    def test_join_all_after_natural_completion(self):
        sm = self.make_manager(window_seconds=0.2)
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        sm.join_all(timeout=5)
        # Delivery happens before the worker releases its slots, so a
        # finished join means the report was handed over.
        self.assertEqual(len(self.collector.reports), 1)
        self.assertEqual(sm.active_sessions(), set())
        self.assertEqual(self.registry.active_sessions(), {})

    # --- failure handling --------------------------------------------------

    def test_worker_exception_releases_slots_and_skips_report(self):
        sm = self.make_manager(error=RuntimeError("analysis boom"))
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertTrue(wait_for(lambda: sm.active_sessions() == set()))
        self.assertEqual(self.registry.active_sessions(), {})
        self.assertEqual(self.collector.reports, [])

    def test_factory_failure_returns_false_and_releases_registry_slot(self):
        def bad_factory(session_minutes):
            raise ImportError("evdev not available")

        sm = SessionManager(
            on_report=self.collector,
            registry=self.registry,
            behavior_factory=bad_factory,
        )
        self.assertFalse(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertEqual(sm.active_sessions(), set())
        self.assertEqual(self.registry.active_sessions(), {})

    def test_on_report_failure_still_releases_slots(self):
        sm = self.make_manager(on_report=ReportCollector(fail=True))
        self.assertTrue(
            sm.start_session("/dev/input/event5", "/sys/devices/usb1/1-2")
        )
        self.assertTrue(wait_for(lambda: sm.active_sessions() == set()))
        self.assertEqual(self.registry.active_sessions(), {})


if __name__ == "__main__":
    unittest.main()
