"""Correlate Linux input (evdev) devices with their parent USB device.

Strategy: resolve ``/sys/class/input/eventX`` for an input node such as
``/dev/input/event5`` and walk up the sysfs parent directories until a
directory containing both ``idVendor`` and ``idProduct`` is found.  That
directory is the USB device node, and its string form is exactly the
``device.device_path`` value published by the Enumeration subsystem
(``usb_enumerator.enumerate_usb``), so it can be matched directly.

VID:PID alone is deliberately NOT used as the primary key: it is ambiguous
across identical serial-less devices.  Non-USB input devices (Bluetooth,
uinput/virtual, platform/PS2) have no such ancestor and resolve to None.
"""

import os
from pathlib import Path

# sysfs directory holding ``eventX`` symlinks on Linux.
SYSFS_INPUT_DIR = "/sys/class/input"


def resolve_usb_parent(evdev_path, sysfs_input_dir=SYSFS_INPUT_DIR):
    """Return the USB device sysfs path owning *evdev_path*, or None.

    *evdev_path* is an input node such as ``/dev/input/event5``; the matching
    sysfs entry is ``<sysfs_input_dir>/event5`` (a symlink on real systems,
    resolved here).  From that entry the parent chain is walked until a
    directory containing both ``idVendor`` and ``idProduct`` is found - the
    USB device directory whose string form equals Enumeration's
    ``device.device_path``.

    Returns None for empty/missing/invalid paths and for non-USB input
    devices, which have no such ancestor.  Filesystem errors (OSError,
    invalid paths) are treated as "no correlation" instead of raising.
    """
    if not evdev_path:
        return None

    event_name = os.path.basename(str(evdev_path))
    if not event_name:
        return None

    try:
        sys_node = Path(sysfs_input_dir) / event_name
        if not sys_node.exists():
            return None
        resolved = sys_node.resolve()
    except (OSError, ValueError):
        return None

    return _find_usb_ancestor(resolved)


def _find_usb_ancestor(start):
    """Walk *start* and its parents looking for idVendor+idProduct files."""
    for candidate in (start, *start.parents):
        try:
            if (candidate / "idVendor").is_file() and (candidate / "idProduct").is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def correlate_input_device(evdev_path, connected_device_paths, sysfs_input_dir=SYSFS_INPUT_DIR):
    """Match *evdev_path* against Enumeration ``device.device_path`` values.

    Public convenience helper: it currently has no production caller - the
    engine correlates input devices through ``registry.note_input`` (with
    ``resolve_usb_parent``) instead.

    Returns the matching device path on an exact sysfs-path match (never
    VID:PID alone), or None if the input node has no USB parent or its
    parent is not among *connected_device_paths*.
    """
    resolved = resolve_usb_parent(evdev_path, sysfs_input_dir=sysfs_input_dir)
    if resolved is None:
        return None

    try:
        connected = set(connected_device_paths or ())
    except TypeError:
        return None

    if resolved in connected:
        return resolved
    return None
