"""Offline daily workflow tests with fake sessions and no Windows task changes."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import daily
from checkin import ALREADY, DONE, NETWORK, Result, UserError


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = daily.Store(Path(tmp.name) / "测试 用户")
        self.session = {"account": {"stuid": "test-user"}, "device": {}}
        self.schedule = self.enterContext(patch("daily.win_schedule", autospec=True))
        clock = self.enterContext(patch("daily.datetime"))
        self.now = datetime(2026, 12, 12, 9)
        clock.now.side_effect = lambda tz=None: self.now.replace(tzinfo=tz)
        self.outcomes = {"genshin": DONE, "zzz": ALREADY, "planet": NETWORK}
        self.runner = Mock(side_effect=self.deliver)

    def deliver(self, session, keys, report, *, read_only):
        self.assertEqual(session, self.session)
        for key in keys:
            report(key, self.outcomes[key])

    def enable(self, when="09:00"):
        self.store.login(self.session)
        self.store.configure(self.outcomes, True, when)
        self.schedule.install.assert_called_once_with(daily.command(), when)

    def test_schedule_requires_login_and_valid_games(self):
        with self.assertRaises(UserError):
            self.store.configure(["planet"], True, "10:30")
        self.store.login(self.session)
        with self.assertRaises(UserError):
            self.store.configure(["unknown"], True, "10:30")
        self.schedule.install.assert_not_called()
        self.assertFalse(self.store.read()["auto"])

    def test_same_account_keeps_settings_new_account_starts_clean(self):
        self.enable("08:00")
        self.store.run(auto=True, runner=self.runner)
        history = self.store.read()["history"]
        renewed = {**self.session, "device": {"test": "refreshed"}}
        self.store.login(renewed)
        profile = self.store.read()
        self.assertEqual(profile["session"], renewed)
        self.assertEqual(profile["history"], history)
        self.assertTrue(profile["auto"])
        self.assertEqual(profile["time"], "08:00")
        self.schedule.uninstall.assert_not_called()
        other = {"account": {"stuid": "different-test-user"}, "device": {}}
        self.store.login(other)
        self.schedule.uninstall.assert_called_once_with()
        self.assertEqual(self.store.read(), {**daily.defaults(), "session": other})

    def test_failed_account_switch_restores_original_schedule_and_profile(self):
        self.enable("07:35")
        self.store.run(auto=True, runner=self.runner)
        original = self.store.read()
        other = {"account": {"stuid": "different-test-user"}, "device": {}}
        self.schedule.reset_mock()
        failure = daily.local_vault.VaultError("test failure")
        with patch("daily.local_vault.save", side_effect=failure):
            with self.assertRaises(daily.local_vault.VaultError):
                self.store.login(other)
        self.schedule.uninstall.assert_called_once_with()
        self.schedule.install.assert_called_once_with(daily.command(), "07:35")
        self.assertEqual(self.store.read(), original)

    def test_busy_lock_prevents_concurrent_write_and_is_released_on_error(self):
        second = daily.Store(self.store.folder)
        with self.assertRaisesRegex(RuntimeError, "test-abort"):
            with self.store.lock():
                with self.assertRaises(UserError):
                    second.login(self.session)
                self.assertFalse(self.store.path.exists())
                raise RuntimeError("test-abort")
        second.login(self.session)
        self.assertEqual(self.store.read()["session"], self.session)

    def test_renewal_clears_only_expired_markers_and_keeps_success(self):
        self.enable()
        self.outcomes["planet"] = Result("login", "登录失效")
        self.store.run(auto=True, runner=self.runner)
        self.store.login(self.session)
        self.assertEqual(set(self.store.read()["history"][daily.day()]), {"genshin", "zzz"})
        self.outcomes["planet"] = DONE
        self.assertEqual(list(self.store.run(auto=True, runner=self.runner)), ["planet"])

    def test_auto_run_before_at_and_after_scheduled_time(self):
        self.enable()
        self.now = datetime(2026, 12, 12, 8, 59)
        self.assertEqual(self.store.run(auto=True, runner=self.runner), {})
        self.runner.assert_not_called()
        self.now = datetime(2026, 12, 12, 9)
        rows = self.store.run(auto=True, runner=self.runner)
        self.assertEqual(set(rows), set(self.outcomes))
        self.assertEqual(rows["planet"]["code"], "network")
        self.now = datetime(2026, 12, 12, 19, 40)
        self.outcomes["planet"] = DONE
        rows = self.store.run(auto=True, runner=self.runner)
        self.assertEqual(list(rows), ["planet"])
        self.assertEqual(rows["planet"]["at"], "19:40")
        self.assertEqual(self.store.run(auto=True, runner=self.runner), {})
        self.assertEqual(self.runner.call_count, 2)
        self.now = datetime(2026, 12, 13, 22)
        self.assertEqual(set(self.store.run(auto=True, runner=self.runner)), set(self.outcomes))

    def test_read_only_pending_query_allows_later_sign_in(self):
        self.store.login(self.session)
        self.store.configure(["planet"], True, "09:00")
        self.outcomes["planet"] = Result("pending", "尚未签到")
        progress = Mock()
        rows = self.store.run(read_only=True, runner=self.runner, progress=progress)
        self.assertTrue(self.runner.call_args.kwargs["read_only"])
        self.assertEqual(rows["planet"]["action"], "查询")
        progress.assert_called_once_with("planet", rows["planet"])
        self.outcomes["planet"] = DONE
        signed = self.store.run(auto=True, runner=self.runner)
        self.assertFalse(self.runner.call_args.kwargs["read_only"])
        self.assertEqual(list(signed), ["planet"])
        self.assertEqual(signed["planet"]["action"], "自动")

    def test_crossing_midnight_does_not_mark_either_day(self):
        self.enable()

        def late_result(session, keys, report, **kwargs):
            self.now = datetime(2026, 12, 13)
            report(keys[0], DONE)

        with self.assertRaises(UserError):
            self.store.run(runner=late_result)
        self.assertEqual(self.store.read()["history"], {})

    def test_failed_save_restores_prior_schedule(self):
        self.enable()
        error = daily.local_vault.VaultError("test failure")
        with patch("daily.local_vault.save", side_effect=error), self.assertRaises(type(error)):
            self.store.configure(["planet"], False, "12:00")
        self.schedule.uninstall.assert_called_once_with()
        self.schedule.install.assert_called_with(daily.command(), "09:00")
        self.assertEqual(self.schedule.install.call_count, 2)
        self.assertTrue(self.store.read()["auto"])

    def test_disabling_keeps_account_until_clear(self):
        self.enable()
        self.store.configure(["zzz"], False, "09:00")
        self.assertEqual(self.store.run(auto=True, runner=self.runner), {})
        self.runner.assert_not_called()
        self.assertEqual(list(self.store.run(runner=self.runner)), ["zzz"])
        self.store.clear()
        self.schedule.uninstall.assert_called_once_with()
        self.assertFalse(self.store.path.exists())

    def test_clear_removes_login_even_when_scheduler_fails(self):
        self.enable()
        self.schedule.uninstall.side_effect = RuntimeError("test failure")
        with self.assertRaises(UserError):
            self.store.clear()
        self.assertFalse(self.store.path.exists())
        self.assertEqual(self.store.run(auto=True, runner=self.runner), {})
        self.runner.assert_not_called()


class EntryPointTests(unittest.TestCase):
    def test_alert_only_on_failed_games_or_unexpected_errors(self):
        store, alert = Mock(), Mock()
        rows = {"genshin": {"code": "done"}, "zzz": {"code": "already"}}
        store.run.return_value = rows
        self.assertEqual(daily.auto_run(store, alert), 0)
        store.run.assert_called_once_with(auto=True)
        alert.assert_not_called()
        rows["planet"] = {"code": "network", "detail": NETWORK.detail}
        self.assertEqual(daily.auto_run(store, alert), 1)
        message = alert.call_args.args[0]
        self.assertIn("星布谷地", message)
        self.assertNotIn("原神", message)
        self.assertIn(NETWORK.detail, message)
        store.run.side_effect = Exception("fake-private-data")
        self.assertEqual(daily.auto_run(store, alert), 1)
        self.assertNotIn("fake-private-data", alert.call_args.args[0])

    def test_packaged_and_script_commands_preserve_space_and_unicode(self):
        exe = Path(r"F:\签到 测试\应用.exe")
        with patch("daily.sys.executable", str(exe)), patch("daily.sys.frozen", True, create=True):
            self.assertEqual(daily.command(), [str(exe), "--auto"])
        script = Path(daily.__file__).resolve().with_name("main.py")
        with patch("daily.sys.executable", str(exe.with_name("python.exe"))), \
                patch("daily.sys.frozen", False, create=True):
            self.assertEqual(daily.command(), [str(exe.with_name("pythonw.exe")), str(script), "--auto"])


if __name__ == "__main__":
    unittest.main()
