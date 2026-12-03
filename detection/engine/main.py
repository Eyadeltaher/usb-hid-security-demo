"""Detection Engine entry point.

Responsibilities:

- Own the Unix socket consumer at ``/run/usb-security/enumerator.sock``,
  following the existing newline-delimited JSON protocol used by
  ``detection/enumeration/enumerator/event_publisher.py``.
- Pass received events to a dispatcher through a thread-safe queue so that
  blocking Behavior Analysis never runs inside the socket consumer.
- Discover new input devices and start Behavior Analysis sessions for input
  nodes that belong to a connected USB HID device.
- Evaluate rules and persist ``DetectionResult`` records.
- Shut down gracefully on SIGINT/SIGTERM.

Run from the repository root::

    python -m detection.engine.main
"""

import json
import os
import queue
import signal
import socket
import threading
from pathlib import Path

from detection.engine import correlation, registry, results, rules, sessions

SOCKET_PATH = "/run/usb-security/enumerator.sock"

# Behavior session window passed to BehaviorManager(session_minutes=...).
SESSION_MINUTES = 5

# Poll interval (seconds) used by socket accept / dispatcher / discovery loops.
POLL_SECONDS = 0.5


def consume_events(stop_event, event_queue):
    """Read newline-delimited JSON events from the Unix socket into *event_queue*.

    Follows the existing protocol of
    ``detection/enumeration/enumerator/event_publisher.py``: the publisher
    opens one AF_UNIX connection per event and sends a single JSON line, so
    this loop accepts a connection, reads until EOF, splits on ``\\n`` and
    enqueues each valid event.

    Blocking Behavior Analysis and rule evaluation must never run here: this
    loop only frames, parses and enqueues.  Runs in its own thread.

    Shutdown: the listening socket uses ``POLL_SECONDS`` accept timeouts so
    the loop can observe *stop_event*; the socket file is removed only if
    this process bound it (an active socket owned by another process is
    never deleted - the stale-socket probe mirrors ``event_consumer.py``).
    """
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bound = False

    try:
        Path(SOCKET_PATH).parent.mkdir(parents=True, exist_ok=True)

        # Stale-socket / single-instance check (cf. event_consumer.py).
        if os.path.exists(SOCKET_PATH):
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(SOCKET_PATH)
            except (ConnectionRefusedError, FileNotFoundError):
                # Stale file: nobody is listening.
                try:
                    os.remove(SOCKET_PATH)
                except OSError:
                    pass
            else:
                # A live process owns this socket path: never delete it.
                raise RuntimeError("Another Detection Engine is already running")
            finally:
                probe.close()

        server.bind(SOCKET_PATH)
        bound = True
        server.listen(10)
        server.settimeout(POLL_SECONDS)
        print(f"[+] Detection Engine listening on {SOCKET_PATH}")

        while not stop_event.is_set():
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            with connection:
                connection.settimeout(1.0)
                buffer = b""
                while True:
                    try:
                        data = connection.recv(4096)
                    except (socket.timeout, OSError):
                        break
                    if not data:
                        break

                    buffer += data

                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                            print(f"[!] Malformed event dropped: {error}")
                            continue
                        if not isinstance(event, dict):
                            print(f"[!] Dropped non-object event: {type(event).__name__}")
                            continue
                        event_queue.put(event)

    except OSError as error:
        print(f"[!] Socket consumer error: {error}")
    finally:
        server.close()
        if bound:
            try:
                if os.path.exists(SOCKET_PATH):
                    os.remove(SOCKET_PATH)
            except OSError:
                pass


def dispatcher_loop(stop_event, event_queue, registry, session_manager, writer):
    """Consume queued Enumeration events and update registry/session state.

    Runs in its own thread; the socket consumer stays non-blocking.
    """
    while not stop_event.is_set():
        try:
            event = event_queue.get(timeout=POLL_SECONDS)
        except queue.Empty:
            continue

        event_type = event.get("event")
        device = event.get("device")
        # A non-dict (malformed event) is treated as absent.
        if not isinstance(device, dict):
            device = {}
        device_path = device.get("device_path")

        if event_type == "device_connected":
            if not device_path:
                continue

            # The startup snapshot re-sends every device: only a genuinely
            # new one produces a detection result.
            already_known = registry.get_device(device_path) is not None
            ready = registry.add_device(event)

            for evdev_path in ready:
                session_manager.start_session(evdev_path, device_path)

            if not already_known:
                evaluated = rules.evaluate_device_event(event)
                result = results.build_result(
                    event_type,
                    evaluated["severity"],
                    evaluated["indicators"],
                    device=device,
                )
                writer.write(result)

        elif event_type == "device_disconnected":
            if not device_path:
                continue

            retired = registry.remove_device(device_path)
            for evdev_path in retired:
                session_manager.stop_session(evdev_path)

            # Disconnects are always recorded, even at severity "info".
            evaluated = rules.evaluate_device_event(event)
            result = results.build_result(
                event_type,
                evaluated["severity"],
                evaluated["indicators"],
                device=device,
            )
            writer.write(result)

        else:
            print(f"[!] Ignoring unknown event type: {event_type!r}")


def input_discovery_loop(stop_event, registry, session_manager):
    """Continuously discover new input devices via ``evdev.list_devices()``.

    Only input nodes correlating to a connected USB HID device may start a
    Behavior Analysis session; Bluetooth/virtual/built-in keyboards are
    ignored.
    """
    # Lazy import: the engine must stay importable without evdev.
    import evdev
    from evdev import ecodes

    # Same keyboard test as detection/behavior/tests/test_behavior.py.
    letter_keys = {
        getattr(ecodes, f"KEY_{letter}") for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    }
    seen = set()

    while not stop_event.is_set():
        try:
            current = set(evdev.list_devices())
        except OSError:
            stop_event.wait(POLL_SECONDS)
            continue

        failed = set()
        for evdev_path in current - seen:
            device = None
            try:
                device = evdev.InputDevice(evdev_path)
                key_codes = set(device.capabilities().get(ecodes.EV_KEY, []))
            except (OSError, evdev.EvdevError):
                # Unreadable this cycle (e.g. udev permission race): retry
                # next cycle instead of marking the node as seen.
                failed.add(evdev_path)
                continue
            finally:
                if device is not None:
                    device.close()

            # Need at least 10 letter keys to count as a keyboard.
            if len(key_codes.intersection(letter_keys)) < 10:
                continue

            resolved = correlation.resolve_usb_parent(evdev_path)
            state, device_path = registry.note_input(evdev_path, resolved)
            if state == "correlated" and device_path:
                session_manager.start_session(evdev_path, device_path)

        for evdev_path in seen - current:
            session_manager.stop_session(evdev_path)
            registry.remove_input(evdev_path)

        # Failed nodes stay out of ``seen`` so they are retried while they
        # remain listed.
        seen = current - failed
        stop_event.wait(POLL_SECONDS)


def make_behavior_report_handler(registry, writer):
    """Build the callback that evaluates and persists completed Behavior reports."""

    def handler(evdev_path, device_path, report):
        evaluated = rules.evaluate_behavior_report(report)
        device_event = registry.get_device(device_path) or {}
        result = results.build_result(
            "behavior_report",
            evaluated["severity"],
            evaluated["indicators"],
            device=device_event.get("device"),
            input_device=evdev_path,
            behavior=report,
        )
        # ResultWriter logs its own errors and never raises into the worker.
        writer.write(result)

    return handler


def backfill_registry(registry, jsonl_path=None):
    """Replay persisted Enumeration JSONL into the registry at startup."""
    if jsonl_path is None:
        jsonl_path = (
            Path(__file__).resolve().parent.parent
            / "enumeration"
            / "output"
            / "device_events.jsonl"
        )

    try:
        file = Path(jsonl_path).open("r", encoding="utf-8")
    except FileNotFoundError:
        return  # First run: no history to replay yet.
    except OSError as error:
        print(f"[!] Could not read Enumeration history: {error}")
        return

    with file:
        for line in file:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue  # Skip malformed lines.
            if not isinstance(event, dict):
                continue

            event_type = event.get("event")
            if event_type == "device_connected":
                # Return value ignored: sessions start in the live loops only.
                registry.add_device(event)
            elif event_type == "device_disconnected":
                device = event.get("device")
                # A non-dict (malformed event) is treated as absent.
                if not isinstance(device, dict):
                    device = {}
                device_path = device.get("device_path")
                if device_path:
                    registry.remove_device(device_path)


def main():
    """Wire components together, start threads and wait for shutdown."""
    stop_event = threading.Event()

    def request_shutdown(signum=None, frame=None):
        stop_event.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)

    device_registry = registry.DeviceRegistry()
    result_writer = results.ResultWriter()
    backfill_registry(device_registry)

    session_manager = sessions.SessionManager(
        on_report=make_behavior_report_handler(device_registry, result_writer),
        registry=device_registry,
        session_minutes=SESSION_MINUTES,
    )
    event_queue = queue.Queue()

    threads = [
        threading.Thread(
            target=consume_events, args=(stop_event, event_queue),
            name="event-consumer",
        ),
        threading.Thread(
            target=dispatcher_loop,
            args=(stop_event, event_queue, device_registry,
                  session_manager, result_writer),
            name="dispatcher",
        ),
        threading.Thread(
            target=input_discovery_loop,
            args=(stop_event, device_registry, session_manager),
            name="input-discovery",
        ),
    ]
    for thread in threads:
        thread.start()

    print("[+] Detection Engine started")

    try:
        while not stop_event.is_set():
            stop_event.wait(POLL_SECONDS)
    except KeyboardInterrupt:
        stop_event.set()

    # Orderly shutdown: stop the producers first, then the session workers.
    stop_event.set()
    for thread in threads:
        thread.join(timeout=3.0)

    session_manager.stop_all()
    session_manager.join_all()
    print("[+] Detection Engine stopped")


if __name__ == "__main__":
    main()
