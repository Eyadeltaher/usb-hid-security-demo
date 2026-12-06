import os
import time
import psutil

PERMISSION_COMMANDS = {"chmod", "chown", "chgrp", "setfacl", "getfacl", "umask", "sudo", "su", "pkexec"}

class PermissionMonitor:
    def __init__(self, session_tracker):
        self.session_tracker = session_tracker
        self.results = []

    def monitor_process_activity(self):
        seen_processes = set()
        behavior_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..")
        )

        while self.session_tracker.is_active():
            for process in psutil.process_iter(
                ["pid", "name", "cmdline", "cwd"]
            ):
                try:
                    process_id = process.info["pid"]

                    if process_id in seen_processes:
                        continue
                    seen_processes.add(process_id)

                    name = (process.info["name"] or "").lower()

                    if name not in PERMISSION_COMMANDS:
                        continue

                    command = process.info["cmdline"] or []
                    if len(command) < 3:
                        continue

                    working_dir = process.info["cwd"] or os.getcwd()
                    file_path = os.path.abspath(
                        os.path.join(working_dir, command[-1])
                    )

                    if os.path.commonpath(
                        [behavior_dir, file_path]
                    ) != behavior_dir:
                        continue

                    self.results.append({
                        "signal": "permission_tool_process_seen",
                        "seconds_after_plug": round(
                            time.monotonic()
                            - self.session_tracker.start_seconds,
                            2
                        ),
                        "tool": name,
                        "file": os.path.relpath(file_path, behavior_dir),
                    })

                except (
                    psutil.NoSuchProcess,
                    psutil.AccessDenied,
                    psutil.ZombieProcess,
                    ValueError,
                ):
                    continue

            time.sleep(0.1)

    def get_results(self):
        return self.results