"""Thread-safe device/session state for the Detection Engine.

Registry state:

- connected USB devices, keyed by their ``device.device_path`` (the sysfs
  path published by ``detection/enumeration/enumerator/usb_enumerator.py``);
- correlated input devices (``/dev/input/eventN`` -> USB ``device_path``);
- pending correlations, for when USB and input events arrive in different
  orders;
- active Behavior Analysis sessions.

All mutating methods are guarded by a ``threading.Lock``: the registry is
shared by the socket dispatcher thread, the input-discovery thread and
session worker threads.  Read methods return shallow copies so callers
cannot mutate the internal dictionaries (nested values are shared
read-only).

Correlation is exact ``device_path`` matching only - never VID:PID alone.
"""

import threading


def _hid_ok(event):
    """True if *event* is a device_connected payload for a USB HID device.

    Input nodes are only ever tracked (and only ever eligible for Behavior
    Analysis) when their parent device is classified as HID.
    """
    if not isinstance(event, dict):
        return False
    device = event.get("device")
    classification = event.get("classification")
    if not isinstance(device, dict) or not isinstance(classification, dict):
        return False
    return bool(device.get("device_path")) and bool(classification.get("is_hid"))


class DeviceRegistry:
    """Hugs USB device state, input-node correlation and session bookkeeping."""

    def __init__(self):
        self._lock = threading.Lock()
        self._usb_devices = {}       # device_path -> device_connected event
        self._input_nodes = {}       # evdev_path -> {"device_path": ...}
        self._pending_input = {}     # evdev_path -> resolved USB path (event not seen yet)
        self._active_sessions = {}   # evdev_path -> device_path

    # --- enumeration side -------------------------------------------------

    def add_device(self, event):
        """Record a ``device_connected`` event.

        Returns the evdev paths from ``_pending_input`` that now match this
        device and are ready for session start (only when the device is
        classified as HID).
        """
        device = event.get("device") if isinstance(event, dict) else None
        device_path = device.get("device_path") if isinstance(device, dict) else None
        if not device_path:
            return []
        device_path = str(device_path)

        with self._lock:
            self._usb_devices[device_path] = event

            ready = []
            hid = _hid_ok(event)
            for evdev_path in list(self._pending_input):
                if self._pending_input[evdev_path] != device_path:
                    continue
                del self._pending_input[evdev_path]
                if not hid:
                    # Never analyse input belonging to a non-HID device.
                    continue
                self._input_nodes[evdev_path] = {"device_path": device_path}
                ready.append(evdev_path)
            return ready

    def remove_device(self, device_path):
        """Record a ``device_disconnected`` event.

        Removes the device, retires its correlated input nodes and clears
        matching pending entries.  Returns the retired evdev paths whose
        sessions should be stopped (the session worker releases its own
        ``_active_sessions`` slot when it exits).
        """
        if not device_path:
            return []
        device_path = str(device_path)

        with self._lock:
            self._usb_devices.pop(device_path, None)

            retired = [
                evdev_path
                for evdev_path, info in self._input_nodes.items()
                if info["device_path"] == device_path
            ]
            for evdev_path in retired:
                del self._input_nodes[evdev_path]

            for evdev_path in list(self._pending_input):
                if self._pending_input[evdev_path] == device_path:
                    del self._pending_input[evdev_path]

            return retired

    # --- input discovery side ---------------------------------------------

    def note_input(self, evdev_path, resolved_path):
        """Register a newly discovered input node.

        *resolved_path* is the result of ``correlation.resolve_usb_parent``
        (None for non-USB input devices).

        Returns ``(state, device_path)`` with state one of:

        - ``duplicate``  - node already tracked or a session is still active;
        - ``non_usb``    - no USB parent found (Bluetooth/virtual/built-in);
        - ``ignored``    - parent USB device exists but is not HID;
        - ``pending``    - USB connect event not received yet; will be
          matched later by :meth:`add_device`;
        - ``correlated`` - matched to a connected USB HID device.
        """
        if resolved_path:
            resolved_path = str(resolved_path)

        with self._lock:
            if (
                evdev_path in self._input_nodes
                or evdev_path in self._pending_input
                or evdev_path in self._active_sessions
            ):
                return ("duplicate", None)

            if not resolved_path:
                return ("non_usb", None)

            event = self._usb_devices.get(resolved_path)
            if event is None:
                self._pending_input[evdev_path] = resolved_path
                return ("pending", None)

            if not _hid_ok(event):
                return ("ignored", None)

            self._input_nodes[evdev_path] = {"device_path": resolved_path}
            return ("correlated", resolved_path)

    def remove_input(self, evdev_path):
        """Forget an input node that disappeared; its USB device stays.

        Only the input tracking of this single node is dropped (tracked and
        pending).  The USB device, other input nodes of the same device and
        active-session bookkeeping are untouched - SessionManager owns
        sessions.
        """
        if not evdev_path:
            return
        with self._lock:
            self._input_nodes.pop(evdev_path, None)
            self._pending_input.pop(evdev_path, None)

    # --- session bookkeeping ----------------------------------------------

    def mark_session_started(self, evdev_path, device_path):
        """Atomically claim a session slot; False if one is already active."""
        with self._lock:
            if evdev_path in self._active_sessions:
                return False
            self._active_sessions[evdev_path] = device_path
            return True

    def mark_session_finished(self, evdev_path):
        """Release a session slot when its worker thread finishes."""
        with self._lock:
            self._active_sessions.pop(evdev_path, None)

    # --- read helpers ------------------------------------------------------

    def get_device(self, device_path):
        """Return a shallow copy of the stored connect event, or None."""
        if not device_path:
            return None
        with self._lock:
            event = self._usb_devices.get(str(device_path))
            return dict(event) if isinstance(event, dict) else event

    def connected_devices(self):
        """Return a shallow copy of {device_path: connect_event}."""
        with self._lock:
            return dict(self._usb_devices)

    def input_nodes(self):
        """Return a shallow copy of {evdev_path: {"device_path": ...}}."""
        with self._lock:
            return dict(self._input_nodes)

    def pending_inputs(self):
        """Return a shallow copy of {evdev_path: resolved_usb_path}."""
        with self._lock:
            return dict(self._pending_input)

    def active_sessions(self):
        """Return a shallow copy of {evdev_path: device_path} for running sessions."""
        with self._lock:
            return dict(self._active_sessions)
