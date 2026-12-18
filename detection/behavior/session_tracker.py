import datetime
import time

class SessionTracker:
    def __init__(self, session_minutes=1):
        self.session_minutes = session_minutes
        self.start_time = None
        self.end_time = None
        self.start_seconds = None
        self.end_seconds = None

    def start_session(self):
        self.start_time = datetime.datetime.now()
        self.start_seconds = time.monotonic()
        self.end_time = None
        self.end_seconds = None

    def end_session(self):
        if self.start_seconds is not None and self.end_seconds is None:
            self.end_seconds = time.monotonic()
            self.end_time = datetime.datetime.now()

    def is_active(self):
        if self.start_seconds is None or self.end_seconds is not None:
            return False

        elapsed = time.monotonic() - self.start_seconds
        return elapsed < self.session_minutes * 60

    def get_duration_minutes(self):
        if self.start_seconds is None:
            return 0

        end = self.end_seconds
        if end is None:
            end = time.monotonic()

        return round((end - self.start_seconds) / 60, 2)

    def get_summary(self):
        return {
            "connected_at": (
                self.start_time.strftime("%Y-%m-%d %H:%M:%S")
                if self.start_time else None
            ),
            "window_minutes": self.session_minutes,
            "duration_minutes": self.get_duration_minutes()
        }
