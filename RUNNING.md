# Running the demo (Linux)

Three processes make up the live demo:

| Component | Command | Started from |
|---|---|---|
| Detection Engine | `python3 -m detection.engine.main` | repository root |
| Enumeration Service | `python3 main.py` | `detection/enumeration` |
| Dashboard | `python3 app/server.py --host 127.0.0.1 --port 8080` | repository root |

The **engine** owns `/run/usb-security/enumerator.sock` and must be the only
process listening on it. The **enumerator** publishes events to that socket and
also persists them to `detection/enumeration/output/device_events.jsonl`. The
**dashboard** reads `detection/engine/output/detection_results.jsonl`.

Start order: engine → enumerator → dashboard. Everything runs as your normal
user; only the one-time setup below needs `sudo`.

## 1. Prerequisites (once per machine)

### Dependencies (system Python, not a venv)

```bash
# Debian / Ubuntu
sudo apt install python3 python3-evdev python3-pyudev python3-psutil

# Arch / CachyOS
sudo pacman -S --needed python python-evdev python-pyudev python-psutil
```

The engine needs `evdev` (keystroke monitoring), the enumerator needs `pyudev`
(USB hotplug), and behavior analysis needs `psutil` (process/network checks).

### Read access to input devices

```bash
sudo usermod -aG input "$USER"
```

Log out and back in afterwards, then confirm `id` lists `input`. The engine
cannot open `/dev/input/event*` without it.

### Runtime directory

`/run` is a tmpfs, so create a boot-time rule instead of a one-off `mkdir`:

```bash
echo "d /run/usb-security 0755 $USER $USER -" | sudo tee /etc/tmpfiles.d/usb-security.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/usb-security.conf
ls -ld /run/usb-security
```

## 2. Run manually (two terminals)

```bash
# terminal 1 - repository root
python3 -m detection.engine.main
# expect: [+] Detection Engine listening on /run/usb-security/enumerator.sock

# terminal 2
cd detection/enumeration
python3 main.py
# expect: [+] USB Enumeration Service Started
```

Then the dashboard (any terminal):

```bash
python3 app/server.py --host 127.0.0.1 --port 8080
```

Open <http://127.0.0.1:8080/>. Plug the HID device and the Events page updates
within one 5-minute session window.

## 3. Run as services (optional)

Ready-made systemd units install the same three commands and start them at
boot. See [`systemd/README.md`](systemd/README.md).

## 4. Verify

```bash
systemctl is-active usb-hid-engine usb-hid-enumerator usb-hid-dashboard  # if installed
curl -s http://127.0.0.1:8080/api/health; echo
ls -l /run/usb-security
tail -n 2 detection/engine/output/detection_results.jsonl
```

`/api/health` should return `"status": "ok"` and `"file_exists": true`.
`enumerator.sock` should be owned by your user. After plugging a device,
`detection_results.jsonl` should grow with `device_connected` and, five minutes
later, `behavior_report` records.

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `[Errno 13] Permission denied: '/run/usb-security'` | Runtime dir missing or root-owned: run the tmpfiles commands again |
| `ModuleNotFoundError: No module named 'evdev' / 'pyudev' / 'psutil'` | Install the system packages above; do not use a venv for the services |
| `Another Detection Engine is already running` | A manual engine copy is still up; stop it before starting the service |
| Dashboard says "No USB devices observed yet" | No events recorded yet: check the enumerator is running, then replug the device |
| Device not detected at all in a VM | VirtualBox USB passthrough: attach the device or add a USB filter for its VID:PID |

## Known limitations

- A device **already connected before the engine starts** is restored from the
  event history but does not produce a new `device_connected` record until it
  is replugged.
- `/api/devices` (the live OS inventory behind the Devices page) is implemented
  for Windows only; on Linux the page derives its list from recorded events.
- Behavior reports are emitted when the 5-minute session window closes, so the
  first result after a plug is not instant.

## Data and logs

- Engine results: `detection/engine/output/detection_results.jsonl`
- Raw enumeration events: `detection/enumeration/output/device_events.jsonl`
- Device history: `detection/enumeration/data/device_history.json`
- Dashboard port: `8080` (`--port` to change, `--open` to launch a browser)

These are generated at runtime and ignored by git.
