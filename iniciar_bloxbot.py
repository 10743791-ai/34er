"""One-click Windows launcher for BloxBot.

Starts the local companion only when it is not already running, opens the
Tkinter desktop app, and stops only the companion process started here.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
SERVICE_URL = "http://127.0.0.1:8765/health"
STARTUP_TIMEOUT_SECONDS = 15


def service_is_ready():
    """Return True only when the expected BloxBot local service responds."""
    try:
        with urlopen(SERVICE_URL, timeout=0.8) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read(8192).decode("utf-8"))
        return (
            isinstance(payload, dict)
            and payload.get("app") == "BloxBot"
            and payload.get("status") == "running"
            and payload.get("write_access") is False
        )
    except (OSError, URLError, ValueError, TypeError):
        return False


def wait_for_service():
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if service_is_ready():
            return True
        time.sleep(0.25)
    return service_is_ready()


def stop_owned_service(process):
    """Stop only the service process created by this launcher."""
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)


def main():
    if sys.version_info < (3, 10):
        print("BloxBot requires Python 3.10 or newer.")
        print("Install Python from https://www.python.org/downloads/windows/")
        return 2

    service_script = ROOT / "app.py"
    desktop_script = ROOT / "bloxbot_desktop.py"
    for required in (service_script, desktop_script):
        if not required.is_file():
            print(f"Required BloxBot file is missing: {required.name}")
            print("Download and extract the complete GitHub ZIP again.")
            return 2

    service_process = None
    log_path = Path(tempfile.gettempdir()) / "bloxbot-service.log"

    try:
        if not service_is_ready():
            print("Starting BloxBot local service...")
            with log_path.open("a", encoding="utf-8") as service_log:
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                service_process = subprocess.Popen(
                    [sys.executable, "-u", str(service_script)],
                    cwd=str(ROOT),
                    stdin=subprocess.DEVNULL,
                    stdout=service_log,
                    stderr=subprocess.STDOUT,
                    creationflags=creation_flags,
                )

                if not wait_for_service():
                    print("BloxBot could not start its local service.")
                    print("Check whether another program is using port 8765.")
                    print(f"Service log: {log_path}")
                    return 1

                print("Local service is ready. Opening BloxBot...")
                return_code = subprocess.call(
                    [sys.executable, str(desktop_script)],
                    cwd=str(ROOT),
                )
                return return_code
        else:
            print("BloxBot local service is already running.")
            print("Opening the desktop app...")
            return subprocess.call(
                [sys.executable, str(desktop_script)],
                cwd=str(ROOT),
            )
    except KeyboardInterrupt:
        print("\nBloxBot launcher interrupted.")
        return 130
    except OSError as exc:
        print(f"Could not start BloxBot: {exc}")
        return 1
    finally:
        stop_owned_service(service_process)


if __name__ == "__main__":
    raise SystemExit(main())
