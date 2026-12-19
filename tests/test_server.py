import http.client
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


class ServerTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "Requires POSIX signal delivery")
    def test_sigterm_exits_cleanly(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        script = Path(__file__).resolve().parents[1] / "app.py"
        with tempfile.TemporaryDirectory() as data_dir:
            env = {
                **os.environ,
                "HOST": "127.0.0.1",
                "PORT": str(port),
                "PYTHONIOENCODING": "cp1252",
                "DEMO_MODE": "true",
                "DATA_DIR": data_dir,
            }
            with subprocess.Popen(
                [sys.executable, str(script)], env=env,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            ) as server:
                try:
                    deadline = time.monotonic() + 5
                    while server.poll() is None and time.monotonic() < deadline:
                        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.2)
                        try:
                            conn.request("GET", "/healthz")
                            with conn.getresponse() as response:
                                if response.status == 200:
                                    break
                        except OSError:
                            pass
                        finally:
                            conn.close()
                        time.sleep(0.05)
                    else:
                        if server.poll() is None:
                            self.fail("Server did not become ready")
                        self.fail(server.communicate()[0])

                    server.send_signal(signal.SIGTERM)
                    output, _ = server.communicate(timeout=2)
                    self.assertEqual(server.returncode, 0, output)
                finally:
                    if server.poll() is None:
                        server.kill()
