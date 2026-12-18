# systemd units

Three system services that run as your login user (never as root):

| Unit | Runs | Working directory |
|---|---|---|
| `usb-hid-engine.service` | `python3 -m detection.engine.main` | repository root |
| `usb-hid-enumerator.service` | `python3 main.py` | `detection/enumeration` |
| `usb-hid-dashboard.service` | `python3 app/server.py` | repository root (optional) |

The engine must be the only process bound to
`/run/usb-security/enumerator.sock`. Do not start the legacy socket listener
(`event_consumer.py` no longer exists).

## Prerequisites

1. Dependencies installed **system-wide**:

   ```bash
   # Debian / Ubuntu
   sudo apt install python3-evdev python3-pyudev python3-psutil

   # Arch
   sudo pacman -S --needed python-evdev python-pyudev python-psutil
   ```

2. Your user in the `input` group (required by the engine for `evdev`):

   ```bash
   sudo usermod -aG input "$USER"
   ```

   Log out and back in afterwards, then check `id` lists `input`.

3. `/run/usb-security` exists and is owned by the service user. `/run` is a
   tmpfs, so create the rule instead of a one-time `mkdir`:

   ```bash
   echo "d /run/usb-security 0755 $USER $USER -" \
     | sudo tee /etc/tmpfiles.d/usb-security.conf
   sudo systemd-tmpfiles --create /etc/tmpfiles.d/usb-security.conf
   ls -ld /run/usb-security
   ```

## Install

Run from the repository root:

```bash
cd "$(git rev-parse --show-toplevel)"
REPO="$PWD"
SERVICE_USER="$(id -un)"

for component in engine enumerator dashboard; do
  sed -e "s|@REPO@|$REPO|g" -e "s|@USER@|$SERVICE_USER|g" \
    "systemd/usb-hid-${component}.service.in" \
  | sudo tee "/etc/systemd/system/usb-hid-${component}.service" >/dev/null
done

sudo systemctl daemon-reload
sudo systemctl enable --now usb-hid-engine.service
sudo systemctl enable --now usb-hid-enumerator.service
sudo systemctl enable --now usb-hid-dashboard.service
```

The dashboard unit is optional:

```bash
sudo systemctl disable --now usb-hid-dashboard.service
```

## Verify

```bash
systemctl --no-pager --full status \
  usb-hid-engine usb-hid-enumerator usb-hid-dashboard

journalctl -u usb-hid-engine -u usb-hid-enumerator -n 50 --no-pager

ls -l /run/usb-security
curl -s http://127.0.0.1:8080/api/health
```

Follow logs live:

```bash
journalctl -u usb-hid-engine -u usb-hid-enumerator -f
```

## Uninstall

```bash
sudo systemctl disable --now \
  usb-hid-engine usb-hid-enumerator usb-hid-dashboard
sudo rm -f /etc/systemd/system/usb-hid-{engine,enumerator,dashboard}.service
sudo systemctl daemon-reload
```
