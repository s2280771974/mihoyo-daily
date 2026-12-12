"""Offline tests. No test ever registers, changes, or deletes a Windows task."""

import os
import subprocess
import unittest
from datetime import datetime
from unittest.mock import patch

import win_schedule as schedule


class ScheduleTests(unittest.TestCase):
    script_command = [
        r"C:\Program Files\Python\pythonw.exe",
        r"F:\小米 & Demo's $test\每日 签到.py",
        "--auto",
    ]
    app_command = [r"F:\签到 工具\米游社.exe", "--auto"]

    def settings(self, command, now, time_hm="09:00"):
        with patch.object(schedule, "datetime") as clock, patch.object(schedule, "_run") as run:
            clock.now.return_value = now
            schedule.install(command, time_hm)
        run.assert_called_once()
        return run.call_args.kwargs

    def test_script_path_and_first_trigger(self):
        opts = self.settings(self.script_command, datetime(2026, 12, 12, 8, 0))
        self.assertEqual(opts["MYS_PROGRAM"], self.script_command[0])
        self.assertEqual(opts["MYS_ARGS"], f'"{self.script_command[1]}" --auto')
        self.assertEqual(opts["MYS_CWD"], r"F:\小米 & Demo's $test")
        self.assertEqual(opts["MYS_START"], "2026-12-12T09:00:00")

    def test_frozen_app_day_rollover(self):
        opts = self.settings(self.app_command, datetime(2026, 12, 31, 17, 30), "17:15")
        self.assertEqual(opts["MYS_PROGRAM"], self.app_command[0])
        self.assertEqual(opts["MYS_ARGS"], "--auto")
        self.assertEqual(opts["MYS_CWD"], r"F:\签到 工具")
        self.assertEqual(opts["MYS_START"], "2027-01-01T17:15:00")

    @patch("win_schedule.subprocess.run")
    def test_invalid_inputs_never_launch_powershell(self, run):
        for invalid in ("24:00", "10:60", "9:01", "09:03:00", "a9:00", None):
            with self.subTest(time=invalid), self.assertRaises(RuntimeError):
                schedule.install(self.app_command, invalid)
        for command in ([], ["not-absolute"], [None], [self.app_command[0], "bad\0arg"]):
            with self.subTest(command=command), self.assertRaises(RuntimeError):
                schedule.install(command)
        run.assert_not_called()

    @patch("win_schedule.subprocess.run")
    def test_powershell_receives_data_separately(self, run):
        run.return_value.returncode = 0
        schedule.install(self.script_command)
        args, kwargs = run.call_args
        self.assertNotIn(self.script_command[1], args[0][-1])
        self.assertIn(self.script_command[1], kwargs["env"]["MYS_ARGS"])
        self.assertFalse(kwargs.get("shell", False))
        self.assertIn("-NonInteractive", args[0])
        if os.name == "nt":
            self.assertEqual(kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    @patch("win_schedule.subprocess.run")
    def test_status_and_uninstall(self, run):
        run.return_value.returncode = 10
        self.assertFalse(schedule.is_installed())
        run.return_value.returncode = 0
        self.assertTrue(schedule.is_installed())
        schedule.uninstall()
        script = run.call_args.args[0][-1]
        self.assertIn("if ($existing)", script)
        self.assertIn("DeleteTask($name, 0)", script)
        self.assertIn("$user.User.Value", script)
        self.assertNotIn("RegisterTaskDefinition", script)

    @patch("win_schedule.subprocess.run")
    def test_errors(self, run):
        run.return_value.returncode = 11
        with self.assertRaisesRegex(RuntimeError, "同名"):
            schedule.uninstall()
        run.return_value.returncode = 1
        with self.assertRaisesRegex(RuntimeError, "权限"):
            schedule.is_installed()
        run.side_effect = subprocess.TimeoutExpired("powershell", 20)
        with self.assertRaisesRegex(RuntimeError, "超时"):
            schedule.install(self.app_command)
        run.side_effect = FileNotFoundError()
        with self.assertRaisesRegex(RuntimeError, "PowerShell"):
            schedule.is_installed()

    @unittest.skipUnless(os.name == "nt", "requires Windows Task Scheduler COM")
    def test_in_memory_definition_only(self):
        # Inspect a new, unregistered COM object. No calls to Register* or Delete*.
        opts = self.settings(self.script_command, datetime(2026, 12, 11, 3, 0))
        inspect = r"""
if ($task.Principal.UserId -ne $user.Name -or $task.Principal.LogonType -ne 3) { exit 12 }
if ($task.Principal.RunLevel -ne 0 -or $login.UserId -ne $user.Name) { exit 13 }
if ($login.Delay -ne 'PT30S' -or $daily.DaysInterval -ne 1) { exit 14 }
if ($daily.StartBoundary -ne $env:MYS_START -or $task.Triggers.Count -ne 2) { exit 15 }
if ($task.Settings.DisallowStartIfOnBatteries -or $task.Settings.StopIfGoingOnBatteries) { exit 16 }
if (-not $task.Settings.StartWhenAvailable -or $task.Settings.MultipleInstances -ne 2) { exit 17 }
if ($action.Path -ne $env:MYS_PROGRAM -or $action.Arguments -ne $env:MYS_ARGS) { exit 18 }
if ($action.WorkingDirectory -ne $env:MYS_CWD -or -not $task.XmlText) { exit 19 }
"""
        self.assertTrue(schedule._run(schedule._CONNECT + schedule._DEFINITION + inspect, **opts))


if __name__ == "__main__":
    unittest.main()
