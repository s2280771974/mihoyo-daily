"""Exercise the Qt event loop on Windows without showing UI or using a real account."""
import tempfile
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from checkin import ALREADY, DONE, LOGIN, Result
from daily import Store, day
from window import Dashboard
from widgets import ScanDialog, Options, History, theme
from art import artwork


class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        theme(cls.app)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(tmp.name)
        self.window = Dashboard(self.store)
        self.window.setAttribute(Qt.WA_DontShowOnScreen)
        self.window.show()
        self.addCleanup(self.window.close)
        self.enterContext(patch("httpx.HTTPTransport.handle_request",
                                side_effect=AssertionError("network request in UI test")))
        self.schedule = self.enterContext(patch("daily.win_schedule", autospec=True))
        self.account = {"account": {"stuid": "12345678"}, "device": {}}

    def wait(self, obj):
        deadline = time.monotonic() + 4
        while obj.worker and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(obj.worker)
        self.app.processEvents()

    def test_scan_success_in_memory_then_query_and_claim(self):
        def fake(cancel, on_qr, on_status, previous):
            on_qr("https://example.invalid/fake")
            on_status("Scanned")
            on_status("Confirmed")
            return self.account
        dialog = ScanDialog(self.window, self.store, None)
        with patch("widgets.scan", fake):
            dialog.start()
            self.wait(dialog)
        self.window.refresh()
        self.assertIn("5678", self.window.identity.text())
        self.assertNotIn("12345678", self.window.identity.text())
        self.assertTrue(self.window.query.isVisible())
        original = self.store.run

        def mocked(*args, **kwargs):
            def runner(session, keys, report, read_only):
                for key in keys:
                    report(key, Result("pending", "今天还未签到") if read_only else DONE)
            return original(*args, **kwargs, runner=runner)
        with patch.object(self.store, "run", mocked):
            self.window.query.click()
            self.wait(self.window)
            self.assertEqual(self.window.rows["planet"][1].text(), "待签到")
            self.window.primary.click()
            self.wait(self.window)
            self.assertIn("3 / 3", self.window.count.text())
            self.assertEqual(self.window.rows["zzz"][1].text(), "已签到")
        self.schedule.install.assert_not_called()

    def test_cancelled_scan_never_saved(self):
        dialog = ScanDialog(self.window, self.store, None)

        def fake(cancel, *args):
            cancel.wait(1)
            return self.account
        with patch("widgets.scan", fake):
            dialog.start()
            dialog.reject()
            self.wait(dialog)
        self.assertFalse(self.store.path.exists())

    def test_renewed_login_and_options(self):
        self.store.login(self.account)
        def runner(session, keys, report, read_only):
            for key in keys:
                report(key, ALREADY if key == "genshin" else LOGIN)
        self.store.run(runner=runner)
        self.window.refresh()
        self.assertEqual(self.window.primary.text(), "重新扫码")
        self.store.login(self.account)
        self.window.refresh()
        self.assertEqual(self.window.primary.text(), "立即签到")
        self.assertIn("1 / 3", self.window.count.text())
        dialog = Options(self.window, self.window.data)
        self.assertFalse(dialog.enabled.isChecked())
        dialog.enabled.click()
        dialog.selected["zzz"].click()
        dialog.confirm()
        self.assertEqual(dialog.keys, ["genshin", "planet"])
        self.assertTrue(dialog.time.isEnabled())
        self.schedule.install.assert_not_called()

    def test_theme_switch_persists_only_appearance(self):
        self.assertFalse(artwork().isNull())
        self.assertFalse(self.window.light)
        self.window.switch.click()
        self.assertTrue(self.window.light)
        self.assertFalse(self.store.path.exists())
        copy = Dashboard(self.store)
        self.addCleanup(copy.close)
        self.assertTrue(copy.light)
        copy.switch.click()
        self.assertFalse(copy.light)
        self.schedule.install.assert_not_called()

    def test_game_buttons_show_filtered_history_without_submitting(self):
        from PySide6.QtWidgets import QLabel
        self.window.data["history"] = {day(): {
            "zzz": {"code": "done", "at": "09:20", "detail": "one", "action": "查询"},
            "planet": {"code": "empty", "at": "09:21", "detail": "two", "action": "查询"},
        }}
        with patch.object(self.window, "history") as click:
            self.window.cards["planet"].click()
            click.assert_called_once_with("planet")
        recent = History(self.window, self.window.data["history"], "planet")
        fields = [x.text() for x in recent.findChildren(QLabel)]
        self.assertNotIn("one", fields)
        self.assertIn("two", fields)
        self.assertFalse(self.store.path.exists())

    def test_short_window_keeps_primary_action_in_view(self):
        self.window.resize(666, 478)
        self.app.processEvents()
        self.assertLessEqual(self.window.primary.mapTo(self.window, self.window.primary.rect().bottomRight()).y(), 477)
