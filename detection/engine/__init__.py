"""USB HID Detection Engine package.

The Detection Engine sits between the two existing detection subsystems:

- Device Enumeration (``detection/enumeration/``) publishes structured JSON
  events over the Unix domain socket ``/run/usb-security/enumerator.sock``.
- Behavior Detection (``detection/behavior/``) analyses input-device
  behaviour for a bounded session window and returns a report dict.

This package consumes both sources, correlates input devices with their
parent USB devices, evaluates explainable rules, and writes structured
``DetectionResult`` records as JSON Lines for downstream consumers.
"""

__all__ = [
    "correlation",
    "main",
    "registry",
    "results",
    "rules",
    "sessions",
]
