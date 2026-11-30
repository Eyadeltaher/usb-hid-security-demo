import json
import time
import evdev
from detection.behavior.behavior_manager import BehaviorManager

class USBListener:
    def __init__(self, session_minutes=5):
        self.manager = BehaviorManager(session_minutes=session_minutes)
        self.known_devices = set(evdev.list_devices())

    def listen_for_usb_keyboard(self):
        while True:
            try:
                current_devices = set(evdev.list_devices())
            except OSError:
                time.sleep(0.1)
                continue

            new_devices = current_devices - self.known_devices
            self.known_devices = current_devices

            for path in new_devices:
                try:
                    device = evdev.InputDevice(path)
                    device_name = device.name or ""
                    device_path = device.path
                    device.close()
                except (OSError, evdev.EvdevError):
                    continue

                if "keyboard" in device_name.lower():
                    print(f"USB keyboard detected: {device_name} at {device_path}")

                    report = self.manager.run_behavior_analysis(device_path)

                    print("\nBehavior analysis report:")
                    print(json.dumps(report, indent=2))
                    return report

            time.sleep(0.1)