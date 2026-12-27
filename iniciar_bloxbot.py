"""One-click Windows launcher for BloxBot.

Starts the local companion only when it is not already running, opens the
Tkinter desktop app, and stops only the companion process started here.
"""
import json
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
SERVICE_URL = "http://127.0.0.1:8765/health"
SERVICE_HOST = "127.0.0.1"
SERVICE_PORT = 8765
STARTUP_TIMEOUT_SECONDS = 15
LOG_PATH = Path(tempfile.gettempdir()) / "bloxbot-service.log"


def diagnose_python_tk(tkinter_module=None):
    """Return a Spanish repair message when Python or its Tcl/Tk runtime is unavailable."""
    if sys.version_info < (3, 10):
        return (
            "BloxBot requiere Python 3.10 o posterior. Instala una versión actual "
            "desde https://www.python.org/downloads/windows/."
        )

    if tkinter_module is None:
        try:
            import tkinter as tkinter_module
        except (ImportError, OSError) as exc:
            return (
                "No se pudo cargar Tkinter. Repara o modifica la instalación de Python "
                "e incluye Tcl/Tk e IDLE. "
                f"Detalle: {exc}"
            )

    try:
        interpreter = tkinter_module.Tcl()
        interpreter.eval("info patchlevel")
    except (tkinter_module.TclError, OSError, RuntimeError) as exc:
        return (
            "Tkinter está instalado, pero Tcl/Tk no pudo iniciarse. Repara Python e "
            f"incluye Tcl/Tk e IDLE. Detalle: {exc}"
        )
    return None


def log_message(message):
    """Append a timestamped startup message to the local diagnostic log."""
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    try:
        with LOG_PATH.open("a", encoding="utf-8") as log_file:
            log_file.write(f"[{timestamp}] {message}\n")
    except OSError as exc:
        print(f"No se pudo escribir el registro {LOG_PATH}: {exc}", file=sys.stderr)


def report_error(message, details=None):
    print(message)
    log_message(f"ERROR: {message}")
    if details is not None:
        log_message(f"Detalle técnico: {details}")
    print(f"Registro de errores: {LOG_PATH}")


def port_is_occupied():
    """Return whether another process is accepting connections on BloxBot's port."""
    try:
        with socket.create_connection((SERVICE_HOST, SERVICE_PORT), timeout=0.25):
            return True
    except OSError:
        return False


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


def wait_for_service(process=None):
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if service_is_ready():
            return True
        if process is not None and process.poll() is not None:
            return service_is_ready()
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
    runtime_error = diagnose_python_tk()
    if runtime_error:
        report_error(runtime_error)
        return 2

    service_script = ROOT / "app.py"
    desktop_script = ROOT / "bloxbot_desktop.py"
    for required in (service_script, desktop_script):
        if not required.is_file():
            report_error(
                f"Falta el archivo necesario {required.name}. "
                "Vuelve a descargar y extraer el ZIP completo de BloxBot."
            )
            return 2

    service_process = None

    try:
        if not service_is_ready():
            if port_is_occupied():
                report_error(
                    "El puerto 8765 ya está ocupado por otro programa. "
                    "Cierra ese programa o libera el puerto y vuelve a iniciar BloxBot."
                )
                return 1

            log_message("Iniciando el servicio local de BloxBot.")
            print("Iniciando el servicio local de BloxBot...")
            with LOG_PATH.open("a", encoding="utf-8") as service_log:
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                service_process = subprocess.Popen(
                    [sys.executable, "-u", str(service_script)],
                    cwd=str(ROOT),
                    stdin=subprocess.DEVNULL,
                    stdout=service_log,
                    stderr=subprocess.STDOUT,
                    creationflags=creation_flags,
                )

                if not wait_for_service(service_process):
                    if port_is_occupied():
                        report_error(
                            "El puerto 8765 está ocupado y el servicio de BloxBot "
                            "no pudo iniciarse. No se detuvo el otro programa."
                        )
                    else:
                        report_error(
                            "El servicio local de BloxBot no respondió. "
                            "Consulta el registro para ver el error de inicio."
                        )
                    return 1

                log_message("Servicio local listo. Abriendo la aplicación de escritorio.")
                print("Servicio local listo. Abriendo BloxBot...")
                return_code = subprocess.call(
                    [sys.executable, str(desktop_script)],
                    cwd=str(ROOT),
                    stdout=service_log,
                    stderr=subprocess.STDOUT,
                )
                if return_code:
                    report_error(
                        "No se pudo abrir la ventana de BloxBot. Consulta el registro; "
                        "si el error indica que falta Tcl/Tk, repara Python e incluye "
                        "Tcl/Tk e IDLE."
                    )
                return return_code
        else:
            log_message("Se reutiliza el servicio local de BloxBot ya iniciado.")
            print("El servicio local de BloxBot ya está funcionando.")
            print("Abriendo la aplicación...")
            with LOG_PATH.open("a", encoding="utf-8") as service_log:
                return_code = subprocess.call(
                    [sys.executable, str(desktop_script)],
                    cwd=str(ROOT),
                    stdout=service_log,
                    stderr=subprocess.STDOUT,
                )
            if return_code:
                report_error(
                    "No se pudo abrir la ventana de BloxBot. Consulta el registro; "
                    "si el error indica que falta Tcl/Tk, repara Python e incluye "
                    "Tcl/Tk e IDLE."
                )
            return return_code
    except KeyboardInterrupt:
        print("\nInicio de BloxBot interrumpido.")
        log_message("Inicio de BloxBot interrumpido por el usuario.")
        return 130
    except OSError as exc:
        report_error(f"No se pudo iniciar BloxBot. Detalle: {exc}", details=exc)
        return 1
    finally:
        stop_owned_service(service_process)


if __name__ == "__main__":
    raise SystemExit(main())
