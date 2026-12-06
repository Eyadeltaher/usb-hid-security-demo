### Quick run

Install the dependencies first (sections 7 and 8), then start the Detection
Engine **before** the Enumeration Service. The Detection Engine is the single
consumer of `/run/usb-security/enumerator.sock`; do not start a second socket
listener.

```bash
# terminal 1 - repository root
python3 -m detection.engine.main

# terminal 2 - this directory
cd detection/enumeration
python3 main.py
```

For a persistent setup, install the systemd units from the repository root
(see `systemd/README.md`).

### Here is the shape of data 

## 5. Event Format

The Enumerator generates structured JSON events.

Example:

```json
{
    "event": "device_connected",
    "timestamp": "2026-11-28T12:00:18.372803+00:00",
    "device": {
        "vendor_id": "2341",
        "product_id": "8037",
        "manufacturer": "Arduino",
        "product": "Arduino Leonardo",
        "interfaces": [
            {
                "class": "03",
                "subclass": "01",
                "protocol": "01",
                "type": "HID"
            }
        ]
    },
    "classification": {
        "device_types": ["HID"],
        "is_hid": true,
        "is_composite": false
    }
}
```




# USB Enumeration Service

## 1. Overview

The USB Enumeration Service is a component of a USB security monitoring system. Its primary responsibility is to detect USB device connections and disconnections, collect device information, classify device capabilities, and publish events to other security components.

The Enumerator does not independently determine whether a device is malicious. It collects and provides information to the Detection Engine for further analysis and correlation.

## 2. Responsibilities

The Enumeration Service performs the following tasks:

- Detect USB device connections and disconnections.
- Collect USB device metadata.
- Identify USB interfaces and their classes.
- Identify device capabilities, such as HID and Mass Storage.
- Detect composite USB devices.
- Maintain device connection history.
- Generate structured JSON events.
- Persist events for auditing and recovery.
- Communicate with the Detection Engine through Unix Domain Sockets.

## 3. Architecture

```text
Enumeration/
│
├── main.py
│
├── enumerator/
│   ├── __init__.py
│   ├── device_detector.py
│   ├── usb_enumerator.py
│   ├── device_classifier.py
│   ├── device_monitor.py
│   ├── device_history.py
│   └── event_publisher.py
│
├── data/
│   └── device_history.json
│
├── output/
│   └── device_events.jsonl
│
└── requirements.txt
```

### Module descriptions

| Module | Responsibility |
|---|---|
| `main.py` | Application entry point |
| `device_detector.py` | Device detection functionality, if used separately |
| `usb_enumerator.py` | Collects USB device metadata |
| `device_classifier.py` | Identifies device types and capabilities |
| `device_monitor.py` | Monitors USB connection and disconnection events |
| `device_history.py` | Maintains device connection history |
| `event_publisher.py` | Saves and publishes generated events |

## 4. Collected Information

The Enumerator collects information such as:

- Vendor ID (VID)
- Product ID (PID)
- Manufacturer
- Product name
- Serial number
- USB version
- Device class, subclass, and protocol
- Bus number and device number
- Interface classes, subclasses, and protocols

### Supported interface classifications

| USB Class | Description |
|---|---|
| `03` | HID |
| `08` | Mass Storage |
| `02` | Communications |
| `0A` | CDC Data |
| Other | Other USB interfaces |

Device classification describes capabilities and does not determine maliciousness.

## 5. Event Format

The Enumerator generates structured JSON events.

Example:

```json
{
    "event": "device_connected",
    "timestamp": "2026-11-28T12:00:18.372803+00:00",
    "device": {
        "vendor_id": "2341",
        "product_id": "8037",
        "manufacturer": "Arduino",
        "product": "Arduino Leonardo",
        "interfaces": [
            {
                "class": "03",
                "subclass": "01",
                "protocol": "01",
                "type": "HID"
            }
        ]
    },
    "classification": {
        "device_types": ["HID"],
        "is_hid": true,
        "is_composite": false
    }
}
```

Events are stored in JSONL format, with one complete JSON event per line.

## 6. Inter-Service Communication

The Enumeration Service communicates with the Detection Engine using Unix Domain Sockets.

Socket path:

```text
/run/usb-security/enumerator.sock
```

The communication architecture separates event generation from event analysis.

The Enumerator:

1. Generates an event.
2. Saves the event locally.
3. Publishes the event to the Detection Engine.
4. Retains undelivered events for recovery.

The Detection Engine consumes events and uses them alongside behavioral observations to make security decisions.

A persistent delivery queue and acknowledgment mechanism are required to guarantee recovery of events when the Detection Engine is unavailable.

## 7. Dependencies

The project uses Python 3 and the following external dependency:

```text
pyudev>=0.24.0
```

Other modules, including `json`, `socket`, `pathlib`, and `datetime`, are part of Python's standard library.

The Detection Engine and Behavior Analysis additionally require `evdev` and
`psutil`. Install all three as system packages so the services see them:

```bash
# Debian / Ubuntu
sudo apt install python3-evdev python3-pyudev python3-psutil

# Arch
sudo pacman -S --needed python-evdev python-pyudev python-psutil
```

## 8. Installation

### Debian / Ubuntu

```bash
sudo apt update
sudo apt install python3 python3-pip python3-pyudev
```

### RHEL / Rocky Linux / AlmaLinux

```bash
sudo dnf install python3 python3-pip python3-pyudev
```

Install Python dependencies:

```bash
python3 -m pip install -r requirements.txt
```

## 9. Execution

Start the Detection Engine first, then the Enumeration Service:

```bash
# terminal 1 - repository root
python3 -m detection.engine.main

# terminal 2 - this directory
cd detection/enumeration
python3 main.py
```

Both processes run as your normal user; no `sudo` is required once the
runtime directory and group permissions are configured.

The service should run in the background using systemd in a production
environment. Ready-made unit templates live in `systemd/` at the repository
root (see `systemd/README.md`).

## 10. Operating System Compatibility

The Enumeration Service targets Linux distributions using the Linux USB sysfs interface and udev.

Supported distribution families include:

- Debian
- Ubuntu
- RHEL
- Rocky Linux
