"""Behavior Analysis session management for the Detection Engine.

One worker thread per input device:

- creates its own ``detection.behavior.behavior_manager.BehaviorManager``
  instance (one instance per session - instances must not be shared because
  they hold a single ``SessionTracker``);
- runs ``run_behavior_analysis(evdev_path)`` in that thread (the call blocks
  for the whole session window, so it must never run on the socket consumer
  thread);
- stores the manager reference so its public
  ``manager.session_tracker.end_session()`` can be called when the associated
  USB device disconnects;
- keeps an early stop request alive until the tracker has actually started:
  ``SessionTracker.end_session()`` is a no-op before
  ``run_behavior_analysis()`` starts the session, so without a retry a USB
  disconnect arriving right after the worker thread starts would be lost;
- delivers the completed report to the engine via the ``on_report`` callback;
- captures worker exceptions and prevents duplicate sessions.

``BehaviorManager`` is imported lazily inside the default factory so this
module stays importable (and unit-testable) on machines without evdev/psutil.
"""

import threading
import time


def _default_behavior_factory(session_minutes):
    """Create a real BehaviorManager (requires the Linux target stack)."""
    from detection.behavior.behavior_manager import BehaviorManager

    return BehaviorManager(session_minutes=session_minutes)


class SessionManager:
    """Start, stop and join Behavior Analysis sessions; one per input node."""

    def __init__(self, on_report=None, registry=None, behavior_factory=None, session_minutes=1):
        self._on_report = on_report or (lambda *args: None)
        self._registry = registry
        self._factory = behavior_factory or _default_behavior_factory
        self.session_minutes = session_minutes
        self._lock = threading.Lock()
        self._sessions = {}  # evdev_path -> {"manager", "thread", "device_path"}

    def start_session(self, evdev_path, device_path):
        """Start a session for *evdev_path*; False if duplicate/failed.

        Returns True once the worker thread has been started.
        """
        if not evdev_path or not device_path:
            return False

        with self._lock:
            if evdev_path in self._sessions:
                return False

            # The registry claim is the authoritative duplicate gate.
            if self._registry is not None:
                if not self._registry.mark_session_started(evdev_path, device_path):
                    return False

            # One BehaviorManager per session: instances share a SessionTracker.
            try:
                manager = self._factory(self.session_minutes)
            except Exception as exc:
                print(f"[!] Could not create BehaviorManager: {exc}")
                if self._registry is not None:
                    self._registry.mark_session_finished(evdev_path)
                return False

            session = {"manager": manager, "thread": None, "device_path": device_path}
            thread = threading.Thread(
                target=self._run, args=(evdev_path, session), daemon=True
            )
            session["thread"] = thread
            self._sessions[evdev_path] = session

            try:
                thread.start()
            except Exception as exc:
                print(f"[!] Could not start session worker: {exc}")
                self._sessions.pop(evdev_path, None)
                if self._registry is not None:
                    self._registry.mark_session_finished(evdev_path)
                return False

            return True

    def stop_session(self, evdev_path):
        """End a running session early via the public session_tracker API.

        The stop is also retried in the background until the worker
        finishes, so it cannot be lost if it arrives before
        ``run_behavior_analysis()`` starts the tracker.

        Returns False when no session exists for *evdev_path*.
        """
        with self._lock:
            session = self._sessions.get(evdev_path)
            if session is None:
                return False
        self._request_stop(evdev_path, session)
        return True

    def stop_all(self):
        """Request early end of every active session (shutdown path)."""
        with self._lock:
            sessions = list(self._sessions.items())
        for evdev_path, session in sessions:
            self._request_stop(evdev_path, session)

    def _request_stop(self, evdev_path, session):
        """End *session* now, and keep retrying until its worker exits."""
        session["manager"].session_tracker.end_session()
        threading.Thread(
            target=self._keep_stopping, args=(evdev_path, session), daemon=True
        ).start()

    def _keep_stopping(self, evdev_path, session):
        """Retry ``end_session()`` until this session's worker has finished.

        ``SessionTracker.end_session()`` does nothing until
        ``run_behavior_analysis()`` calls ``start_session()``, so a stop
        requested in that window must be repeated until it takes effect.
        Every retry is harmless: once the session has ended, further calls
        are no-ops.  The loop exits as soon as the worker removes its own
        session entry (checked by identity, so a later session for the same
        input device is never touched).
        """
        tracker = session["manager"].session_tracker
        while True:
            with self._lock:
                if self._sessions.get(evdev_path) is not session:
                    return
            tracker.end_session()
            time.sleep(0.01)

    def join_all(self, timeout=1.0):
        """Join worker threads for up to *timeout* seconds each."""
        with self._lock:
            threads = [
                session["thread"]
                for session in self._sessions.values()
                if session["thread"] is not None
            ]
        # Join outside the lock: workers need it to release their slots.
        for thread in threads:
            if thread.is_alive():
                thread.join(timeout)

    def active_sessions(self):
        """Return the set of evdev paths with a live session."""
        with self._lock:
            return set(self._sessions)

    def _run(self, evdev_path, session):
        """Worker body: run analysis, deliver the report, release slots."""
        try:
            report = session["manager"].run_behavior_analysis(evdev_path)
            if report is not None:
                self._on_report(evdev_path, session["device_path"], report)
        except Exception as exc:
            print(f"[!] Session worker error for {evdev_path}: {exc}")
        finally:
            # Drop our local entry first, then the registry slot: a new
            # session may only claim the registry slot after this worker has
            # removed its own entry, so nobody can pop someone else's entry.
            with self._lock:
                self._sessions.pop(evdev_path, None)
            if self._registry is not None:
                self._registry.mark_session_finished(evdev_path)
