"""Orchestration shared by the window and the Windows scheduled task."""
from __future__ import annotations

import msvcrt
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import local_vault
import win_schedule
from checkin import UserError, execute, GAMES

CN = timezone(timedelta(hours=8))
TITLES = {"genshin": "签到福利", "zzz": "签到", "planet": "每日签到"}
OK = {"already", "done"}


def day():
    return datetime.now(CN).date().isoformat()


def command():
    path = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        return [str(path), "--auto"]
    return [str(path.with_name("pythonw.exe")), str(Path(__file__).with_name("main.py").resolve()), "--auto"]


def defaults():
    return {"games": list(GAMES), "auto": False, "time": "09:00", "history": {}}


def safe_error(exc):
    if isinstance(exc, (UserError, local_vault.VaultError)):
        return str(exc)
    return "操作未完成，请检查网络或稍后重试。"


class Store:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder is not None else Path(os.environ["LOCALAPPDATA"]) / "MiyousheDaily"
        self.path = self.folder / "profile.dat"

    @contextmanager
    def lock(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            handle = (self.folder / "run.lock").open("a+b")
        except OSError:
            raise UserError("无法访问本地数据目录，请检查权限。") from None
        with handle:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise UserError("已有任务在运行，请稍后再试。") from None
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

    def read(self):
        return local_vault.load(self.path) or defaults()

    def login(self, session):
        with self.lock():
            data = self.read()
            original = data
            old_user = data.get("session", {}).get("account", {}).get("stuid")
            if old_user != session["account"]["stuid"]:
                if data["auto"]:
                    self._schedule(False, data["time"])
                data = defaults()
            else:
                today = day()
                records = data["history"].get(today, {})
                for key in list(records):
                    if records[key]["code"] == "login":
                        del records[key]
                if not records:
                    data["history"].pop(today, None)
            data["session"] = session
            try:
                local_vault.save(self.path, data)
            except local_vault.VaultError:
                if data is not original and original["auto"]:
                    self._schedule(True, original["time"])
                raise

    @staticmethod
    def _schedule(enabled, when):
        try:
            if enabled:
                win_schedule.install(command(), when)
            else:
                win_schedule.uninstall()
        except RuntimeError as exc:
            raise UserError(str(exc)) from None

    def configure(self, selected, enabled, when):
        with self.lock():
            data = self.read()
            if "session" not in data:
                raise UserError("请先扫码登录。")
            games = [key for key in GAMES if key in selected]
            if not games:
                raise UserError("请至少选择一款游戏。")
            changed = enabled or data["auto"]
            if changed:
                self._schedule(enabled, when)
            try:
                local_vault.save(self.path, {**data, "games": games, "auto": enabled, "time": when})
            except local_vault.VaultError:
                if changed:
                    self._schedule(data["auto"], data["time"])
                raise

    def clear(self):
        with self.lock():
            try:
                data = self.read()
            except local_vault.VaultError:
                data = {"auto": True}
            local_vault.clear(self.path)
            try:
                if data["auto"]:
                    self._schedule(False, data.get("time", ""))
            except UserError:
                raise UserError("已清除本地账号。移除计划失败，可在 Windows 任务计划程序中删除 MiyousheDaily 任务。") from None

    def run(self, *, auto=False, read_only=False, progress=None, runner=execute):
        with self.lock():
            data = self.read()
            if auto and (not data["auto"] or datetime.now().strftime("%H:%M") < data["time"]):
                return {}
            if "session" not in data:
                raise UserError("请先扫码登录。")
            today = day()
            past = data["history"].get(today, {})
            keys = [key for key in data["games"] if key in GAMES and
                    (not auto or past.get(key, {}).get("code") not in OK)]
            if not keys:
                return {}
            results = {}

            def store_result(key, result):
                if today != day():
                    raise UserError("已跨过北京时间零点，请重新检查今日状态。")
                row = {"code": result.code, "detail": result.detail,
                       "role": result.role,
                       "at": datetime.now().strftime("%H:%M"),
                       "action": "查询" if read_only else ("自动" if auto else "手动")}
                results[key] = row
                history = data["history"]
                history.setdefault(today, {})[key] = row
                data["history"] = {d: history[d] for d in sorted(history)[-14:]}
                local_vault.save(self.path, data)
                if progress:
                    progress(key, row)

            runner(data["session"], keys, store_result, read_only=read_only)
            return results


def auto_run(store, alert):
    try:
        rows = store.run(auto=True)
        problems = [f"{GAMES[key]['name']}　{row['detail']}" for key, row in rows.items()
                    if row["code"] not in OK]
        if not problems:
            return 0
        message = "以下签到需要你处理\n\n" + "\n".join(problems)
    except Exception as exc:
        message = safe_error(exc)
    alert(message)
    return 1
