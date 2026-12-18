import os
import stat
import time

class PermissionMonitor:
    def __init__(self, session_tracker):
        self.session_tracker = session_tracker
        self.watch_directories = ["/home", "/tmp", "/dev/shm"]
        self.file_modes = self._get_file_modes()
        self.results = []

    def _get_file_modes(self):
        file_modes = {}

        for base_directory in self.watch_directories:
            if not os.path.isdir(base_directory):
                print(
                    f"[!] Permission monitor directory unavailable: "
                    f"{base_directory}"
                )
                continue

            try:
                file_modes[base_directory] = stat.S_IMODE(
                    os.lstat(base_directory).st_mode
                )
            except OSError as error:
                print(f"[!] Could not read {base_directory}: {error}")
                continue

            for folder, subdirectories, filenames in os.walk(
                base_directory,
                onerror=lambda error: print(
                    f"[!] Could not scan {error.filename}: {error}"
                ),
            ):
                for name in subdirectories + filenames:
                    path = os.path.join(folder, name)

                    try:
                        file_modes[path] = stat.S_IMODE(os.lstat(path).st_mode)
                    except OSError:
                        continue

        return file_modes

    def monitor_process_activity(self):
        while self.session_tracker.is_active():
            current_modes = self._get_file_modes()

            for path, new_mode in current_modes.items():
                old_mode = self.file_modes.get(path)

                if old_mode is not None and old_mode != new_mode:
                    self.results.append({
                        "signal": "file_permissions_changed",
                        "seconds_after_plug": round(
                            time.monotonic()
                            - self.session_tracker.start_seconds,
                            2
                        ),
                        "file": path,
                        "old_mode": oct(old_mode),
                        "new_mode": oct(new_mode),
                    })

            self.file_modes = current_modes
            time.sleep(0.1)

    def get_results(self):
        return self.results