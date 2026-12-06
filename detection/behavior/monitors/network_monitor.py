import time
import psutil

class NetworkMonitor:
    def __init__(self, session_tracker):
        self.session_tracker = session_tracker
        self.results = []

    def _get_connections(self):
        connections = {}

        for connection in psutil.net_connections(kind="tcp"):
            if connection.status != psutil.CONN_ESTABLISHED or not connection.raddr:
                continue

            local = tuple(connection.laddr)
            remote = tuple(connection.raddr)
            key = (connection.pid, local, remote)

            connections[key] = {
                "pid": connection.pid,
                "local_address": local[0],
                "local_port": local[1],
                "remote_address": remote[0],
                "remote_port": remote[1],
            }

        return connections

    def monitor_network_activity(self):
        previous = self._get_connections()

        while self.session_tracker.is_active():
            current = self._get_connections()

            for key, connection in current.items():
                if key not in previous:
                    self.results.append({
                        "signal": "tcp_connection_established",
                        "seconds_after_plug": round(
                            time.monotonic()
                            - self.session_tracker.start_seconds,
                            2
                        ),
                        **connection,
                    })

            previous = current
            time.sleep(0.1)

    def get_results(self):
        return self.results