import time

import evdev
from evdev import ecodes


CHARACTER_KEYS = {
    getattr(ecodes, f"KEY_{letter}")
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
}
CHARACTER_KEYS.update({
    ecodes.KEY_0,
    ecodes.KEY_1,
    ecodes.KEY_2,
    ecodes.KEY_3,
    ecodes.KEY_4,
    ecodes.KEY_5,
    ecodes.KEY_6,
    ecodes.KEY_7,
    ecodes.KEY_8,
    ecodes.KEY_9,
    ecodes.KEY_SPACE
})

MODIFIER_KEYS = {
    ecodes.KEY_LEFTCTRL,
    ecodes.KEY_RIGHTCTRL,
    ecodes.KEY_LEFTALT,
    ecodes.KEY_RIGHTALT,
    ecodes.KEY_LEFTMETA,
    ecodes.KEY_RIGHTMETA
}

EDIT_KEYS = {
    ecodes.KEY_BACKSPACE,
    ecodes.KEY_DELETE
}


class KeystrokeAnalyzer:
    def __init__(self, session_tracker):
        self.session_tracker = session_tracker
        self.key_events = []
        self.results = {}

    def check_robotic_timing(self):
        if len(self.key_events) < 11:
            return False

        times = [event[0] for event in self.key_events[:15]]
        intervals = [
            times[index] - times[index - 1]
            for index in range(1, len(times))
        ]

        return max(intervals) - min(intervals) < 0.02

    def check_modifier_key_seen(self):
        return any(
            key_code in MODIFIER_KEYS
            for _, key_code in self.key_events
        )

    def check_edit_key_seen(self):
        return any(
            key_code in EDIT_KEYS
            for _, key_code in self.key_events
        )

    def calculate_wpm(self):
        if len(self.key_events) < 2:
            return 0.0

        start = self.key_events[0][0]
        end = self.key_events[-1][0]
        duration = end - start

        if duration <= 0:
            return 0.0

        character_count = sum(
            key_code in CHARACTER_KEYS
            for _, key_code in self.key_events
        )

        estimated_words = character_count / 5
        return round(estimated_words / (duration / 60), 1)

    def analyze_keystrokes(self, device_path):
        start_time = time.monotonic()
        device = None

        try:
            device = evdev.InputDevice(device_path)

            while self.session_tracker.is_active():
                event = device.read_one()

                if event is None:
                    time.sleep(0.01)
                    continue

                if event.type == ecodes.EV_KEY and event.value == 1:
                    self.key_events.append(
                        (time.monotonic(), event.code)
                    )

        except (OSError, evdev.EvdevError) as error:
            self.results = {"error": str(error)}
            return self.results

        finally:
            if device is not None:
                device.close()

        started_immediately = False
        if self.key_events:
            started_immediately = (
                self.key_events[0][0] - start_time <= 3
            )

        character_count = sum(
            key_code in CHARACTER_KEYS
            for _, key_code in self.key_events
        )

        self.results = {
            "total_keys": len(self.key_events),
            "estimated_wpm": self.calculate_wpm(),
            "sample_sufficient": character_count >= 20,
            "regular_timing": self.check_robotic_timing(),
            "started_immediately": started_immediately,
            "modifier_key_seen": self.check_modifier_key_seen(),
            "edit_key_seen": self.check_edit_key_seen()
        }

        return self.results

    def get_results(self):
        return self.results
