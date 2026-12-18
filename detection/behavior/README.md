
# Behavior Analysis

## Purpose

The Behavior Analysis package observes keyboard input and selected process
activity during a short session. It collects measurements and process-name
observations, then returns them in a Python dictionary.

It does not block processes, prevent file changes, or prove that observed
activity was malicious.

## Package contents

| File | Responsibility |
|---|---|
| `session_tracker.py` | Tracks session start, end, duration, and active state. |
| `behavior_manager.py` | Starts the session monitors and keystroke analyzer, waits for them to finish, and collects their results. |
| `analyzers/keystroke_analysis.py` | Reads key events from a Linux `evdev` device and calculates typing statistics. |
| `monitors/network_monitor.py` | Looks for selected network-tool process names. |
| `monitors/permission_monitor.py` | Looks for configured permission-related process names and records a target path when found. |
| `monitors/process_monitor.py` | Looks for selected shell and interpreter process names. |
| `listeners/usb_listener.py` | Standalone listener that checks for a newly appearing keyboard and runs Behavior Analysis for it. |

## Session duration and lifecycle

A session runs for **up to 1 minute by default**. The duration can be set when
creating a `BehaviorManager`:

```python
manager = BehaviorManager(session_minutes=1)
report = manager.run_behavior_analysis(device_path)
```

`SessionTracker` measures elapsed time using a monotonic clock. Its session
summary contains:

| Field | Meaning |
|---|---|
| `connected_at` | Session start time in local time, formatted as `YYYY-MM-DD HH:MM:SS`. |
| `window_minutes` | Configured maximum session duration. |
| `duration_minutes` | Actual elapsed session duration, rounded to two decimal places. |

Calling `session_tracker.end_session()` ends the session early. If it is not
called, the tracker considers the session active until the configured window
expires.

## Running Behavior Analysis

`BehaviorManager.run_behavior_analysis(device_path)` performs these steps:

1. Starts the session tracker.
2. Creates the permission, process, and network monitors, plus a
   `KeystrokeAnalyzer`.
3. Starts one thread for each monitor or analyzer.
4. Waits while the session is active.
5. Ends the session and waits for the worker threads to finish.
6. Returns a report containing the session summary and each worker's results.

The report has this structure:

```text
{
  "device_path": <input device path>,
  "session": {
    "connected_at": <session start time>,
    "window_minutes": <configured maximum>,
    "duration_minutes": <actual duration>
  },
  "keystroke_analysis": <statistics> | {"error": <message>},
  "network_activity": [<process observations>],
  "permission_changes": [<permission-tool observations>],
  "process_executions": [<shell/interpreter observations>]
}
```

The `permission_changes` key is retained for compatibility. Its entries
currently describe observed processes; they do not confirm that a file's
permissions actually changed.

## Keystroke analysis

`KeystrokeAnalyzer` reads events from the supplied Linux `evdev` input device.
It records key-down events (`EV_KEY` with a value of `1`) while the session is
active. It does not save the typed text. It uses key codes and event timing to
calculate statistics.

| Field | Meaning |
|---|---|
| `total_keys` | Number of recorded key-down events. |
| `estimated_wpm` | Estimated words per minute. Character-key count is divided by five to estimate words, then divided by the time between the first and last key events. |
| `sample_sufficient` | `true` when at least 20 character keys were recorded. |
| `regular_timing` | `true` when there are at least 11 key events and the interval spread among the first 15 events is less than 0.02 seconds. |
| `started_immediately` | `true` when the first key event occurs within 3 seconds of session start. |
| `modifier_key_seen` | Whether Ctrl, Alt, or Meta was pressed. |
| `edit_key_seen` | Whether Backspace or Delete was pressed. |

Character keys used in the WPM calculation include A–Z, 0–9, and Space.
If the input device cannot be opened or read, the analyzer returns an `error`
field instead of the normal statistics.

## Network-tool process monitoring

`NetworkMonitor` checks running processes approximately every 0.1 seconds.
It examines each process ID once and records a process if its name is one of:

```text
curl, wget, ngrok, nc, scp, ftp
```

An observation looks like:

```json
{
  "signal": "network_tool_process_seen",
  "seconds_after_plug": 3.42,
  "tool": "curl"
}
```

This is a process-name observation only. The monitor does not inspect network
connections or traffic, and seeing a listed process does not prove that it
sent or received data.

## Shell and interpreter process monitoring

`ProcessMonitor` checks running processes approximately every 0.1 seconds.
It examines each process ID once and records these process names:

```text
bash, sh, zsh, dash, python, python3, perl, ruby, php
```

An observation looks like:

```json
{
  "signal": "interpreter_process_seen",
  "seconds_after_plug": 2.10,
  "process": "bash"
}
```

Seeing a shell or interpreter does not prove that a script ran or that its
activity was harmful.

## Permission-related process monitoring

`PermissionMonitor` checks running processes approximately every 0.1 seconds
and examines each process ID once. It considers a process when its name is in
`PERMISSION_COMMANDS`. The current list is:

```text
chmod, chown, chgrp, setfacl, getfacl, umask, sudo, su, pkexec
```

For a matching process, the monitor takes the final command-line argument as
the target path. It records an observation only when that path resolves
inside the `detection/behavior/` directory.

An observation looks like:

```json
{
  "signal": "permission_tool_process_seen",
  "seconds_after_plug": 4.12,
  "tool": "chmod",
  "file": "example.py"
}
```

This reports that a matching process was observed; it does **not** check the
file's old or new permission modes, verify that the command succeeded, or
prove that permissions changed. Some listed programs, such as `getfacl`,
inspect permissions rather than change them. Short-lived processes may also
be missed between polling checks. For commands with multiple target files,
only the final command-line argument is recorded.

## Standalone USB listener

`USBListener` is a standalone alternative for running Behavior Analysis. It
checks `evdev` for newly appearing input devices. When a new device has
"keyboard" in its name, it runs `BehaviorManager` for that device, prints the
resulting report, and returns it.

The listener is separate from the monitors: the monitors collect session
activity, while the listener finds a newly appearing keyboard to analyze.

## Interpreting results

The report contains observations and measurements, not proof of malicious
activity:

- Keystroke statistics describe key-event counts and timing, not typed text.
- A network-tool process name does not prove a network connection.
- A shell or interpreter process name does not prove a script ran.
- A permission-related process name does not prove that file permissions
  changed.
- Process polling can miss very short-lived processes.
