import time
import psutil

class NetworkMonitor:
    def __init__(self, session_tracker):
        self.session_tracker = session_tracker
        self.results = []

    def monitor_network_activity(self):
        seen_processes = set()
        network_tool_names = {
            "curl", "wget", "ngrok", "nc", "scp", "ftp"
        }

        while self.session_tracker.is_active():
            for process in psutil.process_iter(["pid", "name"]):
                try:
                    process_id = process.info["pid"]

                    if process_id in seen_processes:
                        continue
                    seen_processes.add(process_id)

                    name = (process.info["name"] or "").lower()

                    if name in network_tool_names:
                        self.results.append({
                            "signal": "network_tool_process_seen",
                            "seconds_after_plug": round(
                                time.monotonic()
                                - self.session_tracker.start_seconds,
                                2
                            ),
                            "tool": name
                        })

                except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
                    psutil.ZombieProcess
                ):
                    continue

            time.sleep(0.1)

    def get_results(self):
        return self.results