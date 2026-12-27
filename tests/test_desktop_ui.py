import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bloxbot_desktop import BloxBotWindow, _wheel_scroll_units


class FakeCanvas:
    def __init__(self):
        self.scrolls = []

    def yview_scroll(self, amount, unit):
        self.scrolls.append((amount, unit))


class DesktopScrollingTests(unittest.TestCase):
    def setUp(self):
        self.window = object.__new__(BloxBotWindow)
        self.window.canvas = FakeCanvas()

    def test_wheel_delta_maps_to_scroll_units(self):
        self.assertEqual(_wheel_scroll_units(120), -1)
        self.assertEqual(_wheel_scroll_units(240), -2)
        self.assertEqual(_wheel_scroll_units(-1), 1)
        self.assertEqual(_wheel_scroll_units(0), 0)

    def test_mouse_wheel_scrolls_the_page_canvas(self):
        event = SimpleNamespace(delta=120, widget=object())
        self.assertEqual(self.window._on_mousewheel(event), "break")
        self.assertEqual(self.window.canvas.scrolls, [(-1, "units")])

    def test_mouse_wheel_over_text_keeps_native_text_scrolling(self):
        class FakeText:
            pass

        event = SimpleNamespace(delta=120, widget=FakeText())
        with patch("bloxbot_desktop.tk.Text", FakeText):
            self.assertIsNone(self.window._on_mousewheel(event))
        self.assertEqual(self.window.canvas.scrolls, [])

    def test_linux_wheel_buttons_scroll_the_page_canvas(self):
        for button, expected in ((4, -1), (5, 1)):
            with self.subTest(button=button):
                event = SimpleNamespace(num=button, widget=object())
                self.window._on_mousewheel_linux(event)
        self.assertEqual(self.window.canvas.scrolls, [(-1, "units"), (1, "units")])

    def test_page_keys_scroll_by_viewport(self):
        event = SimpleNamespace(widget=object())
        self.assertEqual(self.window._on_page_scroll(event, 1), "break")
        self.assertEqual(self.window.canvas.scrolls, [(1, "pages")])


if __name__ == "__main__":
    unittest.main()
