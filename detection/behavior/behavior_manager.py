import threading
import time

from detection.behavior.analyzers.keystroke_analysis import KeystrokeAnalyzer
from detection.behavior.monitors.network_monitor import NetworkMonitor
from detection.behavior.monitors.permission_monitor import PermissionMonitor
from detection.behavior.monitors.process_monitor import ProcessMonitor
from detection.behavior.session_tracker import SessionTracker

class BehaviorManager:
    def __init__(self, session_minutes=1):
        self.session_tracker = SessionTracker(session_minutes)

    def run_behavior_analysis(self, device_path):
        self.session_tracker.start_session()

        permission = PermissionMonitor(self.session_tracker)
        process = ProcessMonitor(self.session_tracker)
        network = NetworkMonitor(self.session_tracker)
        keystrokes = KeystrokeAnalyzer(self.session_tracker)

        threads = [
            threading.Thread(
                target=permission.monitor_process_activity
            ),
            threading.Thread(
                target=process.monitor_process_activity
            ),
            threading.Thread(
                target=network.monitor_network_activity
            ),
            threading.Thread(
                target=keystrokes.analyze_keystrokes,
                args=(device_path,)
            )
        ]

        for thread in threads:
            thread.start()

        while self.session_tracker.is_active():
            time.sleep(0.1)

        self.session_tracker.end_session()

        for thread in threads:
            thread.join()

        return {
            "device_path": device_path,
            "session": self.session_tracker.get_summary(),
            "keystroke_analysis": keystrokes.get_results(),
            "network_activity": network.get_results(),
            "permission_changes": permission.get_results(),
            "process_executions": process.get_results()
        }