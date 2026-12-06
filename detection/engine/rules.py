"""Explainable, conservative detection rules.

Every rule consumes only fields that the existing subsystems already
produce - Enumeration events (``device``, ``classification``, ``history``)
and Behavior reports (``keystroke_analysis``, ``network_activity``,
``permission_changes``, ``process_executions``).

Conservative interpretation constraints:

- a newly connected HID device is informational, not automatically suspicious;
- composite-device classification is informational, not suspicious;
- high WPM alone must not produce a high-risk verdict;
- interpreter process detection alone must not produce a high-risk verdict;
- curl/wget detection means a process *name* was observed - it does not
  prove an actual network connection;
- permission-tool detection does not prove a successful permission change;
- higher severity comes only from combinations of *independent* behavioural
  indicators; results always explain the observed evidence and never claim
  maliciousness with certainty.
"""

# Initial thresholds (60 WPM is the experimental baseline from README.md).
WPM_THRESHOLD = 60.0
NEAR_START_SECONDS = 10.0

# Ordered from least to most severe.
SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}


def evaluate_device_event(event):
    """Evaluate an Enumeration event (connect/disconnect).

    Returns ``{"severity": str, "indicators": [indicator, ...]}`` where each
    indicator is ``{"id", "category", "severity", "description",
    "evidence"}``.
    """
    indicators = []

    # Disconnect events carry no classification and produce no indicators.
    # A non-dict (malformed event) is treated as absent.
    classification = event.get("classification")
    if not isinstance(classification, dict):
        classification = {}
    device = event.get("device")
    if not isinstance(device, dict):
        device = {}

    if classification.get("is_hid"):
        indicators.append({
            "id": "new_hid_device",
            "category": "device",
            "severity": "info",
            "description": (
                "A new USB HID device was connected. "
                "A new HID device is not suspicious by itself."
            ),
            "evidence": {
                "device_path": device.get("device_path"),
                "vendor_id": device.get("vendor_id"),
                "product_id": device.get("product_id"),
                "is_hid": True,
            },
        })

    if classification.get("is_composite"):
        indicators.append({
            "id": "composite_device",
            "category": "device",
            "severity": "info",
            "description": (
                "The connected USB device is composite (more than one "
                "interface). A composite device is not suspicious by "
                "itself."
            ),
            "evidence": {
                "device_path": device.get("device_path"),
                "is_composite": True,
            },
        })

    return {"severity": _aggregate(indicators), "indicators": indicators}


def evaluate_behavior_report(report):
    """Evaluate a completed Behavior report from BehaviorManager.

    Returns ``{"severity": str, "indicators": [indicator, ...]}``.
    """
    indicators = []

    # --- keystroke analysis --------------------------------------------
    # A {"error": ...} report has no fields and simply matches nothing.
    keystrokes = report.get("keystroke_analysis") or {}
    wpm = keystrokes.get("estimated_wpm") or 0

    if keystrokes.get("sample_sufficient") and wpm >= WPM_THRESHOLD:
        indicators.append({
            "id": "high_typing_speed",
            "category": "keystroke",
            "severity": "medium",
            "description": (
                f"Typing speed was estimated at {wpm} WPM "
                f"(threshold {WPM_THRESHOLD:.0f}) from a sufficient sample. "
                "Fast typing alone is not proof of malicious activity."
            ),
            "evidence": {
                "estimated_wpm": wpm,
                "sample_sufficient": True,
            },
        })

    if keystrokes.get("regular_timing"):
        indicators.append({
            "id": "regular_key_timing",
            "category": "keystroke",
            "severity": "medium",
            "description": (
                "Key press intervals were unusually regular (a robotic "
                "pattern). Regular timing alone is not proof of malicious "
                "activity."
            ),
            "evidence": {"regular_timing": True},
        })

    if keystrokes.get("started_immediately"):
        indicators.append({
            "id": "typing_started_immediately",
            "category": "keystroke",
            "severity": "low",
            "description": (
                "Typing began within 3 seconds of the device being plugged "
                "in."
            ),
            "evidence": {"started_immediately": True},
        })

    # --- network activity ------------------------------------------------
    # A process *name* within 10 s of plug-in - never proof of a connection.
        # --- established TCP connections -----------------------------------
    for event in report.get("network_activity") or []:
        if event.get("signal") != "tcp_connection_established":
            continue

        indicators.append({
            "id": "tcp_connection_established",
            "category": "network",
            "severity": "low",
            "description": (
                "A new established TCP connection was observed during "
                "the behavior session."
            ),
            "evidence": {
                "pid": event.get("pid"),
                "local_address": event.get("local_address"),
                "local_port": event.get("local_port"),
                "remote_address": event.get("remote_address"),
                "remote_port": event.get("remote_port"),
                "seconds_after_plug": event.get("seconds_after_plug"),
            },
        })

    # --- process execution ----------------------------------------------
    # An interpreter name within 10 s - never proof a script ran.
    for event in report.get("process_executions") or []:
        if event.get("signal") != "interpreter_process_seen":
            continue
        seconds = event.get("seconds_after_plug")
        if seconds is None or seconds > NEAR_START_SECONDS:
            continue
        indicators.append({
            "id": "interpreter_near_plug",
            "category": "process",
            "severity": "low",
            "description": (
                f"An interpreter process ('{event.get('process')}') was "
                f"observed {seconds} seconds after plug-in. Observing an "
                "interpreter does not prove that a malicious script ran."
            ),
            "evidence": {
                "signal": event.get("signal"),
                "process": event.get("process"),
                "seconds_after_plug": seconds,
            },
        })

    # --- permission activity --------------------------------------------
    # Report permission-tool processes observed during the session.
    for event in report.get("permission_changes") or []:
        if event.get("signal") != "file_permissions_changed":
            continue

        indicators.append({
            "id": "file_permissions_changed",
            "category": "permission",
            "severity": "low",
            "description": (
                f"Permissions changed for '{event.get('file')}' during "
                "the session."
            ),
            "evidence": {
                "file": event.get("file"),
                "old_mode": event.get("old_mode"),
                "new_mode": event.get("new_mode"),
                "seconds_after_plug": event.get("seconds_after_plug"),
            },
        })

    return {"severity": _aggregate(indicators), "indicators": indicators}


def _aggregate(indicators):
    """Overall severity: the worst indicator level, with one exception.

    Several medium indicators raise the result to high only when they come
    from different categories (independent observations).  Two medium
    indicators from the same category - for example fast typing plus regular
    typing timing - are not independent and stay at medium.
    """
    if not indicators:
        return "info"

    levels = [indicator["severity"] for indicator in indicators]
    worst = max(levels, key=lambda level: SEVERITY_ORDER[level])

    if worst == "medium":
        medium_categories = {
            indicator["category"]
            for indicator in indicators
            if indicator["severity"] == "medium"
        }
        if len(medium_categories) >= 2:
            return "high"

    return worst