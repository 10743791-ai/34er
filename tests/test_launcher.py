import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import bloxbot_desktop
import iniciar_bloxbot
from iniciar_bloxbot import diagnose_python_tk, service_is_ready, wait_for_service


class FakeTcl:
    def eval(self, command):
        if command == "info patchlevel":
            return "8.6"
        raise ValueError(command)


class FakeTkinter:
    TclError = RuntimeError

    @staticmethod
    def Tcl():
        return FakeTcl()


class FakeResponse:
    def __init__(self, status, payload):
        self.status = status
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return json.dumps(self.payload).encode("utf-8")


class LauncherHealthTests(unittest.TestCase):
    @patch("iniciar_bloxbot.urlopen")
    def test_accepts_expected_local_read_only_service(self, mocked_urlopen):
        mocked_urlopen.return_value = FakeResponse(200, {
            "app": "BloxBot",
            "status": "running",
            "write_access": False,
        })
        self.assertTrue(service_is_ready())
        mocked_urlopen.assert_called_once()

    @patch("iniciar_bloxbot.urlopen")
    def test_rejects_other_or_unexpected_service(self, mocked_urlopen):
        for payload in (
            {"app": "OtherApp", "status": "running", "write_access": False},
            {"app": "BloxBot", "status": "stopped", "write_access": False},
            {"app": "BloxBot", "status": "running", "write_access": True},
            [],
        ):
            with self.subTest(payload=payload):
                mocked_urlopen.return_value = FakeResponse(200, payload)
                self.assertFalse(service_is_ready())

    @patch("iniciar_bloxbot.urlopen")
    def test_returns_false_when_service_is_unavailable(self, mocked_urlopen):
        mocked_urlopen.side_effect = OSError("connection refused")
        self.assertFalse(service_is_ready())

    def test_python_and_tcl_tk_diagnostic_accepts_supported_runtime(self):
        with patch("iniciar_bloxbot.sys.version_info", (3, 12)):
            self.assertIsNone(diagnose_python_tk(FakeTkinter))

    def test_python_diagnostic_explains_unsupported_version(self):
        with patch("iniciar_bloxbot.sys.version_info", (3, 9)):
            message = diagnose_python_tk(FakeTkinter)
        self.assertIn("Python 3.10 o posterior", message)

    def test_tcl_tk_diagnostic_explains_runtime_failure(self):
        class BrokenTkinter(FakeTkinter):
            @staticmethod
            def Tcl():
                raise RuntimeError("Tcl library missing")

        with patch("iniciar_bloxbot.sys.version_info", (3, 12)):
            message = diagnose_python_tk(BrokenTkinter)
        self.assertIn("Tcl/Tk no pudo iniciarse", message)
        self.assertIn("Tcl library missing", message)

    def test_tcl_tk_diagnostic_explains_missing_module(self):
        with patch("iniciar_bloxbot.sys.version_info", (3, 12)), \
                patch.dict("sys.modules", {"tkinter": None}):
            message = diagnose_python_tk()
        self.assertIn("No se pudo cargar Tkinter", message)
        self.assertIn("Tcl/Tk e IDLE", message)

    @patch("bloxbot_desktop.tk.Tk", side_effect=bloxbot_desktop.tk.TclError("no display"))
    def test_desktop_reports_tk_startup_error_in_spanish(self, _tk):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            bloxbot_desktop.main()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("interfaz gráfica", stderr.getvalue())
        self.assertIn("Tcl/Tk e IDLE", stderr.getvalue())

    @patch("iniciar_bloxbot.report_error")
    @patch("iniciar_bloxbot.diagnose_python_tk", return_value="Falta Tcl/Tk")
    def test_main_stops_with_actionable_python_tk_error(self, _diagnose, report_error):
        self.assertEqual(iniciar_bloxbot.main(), 2)
        report_error.assert_called_once_with("Falta Tcl/Tk")

    @patch("iniciar_bloxbot.port_is_occupied", return_value=True)
    @patch("iniciar_bloxbot.service_is_ready", return_value=False)
    @patch("iniciar_bloxbot.report_error")
    @patch("iniciar_bloxbot.diagnose_python_tk", return_value=None)
    def test_main_reports_port_8765_conflict_without_starting_process(
        self, _diagnose, report_error, _service_ready, _port_occupied
    ):
        with patch("iniciar_bloxbot.subprocess.Popen") as popen:
            self.assertEqual(iniciar_bloxbot.main(), 1)
        popen.assert_not_called()
        self.assertIn("puerto 8765", report_error.call_args.args[0])

    @patch("iniciar_bloxbot.socket.create_connection")
    def test_detects_another_process_listening_on_bloxbot_port(self, create_connection):
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        create_connection.return_value = connection
        self.assertTrue(iniciar_bloxbot.port_is_occupied())
        create_connection.assert_called_once_with(("127.0.0.1", 8765), timeout=0.25)

    @patch("iniciar_bloxbot.socket.create_connection", side_effect=OSError("refused"))
    def test_reports_port_available_when_connection_is_refused(self, _create_connection):
        self.assertFalse(iniciar_bloxbot.port_is_occupied())

    @patch("iniciar_bloxbot.service_is_ready", return_value=False)
    def test_wait_stops_polling_after_service_process_exits(self, _service_ready):
        process = Mock()
        process.poll.return_value = 1
        with patch("iniciar_bloxbot.time.sleep") as sleep:
            self.assertFalse(wait_for_service(process))
        sleep.assert_not_called()

    @patch("iniciar_bloxbot.diagnose_python_tk", return_value=None)
    @patch("iniciar_bloxbot.service_is_ready", return_value=True)
    def test_main_logs_desktop_startup_failure_in_spanish(self, _service_ready, _diagnose):
        process = Mock()
        process.poll.return_value = 0
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "bloxbot.log"
            with patch("iniciar_bloxbot.LOG_PATH", log_path), \
                    patch("iniciar_bloxbot.subprocess.Popen", return_value=process), \
                    patch("iniciar_bloxbot.subprocess.call", return_value=1), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(iniciar_bloxbot.main(), 1)
            log_contents = log_path.read_text(encoding="utf-8")
        self.assertIn("ERROR: No se pudo abrir la ventana", log_contents)

    def test_report_error_appends_timestamped_spanish_message(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "bloxbot.log"
            with patch("iniciar_bloxbot.LOG_PATH", log_path), \
                    redirect_stdout(io.StringIO()):
                iniciar_bloxbot.report_error("Fallo de inicio")
            contents = log_path.read_text(encoding="utf-8")
        self.assertIn("ERROR: Fallo de inicio", contents)
        self.assertRegex(contents, r"\[\d{4}-\d{2}-\d{2}T")


if __name__ == "__main__":
    unittest.main()
