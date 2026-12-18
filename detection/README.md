# Detection Subsystem

## 1. Overview

The Detection subsystem is the defensive half of the USB HID System Attack
Detection project (Phase 3). It observes a Linux host for newly attached USB
devices and for input activity that follows, turns those observations into
explainable indicators, and persists the conclusions as structured records.

The subsystem is split into three cooperating components:

| Component | Directory | Question it answers |
|---|---|---|
| Enumeration | `detection/enumeration/` | *What USB device is attached right now?* |
| Behavior Analysis | `detection/behavior/` | *What happened on the host during the minutes after plug-in?* |
| Detection Engine | `detection/engine/` | *Do those observations combine into something worth reporting?* |

They cooperate as follows:

1. **Enumeration** watches the kernel udev netlink bus, collects USB metadata
   from sysfs, classifies the device (HID, composite, storage, …), appends the
   event to a local JSONL log, and pushes it over a Unix domain socket.
2. **Detection Engine** receives those events, keeps a registry of connected
   devices, and — when an input node (`/dev/input/eventN`) is proven to belong
   to a connected USB HID device — starts a **Behavior Analysis** session for
   it.
3. **Behavior Analysis** runs for a bounded session window (5 minutes by
   default), sampling keystrokes through `evdev` and process names through
   `psutil`, then returns a plain report dictionary.
4. **Detection Engine** evaluates that report (and the original device event)
   with a fixed set of conservative, rule-based checks, assigns a severity,
   and appends a `DetectionResult` record to
   `detection/engine/output/detection_results.jsonl`.

The subsystem is deliberately **heuristic and report-oriented**: it records
*observations* and *indicators*, never verdicts about malware, and it never
takes any preventive action.

---

## 2. Architecture

### A. Enumeration

**Purpose:** discover USB devices, describe them, classify them, and publish
structured events to the Detection Engine.

| File | Responsibility |
|---|---|
| `enumeration/main.py` | Entry point: constructs `USBMonitor` and starts it. |
| `enumeration/enumerator/device_monitor.py` | udev monitor, event assembly, startup snapshot, main loop. |
| `enumeration/enumerator/usb_enumerator.py` | Reads USB metadata from sysfs. |
| `enumeration/enumerator/device_classifier.py` | Derives device types and HID/composite flags. |
| `enumeration/enumerator/device_history.py` | Persistent per-device connection history. |
| `enumeration/enumerator/event_publisher.py` | Appends the event to disk and sends it over the socket. |
| `enumeration/event_consumer.py` | Standalone demo listener that prints received events (see §6). |

#### USB device discovery

`USBMonitor` creates a `pyudev` context and a netlink monitor filtered on
`subsystem="usb"`. Before entering the poll loop it **subscribes first and then
takes an initial snapshot** of already-connected devices, so devices that were
plugged in before the service started are still reported. The loop then polls
with a 1-second timeout.

Only `device_type == "usb_device"` entries are processed; USB *interface*
nodes and hub-internal events are ignored. Actions other than `add` and
`remove` are discarded.

#### Connection and disconnection monitoring

- **`add`** → enumerate, classify, update history, remember the device in
  `known_devices`, emit a `device_connected` event.
- **`remove`** → look the device up in `known_devices`. If it is unknown (for
  example, it was attached before the service started), a minimal device
  dictionary is reconstructed from udev properties (`device_path`,
  `vendor_id`, `product_id`), and a `device_disconnected` event is emitted.
  Disconnect events carry **no** `classification` and **no** `history`.

#### Device classification and collected data

`usb_enumerator.enumerate_usb()` reads the following sysfs attributes:
`device_path`, `vendor_id`, `product_id`, `manufacturer`, `product`,
`serial_number`, `usb_version`, `device_class`, `device_subclass`,
`device_protocol`, `bus_number`, `device_number`, plus a list of interfaces.

Each interface directory (`<device_name>:*`) contributes `name`, `class`,
`subclass`, `protocol` and a human-readable `type`:

| USB class | `type` |
|---|---|
| `03` | HID |
| `08` | Mass Storage |
| `02` | Communications |
| `0A` | CDC Data |
| anything else | Other |

`classify_device()` then produces:

```json
"classification": {
    "device_types": ["HID"],
    "is_hid": true,
    "is_storage": false,
    "is_composite": false
}
```

`device_types` may contain `HID`, `Mass Storage`, `Communications`,
`Serial/Data` (from CDC Data), `Hub` (device class `09`) or `Unknown`.
`is_composite` is simply `len(interfaces) > 1`.

**Classification describes capability only.** A classification is never a
judgement about maliciousness.

#### Event generation and publishing

`event_publisher.publish_event()` performs two steps:

1. **Persist** — append one JSON line to
   `detection/enumeration/output/device_events.jsonl` (path resolved from the
   source file, so it does not depend on the current working directory), then
   flush.
2. **Publish** — open one `AF_UNIX` stream connection to
   `/run/usb-security/enumerator.sock`, send `json.dumps(event) + "\n"`, and
   close. If the socket does not exist or refuses the connection, it prints
   `[!] Detection Engine is unavailable` and continues; the event is not lost
   because it is already on disk.

#### Communication with the Detection Engine

See §3 for the socket protocol. Note that `event_consumer.py` is a *demo*
receiver that binds the same socket path and simply pretty-prints events; the
production receiver is `detection/engine/main.py`. **Only one of them can run
at a time** (both perform a single-instance/stale-socket check).

#### Event history and persistence

Two separate persistence layers exist:

| File | Written by | Contents | Path resolution |
|---|---|---|---|
| `output/device_events.jsonl` | `event_publisher.py` | Every generated event, append-only | relative to the source file |
| `data/device_history.json` | `device_history.py` | Per-device connection history | **relative to the current working directory** |

`update_history()` keys entries on `vendor_id:product_id:(serial or path)` and
tracks `first_seen`, `last_seen` and `connection_count`. It returns
`previously_seen`, `connection_count` and `first_seen`, which the monitor
embeds in the event as `history`. Both directories are created lazily on first
write.

---

### B. Behavior Analysis

**Purpose:** observe host activity during a bounded window after a USB keyboard
is attached, and return a structured report.

The package is a **library** — it has no `main()` of its own and is not a
separate process. In production it is driven by the Detection Engine (§2 C);
`listeners/usb_listener.py` is a standalone alternative that is not wired to
any entry point.

| File | Responsibility |
|---|---|
| `behavior/session_tracker.py` | Session window state (`start`, `end`, `is_active`, summary). |
| `behavior/behavior_manager.py` | Starts the session, runs all monitors in threads, collects the report. |
| `behavior/analyzers/keystroke_analysis.py` | Reads key events from an `evdev` node and derives typing statistics. |
| `behavior/monitors/network_monitor.py` | Watches for known network-tool process names. |
| `behavior/monitors/permission_monitor.py` | Watches for the `chmod` process name. |
| `behavior/monitors/process_monitor.py` | Watches for shell/interpreter process names. |
| `behavior/listeners/usb_listener.py` | Standalone "new keyboard appeared" listener (no production caller). |

#### Session management

`SessionTracker` records a monotonic start time and considers the session
active until `session_minutes * 60` seconds have elapsed (default
`session_minutes=5`). `end_session()` ends the window early and is a no-op if
called before `start_session()`. `get_summary()` returns `connected_at`
(local time, `YYYY-MM-DD HH:MM:SS`), `window_minutes` and `duration_minutes`.

`BehaviorManager.run_behavior_analysis(device_path)`:

1. starts the session,
2. starts four worker threads — permission monitor, process monitor, network
   monitor and keystroke analyzer (the latter receives the evdev path),
3. busy-waits while the session is active,
4. ends the session and joins the threads,
5. returns a report dictionary:

```text
{
  "device_path":          <evdev path>,
  "session":              {"connected_at", "window_minutes", "duration_minutes"},
  "keystroke_analysis":   {...} | {"error": "<message>"},
  "network_activity":     [ ... ],
  "permission_changes":   [ ... ],
  "process_executions":   [ ... ]
}
```

#### Keystroke behavior analysis

`KeystrokeAnalyzer.analyze_keystrokes(device_path)` opens the evdev node and
records `(monotonic_time, keycode)` for every key-down event
(`EV_KEY` with `value == 1`) while the session is active. Key *contents* are
never stored — only timing and key codes. From that sample it derives:

| Field | Meaning |
|---|---|
| `total_keys` | Number of recorded key-down events. |
| `estimated_wpm` | Character keys (A–Z, 0–9, space) ÷ 5 = words, divided by elapsed minutes. |
| `sample_sufficient` | `true` when at least **20** character keys were seen. |
| `regular_timing` | `true` when ≥ 11 key events exist and the spread of the intervals between the first 15 key events is `< 0.02 s` (a "robotic" pattern). |
| `started_immediately` | `true` when the first key arrived within **3 seconds** of session start. |
| `modifier_key_seen` | Whether Ctrl/Alt/Meta was pressed. |
| `edit_key_seen` | Whether Backspace/Delete was pressed. |

If the node cannot be opened (permissions, unplugged device), the result is
`{"error": "<message>"}` and no other fields are present.

#### Network-related process monitoring

`NetworkMonitor` polls `psutil.process_iter(["pid", "name"])` every 0.1 s for
the duration of the session. Each PID is examined once. When a *new* process
name is one of `curl`, `wget`, `ngrok`, `nc`, `scp`, `ftp`, it appends:

```json
{"signal": "network_tool_process_seen", "seconds_after_plug": 3.42, "tool": "curl"}
```

This is a **process-name observation only** — no socket, connection or traffic
inspection is performed.

#### Permission-related process monitoring

`PermissionMonitor` uses the same polling pattern and records the process name
`chmod`:

```json
{"signal": "permission_tool_process_seen", "seconds_after_plug": 1.05, "tool": "chmod"}
```

#### Suspicious process monitoring

`ProcessMonitor` records newly seen interpreter/shell names:
`bash`, `sh`, `zsh`, `dash`, `python`, `python3`, `perl`, `ruby`, `php`:

```json
{"signal": "interpreter_process_seen", "seconds_after_plug": 2.10, "process": "bash"}
```

> All three monitors iterate process *names*. Observing `curl` or `bash` does
> not prove that a connection was made or that a script ran.

#### How results reach the Detection Engine

The Engine creates one `BehaviorManager` per session and calls
`run_behavior_analysis()` inside a dedicated worker thread (see §2 C and §3).
When the session finishes, the `SessionManager` invokes its `on_report`
callback with `(evdev_path, device_path, report)`; that callback evaluates the
report with `rules.evaluate_behavior_report()` and writes the resulting
record. **Behavior results travel as an in-process Python callback, not over
the socket.**

---

### C. Detection Engine

**Purpose:** consume Enumeration events, correlate input devices with USB
parents, run Behavior Analysis sessions, apply rules, and persist results.

| File | Responsibility |
|---|---|
| `engine/main.py` | Entry point, socket consumer, dispatcher, input discovery, backfill, shutdown. |
| `engine/registry.py` | Thread-safe device / input-node / session state. |
| `engine/correlation.py` | Maps `/dev/input/eventN` to its parent USB sysfs path. |
| `engine/sessions.py` | `SessionManager`: starts, stops and joins Behavior sessions. |
| `engine/rules.py` | Indicator generation and severity aggregation. |
| `engine/results.py` | `DetectionResult` construction and JSONL writing. |
| `engine/OUTPUT_SCHEMA.md` | Authoritative output contract (see §4). |

The entry point is `python -m detection.engine.main` (run from the repository
root). It installs `SIGINT`/`SIGTERM` handlers and starts three threads:

#### Receiving and dispatching events — `consume_events()`

Binds `/run/usb-security/enumerator.sock` (creating the parent directory),
performs a stale-socket probe, and refuses to start if another live process
already owns the path. It then accepts connections, reads until EOF, splits
the stream on `\n`, parses each line, drops malformed or non-object JSON with
a warning, and pushes valid events onto a thread-safe `queue.Queue`.

This loop **never** runs blocking Behavior Analysis or rule evaluation; the
queue decouples it from the dispatcher. The socket accept timeout
(`POLL_SECONDS = 0.5`) lets the thread observe shutdown requests, and the
socket file is removed only if this process bound it.

#### Processing events — `dispatcher_loop()`

| Incoming event | Action |
|---|---|
| `device_connected` | Requires `device.device_path`. Records the device; starts sessions for input nodes that were waiting for it (`pending`); **writes a result only if the device was not already known** — the Enumeration startup snapshot re-sends every device and must not create duplicates. |
| `device_disconnected` | Requires `device.device_path`. Removes the device, stops its sessions, and **always** writes a result (even at severity `info`). |
| anything else | Logged and ignored. |

Malformed nested values (a non-dict `device` or `classification`) are treated
as absent rather than raised.

#### USB device registry — `registry.py`

`DeviceRegistry` is guarded by a `threading.Lock` and holds four maps:

| Map | Key → Value |
|---|---|
| `_usb_devices` | USB `device_path` → the stored `device_connected` event |
| `_input_nodes` | evdev path → `{"device_path": ...}` (correlated) |
| `_pending_input` | evdev path → resolved USB path (USB event not seen yet) |
| `_active_sessions` | evdev path → device path (session slot claimed) |

`note_input()` returns one of five states: `duplicate`, `non_usb` (no USB
parent — Bluetooth/virtual/built-in), `ignored` (parent exists but is not HID),
`pending` (USB connect event not received yet), or `correlated`. Input nodes
are only ever tracked — and only ever analysed — when their parent device is
classified as HID (`_hid_ok()`).

#### Correlating input devices with USB devices — `correlation.py`

`resolve_usb_parent("/dev/input/event5")`:

1. takes the node basename (`event5`) and looks up
   `/sys/class/input/event5`,
2. resolves the symlink,
3. walks that directory and every parent until it finds a directory containing
   **both** `idVendor` and `idProduct`,
4. returns that directory as a string — which is exactly the `device.device_path`
   value published by Enumeration, so it can be matched directly.

Non-USB input devices have no such ancestor and resolve to `None`. VID:PID is
deliberately **not** used as the matching key, because it is ambiguous across
identical serial-less devices; matching is exact `device_path` only.
(`correlate_input_device()` is a public convenience helper with no production
caller.)

#### Managing Behavior sessions — `sessions.py`

`SessionManager` keeps one worker thread per input device:

- creates a **fresh** `BehaviorManager` per session (instances share a single
  `SessionTracker` and must not be reused),
- runs the blocking `run_behavior_analysis(evdev_path)` in that worker,
- claims the registry slot first (`mark_session_started`) so duplicate or
  concurrent starts are rejected,
- stores the manager so a USB disconnect can call
  `manager.session_tracker.end_session()` to stop the window early; the stop
  request is retried in the background until the tracker has actually started,
- delivers the finished report through the `on_report` callback,
- catches worker exceptions, releases registry slots, and provides
  `stop_all()` / `join_all()` for orderly shutdown.

#### Applying rules and calculating severity — `rules.py` and `results.py`

`evaluate_device_event()` and `evaluate_behavior_report()` produce
`{"severity", "indicators"}`; `_aggregate()` computes the overall severity
(§5). `results.build_result()` shapes the record and `ResultWriter` appends it
to the JSONL output under a lock, flushing after every record. Write failures
are logged and never crash the engine.

#### Startup backfill

Before any thread starts, `backfill_registry()` replays
`detection/enumeration/output/device_events.jsonl` line by line into the
registry: `device_connected` events are added, `device_disconnected` events are
removed, malformed lines are skipped, and a missing file is treated as "first
run". **Backfill never starts sessions and never writes detection results** —
it only restores "which devices are currently connected", so that the live
snapshot arriving right afterwards is recognised as a duplicate.

---

## 3. Component Communication and Data Flow

### Enumeration → Detection Engine: AF_UNIX socket

| Property | Value |
|---|---|
| Socket type | `AF_UNIX`, `SOCK_STREAM` |
| Path | `/run/usb-security/enumerator.sock` (hard-coded in `event_publisher.py`, `event_consumer.py` and `engine/main.py`) |
| Framing | Newline-delimited JSON — one complete JSON object per `\n`-terminated line |
| Connections | The publisher opens **one connection per event** and closes it after sending |
| Direction | One-way: Enumeration → Engine. There is no acknowledgment or reply channel |
| Encoding | UTF-8 |

The consumer reads until EOF, buffers partial data, and splits on `\n`, so a
single connection may carry more than one line even though the current
publisher sends only one. Unknown event types are logged and dropped;
malformed JSON is logged and dropped; non-object JSON values are dropped.

### Enumeration event persistence and startup backfilling

```text
detection/enumeration/output/device_events.jsonl   ← append-only, written by the publisher
        │
        └── replayed by engine/main.backfill_registry() at engine startup
```

This is what guarantees delivery across restarts: events published while the
Engine was down are still on disk, and the next Engine start folds them into
the registry before the live socket stream arrives.

### How the Engine identifies the USB parent of an input device

```text
/dev/input/event5  →  /sys/class/input/event5  →  resolve symlink
                     →  walk parents until idVendor + idProduct are found
                     →  "/sys/devices/.../usb1/1-2"
                     →  exact match against a registry device_path
```

See §2 C for details. The input-discovery loop additionally requires the node
to expose at least **10 letter key codes** (`KEY_A`…`KEY_Z`) before it is
considered a keyboard at all.

### How Behavior results reach the Engine

Not via the socket. `SessionManager` owns the call and receives the report
through the `on_report` callback created by
`main.make_behavior_report_handler()`, which evaluates rules and writes the
`behavior_report` record.

### How final results are written

`ResultWriter.write()` → `detection/engine/output/detection_results.jsonl`,
one JSON object per line, opened in append mode, flushed per record, guarded by
a lock. The path is resolved relative to `results.py`, not the current
working directory, and the `output/` directory is created lazily.

### Flowchart

```mermaid
flowchart TB
    subgraph ENUM["detection/enumeration/"]
        UDEV["udev netlink<br/>subsystem=usb"]
        SNAP["Startup snapshot<br/>already-connected devices"]
        EN["usb_enumerator.py<br/>sysfs metadata"]
        CL["device_classifier.py<br/>HID / composite flags"]
        HI["device_history.py<br/>data/device_history.json"]
        PUB["event_publisher.py<br/>append + send"]
        UDEV --> EN
        SNAP --> EN
        EN --> CL --> HI --> PUB
        PUB --> EJSONL[("output/<br/>device_events.jsonl")]
    end

    subgraph ENGINE["detection/engine/"]
        CONS["consume_events<br/>AF_UNIX server + queue"]
        DISP["dispatcher_loop"]
        DISC["input_discovery_loop<br/>≥10 letter keys"]
        CORR["correlation.py<br/>sysfs USB parent walk"]
        REG["registry.py<br/>DeviceRegistry"]
        SES["sessions.py<br/>SessionManager"]
        RU["rules.py"]
        RW["results.py<br/>ResultWriter"]
        CONS --> DISP
        DISP --> REG
        DISP --> RU --> RW
        DISC --> CORR --> REG
        REG --> SES
    end

    subgraph BEH["detection/behavior/"]
        BM["BehaviorManager<br/>4 worker threads"]
        ST["SessionTracker<br/>5-minute window"]
        KE["KeystrokeAnalyzer<br/>evdev"]
        NE["NetworkMonitor<br/>psutil"]
        PM["PermissionMonitor<br/>psutil"]
        PR["ProcessMonitor<br/>psutil"]
        BM --> ST
        BM --> KE
        BM --> NE
        BM --> PM
        BM --> PR
    end

    PUB -->|"AF_UNIX /run/usb-security/enumerator.sock<br/>newline-delimited JSON"| CONS
    EJSONL -.->|"startup backfill"| REG
    SES -->|"start / stop session"| BM
    BM -->|"report dict via on_report callback"| SES
    SES --> RU
    RW --> OUT[("output/<br/>detection_results.jsonl")]
    OUT -.->|"expected consumer"| DASH["Dashboard — Phase 4<br/>not implemented yet"]
```

### Sequence of a single plug-in event

```mermaid
sequenceDiagram
    participant K as Kernel / udev
    participant E as Enumeration
    participant S as AF_UNIX socket
    participant G as Detection Engine
    participant B as Behavior Analysis
    participant O as detection_results.jsonl

    K->>E: add usb_device
    E->>E: enumerate + classify + update history
    E->>O: append device_connected (persistence)
    E->>S: one connection, one JSON line
    S->>G: enqueue event
    G->>G: registry.add_device (dedup vs snapshot)
    G->>O: append device_connected result
    G->>G: input_discovery finds /dev/input/eventN
    G->>G: resolve_usb_parent + registry.note_input
    G->>B: SessionManager.start_session (HID only)
    B->>B: monitors sample for 5 minutes
    B-->>G: report dict (on_report callback)
    G->>G: rules.evaluate_behavior_report
    G->>O: append behavior_report result
```

---

## 4. Detection Engine Output

The Engine writes to:

```
detection/engine/output/detection_results.jsonl
```

> **Authoritative reference:** [`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md)
> defines the exact contract (field types, indicator evidence keys, nullable
> rules, Dashboard notes). This section is a summary — if the two ever
> disagree, `OUTPUT_SCHEMA.md` and the source of truth it cites
> (`results.py`, `rules.py`, `main.py`) win.

### Format and file behaviour

- **JSON Lines (JSONL):** one complete, independently parseable JSON object
  per line.
- **Append-only:** opened in mode `"a"`; records are never overwritten or
  truncated, so the file accumulates history across engine runs.
- **Fixed path:** resolved from the location of `results.py`, independent of
  the current working directory.
- **Created lazily:** the `output/` directory is created on demand and the
  file appears only after the first successful write.
- **Thread-safe and flushed per record**, guarded by a lock; write failures
  are logged and never crash the engine.

### Top-level fields

Every record contains exactly these seven fields:

| Field | Type | Purpose |
|---|---|---|
| `timestamp` | string | UTC creation time, ISO 8601 (ends with `+00:00`). |
| `event_type` | string | Which of the three supported events this record represents. |
| `device` | object or `null` | USB identity subset: `device_path`, `vendor_id`, `product_id`. |
| `input_device` | string or `null` | evdev node path (e.g. `/dev/input/event5`). Populated **only** on `behavior_report`. |
| `severity` | string | Overall verdict: `info`, `low`, `medium`, `high`. |
| `indicators` | array of object | Matched indicators; `[]` when none — never `null`. |
| `behavior_summary` | object or `null` | Condensed behavior report. `null` on both device event types. |

### Supported event types

| `event_type` | Emitted when | Notes |
|---|---|---|
| `device_connected` | A `device_connected` Enumeration event arrives for a device **not already in the registry** | Startup-snapshot duplicates are suppressed. May carry `new_hid_device` / `composite_device` indicators. |
| `device_disconnected` | Any `device_disconnected` event with a `device_path` | Always recorded, even at `info`; disconnects carry no classification, so `indicators` is `[]`. |
| `behavior_report` | A behavior session completes (`SESSION_MINUTES = 5`) via the `on_report` callback | The only type where `input_device` and `behavior_summary` are populated. |

Unknown socket event types are logged and ignored, and are never written.

### Severity levels

`info` < `low` < `medium` < `high`, ordered by
`rules.SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}`.
See §5 for how the level is derived.

### Detection indicators

Each indicator object has exactly five keys — `id`, `category`, `severity`,
`description`, `evidence`. The category is one of `device`, `keystroke`,
`network`, `process`, `permission`. The complete catalogue of rule IDs, their
thresholds and their `evidence` keys is documented in
[`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md) §3.2 and described
functionally in §5 below.

### Behavior summary

A condensed, JSON-safe view of the Behavior report: session start time and
duration, keystroke totals and estimated WPM, any keystroke-analysis error,
and counts of network / permission / process events. The raw report structures
are not included. Field-level definitions are in
[`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md) §3.3.

### Example record

> **Illustrative example only.** The field names, types and rule behaviour
> follow the implementation, but the values below are fabricated sample data —
> not a real runtime result.

```json
{"timestamp": "2026-12-03T09:15:42.123456+00:00", "event_type": "device_connected", "device": {"device_path": "/sys/devices/pci0000:00/usb1/1-2", "vendor_id": "2341", "product_id": "8036"}, "input_device": null, "severity": "info", "indicators": [{"id": "new_hid_device", "category": "device", "severity": "info", "description": "A new USB HID device was connected. A new HID device is not suspicious by itself.", "evidence": {"device_path": "/sys/devices/pci0000:00/usb1/1-2", "vendor_id": "2341", "product_id": "8036", "is_hid": true}}], "behavior_summary": null}
```

### How the Dashboard is expected to consume it

The Dashboard (Phase 4) is the *intended* consumer of this file. Per
[`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md) §6 it must:

- read the file **line by line** (a whole-file `json.loads()` fails on JSONL),
- parse each non-empty line independently and tolerate a possibly incomplete
  trailing line,
- treat a **missing file** as "no records yet" rather than an error,
- handle nullable fields (`device`, `input_device`, `behavior_summary`, plus
  sub-fields inside them),
- remember the file is **append-only history across runs** and decide how far
  back to read,
- expect `behavior_report` roughly **5 minutes after** plug-in, not
  immediately with `device_connected`.

---

## 5. Detection Rules and Severity

Rules live in `detection/engine/rules.py` and are plain functions over plain
dictionaries — there is **no machine learning, no model file and no scoring
network** anywhere in this subsystem. Every rule reads only fields that
Enumeration or Behavior Analysis already produce.

### Indicators

An indicator is a single, explainable observation. It never claims
maliciousness; it states what was seen:

| `id` | Category | Indicator severity | Produced when |
|---|---|---|---|
| `new_hid_device` | `device` | `info` | A connect event is classified `is_hid`. |
| `composite_device` | `device` | `info` | A connect event is classified `is_composite`. |
| `high_typing_speed` | `keystroke` | `medium` | `sample_sufficient` **and** `estimated_wpm >= 60.0`. |
| `regular_key_timing` | `keystroke` | `medium` | `regular_timing` is true (robotic inter-key spacing). |
| `typing_started_immediately` | `keystroke` | `low` | First key within 3 s of plug-in. |
| `network_tool_near_plug` | `network` | `medium` | A network-tool process seen `<= 10.0 s` after plug-in. |
| `interpreter_near_plug` | `process` | `low` | An interpreter process seen `<= 10.0 s` after plug-in. |
| `permission_tool_near_plug` | `permission` | `low` | A `chmod` process seen `<= 10.0 s` after plug-in. |

Thresholds (constants in `rules.py`):

- `WPM_THRESHOLD = 60.0` — the experimental baseline from the project
  `README.md`.
- `NEAR_START_SECONDS = 10.0` — the "near plug-in" window for process
  observations.

`device_disconnected` events never produce indicators. For network, process
and permission indicators only the **first** qualifying event per category is
recorded.

### Indicator categories

Categories exist so that aggregation can tell *independent* evidence apart
from *correlated* evidence. Two medium indicators both coming from
`keystroke` (fast typing plus regular timing) describe the same underlying
signal, whereas one `keystroke` plus one `network` observation are two
independent signals.

### Severity calculation

`_aggregate(indicators)`:

1. No indicators → **`info`**.
2. Otherwise take the **worst** indicator severity.
3. Exception: if the worst is `medium` and there are **two or more `medium`
   indicators from different categories**, escalate the result to **`high`**.
4. Otherwise the result is the worst level.

An individual indicator's severity is never `high`; `high` can only be reached
through aggregation.

### Conditions required for a high-severity result

All of the following must hold:

1. At least two indicators with severity `medium`.
2. Those medium indicators belong to **different categories**.
3. Since the only rules that can emit `medium` are `high_typing_speed` and
   `regular_key_timing` (both category `keystroke`) and `network_tool_near_plug`
   (category `network`), a `high` result in practice requires **at least one
   keystroke medium together with the network medium**. Two keystroke mediums
   (fast typing plus regular timing) are the same category and stay at `medium`.
4. `info`-level device indicators and `low`-level indicators never contribute
   to a `high` result; they only raise `info` to `low`.

> Note: `rules.py` deliberately constrains interpretation — a new HID device
> is informational, high WPM alone is not high-risk, and process-name
> observations are explicitly caveated in their `description` text.

---

## 6. Running the Detection Components

### Dependencies and environment

| Component | Third-party packages | Declared in |
|---|---|---|
| Enumeration | `pyudev` | `detection/enumeration/requirements.txt` |
| Behavior Analysis | `evdev`, `psutil` | imported by the code; **no requirements file lists them** |
| Detection Engine | standard library only at import time; `evdev` is imported lazily, and a real session additionally needs `evdev` + `psutil` through Behavior Analysis | — |

Notes:

- The repository does **not** prescribe a virtual environment name and has no
  top-level requirements file. Create one only if you want to; `.venv/` and
  `venv/` are merely the git-ignored patterns in `.gitignore`.
- Runtime requires **Linux**: udev netlink, `/sys`, `/run`,
  `/dev/input/event*` and `AF_UNIX` sockets. The unit tests are largely
  cross-platform because they use fakes (§7).
- The `app/` directory contains only an empty `README.md`; there is no
  Dashboard process to start.

### 1. Start the Detection Engine

From the **repository root** (the package is imported as `detection.engine`):

```bash
python -m detection.engine.main
```

Expected output:

```text
[+] Detection Engine listening on /run/usb-security/enumerator.sock
[+] Detection Engine started
```

Stop it with `Ctrl+C` (`SIGINT`) or `SIGTERM`; it shuts its threads down,
stops active behavior sessions, and removes the socket file it owns.

### 2. Start Enumeration

From `detection/enumeration/` (the module imports `enumerator.*` directly, so
the current working directory matters):

```bash
cd detection/enumeration
sudo python3 main.py
```

Background execution and termination, as documented in
[`enumeration/README.md`](enumeration/README.md):

```bash
sudo python3 main.py &
sudo pkill -f "python3 main.py"
```

Expected output:

```text
[+] USB Enumeration Service Started
[+] Event saved: .../output/device_events.jsonl
```

### Execution order

**Start the Engine first, then Enumeration.** The publisher tolerates a
missing Engine — it prints `[!] Detection Engine is unavailable` and keeps the
event on disk — but live delivery only works while the Engine is listening.
Missed events are recovered by `backfill_registry()` the next time the Engine
starts, so ordering affects *latency*, not *data loss*.

`enumeration/event_consumer.py` is an alternative, print-only receiver:

```bash
sudo python3 event_consumer.py
```

It binds the **same** socket path as the Engine, so it must be used *instead
of* the Engine, never at the same time (both raise
`Another Detection Engine is already running`).

### Linux permissions and environment

- **`/run/usb-security/`** must exist or be creatable. The Engine and the
  demo consumer both create it if it is missing; creating a directory directly
  under `/run` normally requires root, so either pre-create it with suitable
  permissions or run the receiver with sufficient privileges.
- **Enumeration** uses a udev netlink monitor; running it with `sudo` is the
  documented setup.
- **Reading `/dev/input/event*`** requires root or membership in the host's
  input device group, otherwise keystroke analysis returns
  `{"error": ...}` and the report carries `keystroke_error` instead of
  statistics.
- **`psutil` process iteration** may hit `AccessDenied` for other users'
  processes; the monitors catch and skip those.
- **`data/device_history.json`** is written relative to the current working
  directory, so run Enumeration from `detection/enumeration/` to keep the
  history in the expected place.

### Is Behavior Analysis run separately?

**No.** Behavior Analysis is a library that the Detection Engine manages
internally: `SessionManager` instantiates a `BehaviorManager` per correlated
input device and runs the blocking analysis in a worker thread. There is no
separate Behavior process and no command line entry point.

`detection/behavior/listeners/usb_listener.py` exposes a `USBListener` class
that can detect a new keyboard and run one analysis on its own, but it has no
`__main__` block and no production caller — use it only as a reference or for
manual experiments.

---

## 7. Testing

Tests use the standard-library `unittest` framework. There is no
`pytest.ini`, `pyproject.toml`, `tox.ini` or CI configuration in the
repository.

### Detection Engine

```bash
# from the repository root
python -m unittest discover -s detection/engine/tests -t .
```

| Test module | Focus | Tests |
|---|---|---|
| `engine/tests/test_main.py` | socket consumer, dispatcher, backfill, input discovery, report handler, shutdown | 27 |
| `engine/tests/test_rules.py` | device/behavior rule evaluation, thresholds, aggregation | 27 |
| `engine/tests/test_registry.py` | registry state, correlation states, session slots | 22 |
| `engine/tests/test_results.py` | result shape, JSONL writing, concurrency, failure handling | 19 |
| `engine/tests/test_sessions.py` | `SessionManager` lifecycle, duplicates, early stop, errors | 16 |
| `engine/tests/test_correlation.py` | sysfs parent resolution with temporary fake sysfs trees | 12 |
| **Total** | | **123** |

Verified on this repository: `Ran 123 tests ... OK (skipped=7)`. The 7 skips
are the `AF_UNIX` socket tests in `test_main.py`, which self-skip on platforms
where an `AF_UNIX` socket cannot be bound; they run on Linux.

The Engine tests need **no USB hardware, no root and no `evdev`/`psutil`**:
they inject a fake `evdev` module, fake session managers, temporary
directories and a temporary socket path. `test_results.py` never writes to the
repository's real output file.

A single module can be run with:

```bash
python -m unittest detection.engine.tests.test_rules
```

### Behavior Analysis

```bash
# from the repository root — requires `evdev` to be installed (Linux)
python -m unittest discover -s detection/behavior/tests -t .
```

`behavior/tests/test_behavior.py` contains **4** tests: session start/stop,
and one test each for the process, network and permission monitors. The module
imports `evdev` at module level, so it fails to import where `evdev` is not
installed; the monitors themselves are tested against **mocked** `psutil`
process lists, so no hardware and no real process scanning is required.

The same file also provides an interactive live test (not part of the unit
suite):

```bash
python -m detection.behavior.tests.test_behavior --live-keyboard
```

### Enumeration

**No tests exist** for `detection/enumeration/`. Its behaviour is currently
verified only through manual runs.

---

## 8. Limitations and Future Improvements

### Current limitations

**Heuristic, not definitive.**
The rules are hand-written thresholds over a handful of observations. Nothing
in this subsystem identifies malware, and no result should be read as proof of
an attack — every indicator `description` says so explicitly.

**Likely false positives.**
A fast human typist exceeds 60 WPM; a developer legitimately runs `curl`,
`wget`, `bash` or `chmod` seconds after plugging in a normal keyboard; a
regular typist can trigger the "robotic timing" check. The `high` verdict
requires two independent medium signals, which reduces but does not eliminate
false positives.

**Observation is not attribution.**
Process monitors see *names* only — no arguments, no parent/child relationships
and no file access. Seeing `curl` does not prove a network connection; seeing
`bash` does not prove a script ran; seeing `chmod` does not prove permissions
changed. Keystroke analysis records timing and key codes, never key contents.

**Device correlation is deliberately narrow.**
Only input nodes with a resolvable USB sysfs ancestor that is classified as
HID are analysed. Bluetooth, virtual (`uinput`), platform/PS2 and built-in
keyboards are excluded by design. Correlation also depends on the USB event
and the input node being reconciled through the registry; a node whose parent
cannot be resolved stays `non_usb` and is never analysed.

**Event delivery has no acknowledgment.**
The socket protocol is one-way and fire-and-forget. Events published while the
Engine is down are only folded in at the **next Engine start** via JSONL
backfill — there is no real-time queue or redelivery for a running Engine.

**Fixed session window.**
The behavior window is the constant `SESSION_MINUTES = 5` in `engine/main.py`.
There is no per-device configuration, and a session stopped early by
unplugging the device still produces a `behavior_report`.

**Persistence quirks.**
Enumeration's `data/device_history.json` is resolved relative to the current
working directory, while its event log and the Engine's output are resolved
relative to their source files. The Engine does not use the `history`
(`previously_seen`, `connection_count`) field of Enumeration events.

**Output contract gaps** (per [`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md) §7):
no `event_id` for deduplication, no `schema_version`, no push/API channel,
and the file is never rotated or truncated.

**Platform scope.**
Runtime support is Linux-only. The subsystem runs on a single host and has no
cross-host aggregation.

**No Enumeration tests** (§7).

### Planned / not yet implemented

These are *absent today* and are named only where existing documentation
states them as intended:

- **Persistent delivery queue + acknowledgment** for Enumeration → Engine —
  described as *required* in [`enumeration/README.md`](enumeration/README.md)
  §6, but not present in the code (backfill from JSONL is the current
  substitute).
- **Dashboard integration** — Phase 4; see §9.
- **Prevention** — nothing consumes detection results to block, quarantine or
  otherwise act on a device.

---

## 9. Integration with Other Project Components

```mermaid
flowchart LR
    FW["firmware/ + delivery/<br/>HID attack activity"]
    DET["detection/<br/>(this subsystem)"]
    OUT[("detection/engine/output/<br/>detection_results.jsonl")]
    APP["app/ — Dashboard (Phase 4)"]
    DOC["documentation/"]

    FW -->|"physical USB / keyboard input"| DET
    DET --> OUT
    OUT -.->|"file contract:<br/>engine/OUTPUT_SCHEMA.md"| APP
    DET -.-> DOC
```

### Dashboard (Phase 4)

The **only** defined integration boundary with the Dashboard is the JSONL
file `detection/engine/output/detection_results.jsonl`, specified by
[`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md).

The Dashboard is **not implemented yet**: the `app/` directory currently
contains nothing but an empty `README.md`. There is no HTTP endpoint, socket,
push notification or database — the Engine only appends to the file, and any
Dashboard must read it itself (see §4). This README therefore describes the
file as the *expected* consumption path, not as a working integration.

### Enumeration ↔ Engine

Tight, implemented, and code-level: the shared socket path, the
newline-delimited JSON event schema, and the shared
`enumeration/output/device_events.jsonl` used for backfill. The event schema
is documented in [`enumeration/README.md`](enumeration/README.md) §5.

### Behavior Analysis ↔ Engine

Implemented as a library dependency: `engine/sessions.py` imports
`detection.behavior.behavior_manager.BehaviorManager` lazily (so the Engine
stays importable and testable without `evdev`/`psutil`) and consumes its
report through the `on_report` callback. The Engine's `input_discovery_loop`
replicates the same keyboard capability test — its source comment references
`behavior/tests/test_behavior.py`.

### Other components

- **`firmware/` and `delivery/`** produce the USB HID activity that this
  subsystem observes. There is no code-level coupling — they interact only
  through the physical device and the Linux input stack.
- **Prevention / response:** not implemented anywhere in the repository.
- **`documentation/`:** project-level architecture material; it contains no
  additional Detection contracts beyond what is referenced here.

---

*This document describes the implementation as it exists in
`detection/enumeration/`, `detection/behavior/` and `detection/engine/`.
The authoritative output contract is
[`engine/OUTPUT_SCHEMA.md`](engine/OUTPUT_SCHEMA.md).*
