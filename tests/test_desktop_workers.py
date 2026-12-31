import importlib.util
import queue
import unittest
from http.client import IncompleteRead
from unittest.mock import MagicMock, patch

if importlib.util.find_spec("tkinter") is not None:
    from bloxbot_desktop import BloxBotWindow
else:  # Headless/minimal environments without Tcl/Tk: skip, don't error.
    BloxBotWindow = None


@unittest.skipUnless(BloxBotWindow is not None, "tkinter is not available")
class DesktopWorkerTests(unittest.TestCase):
    def test_incomplete_http_read_is_reported_to_the_polling_queue(self):
        window = object.__new__(BloxBotWindow)
        window._studio_scan_results = queue.Queue()
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.side_effect = IncompleteRead(b"partial", 10)

        with patch("bloxbot_desktop.urlopen", return_value=response):
            window._fetch_studio_scan()

        status, message = window._studio_scan_results.get_nowait()
        self.assertEqual(status, "error")
        self.assertIn("Unexpected Studio scan error", message)
