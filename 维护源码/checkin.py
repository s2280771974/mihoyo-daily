"""User-initiated QR sign-in and daily game rewards for one CN account."""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from threading import Event

from miyouqian.auth.login import QRLogin, refresh_cookie_token
from miyouqian.constants import ACCOUNT_ROLES_URL, GAMES
from miyouqian.core import cookies, device
from miyouqian.core.http import ApiClient, ApiError
from miyouqian.tasks.games import GameCheckin


class UserError(RuntimeError):
    """Only local, safe messages should reach the UI."""


def scan(cancel: Event, on_qr, on_status, previous_device=None, client_factory=ApiClient):
    settings = {"device": dict(previous_device or {})}
    device.normalize_device(settings)
    profile = settings["device"]
    try:
        with client_factory() as client:
            login = QRLogin(client, profile)
            url, ticket = login.fetch()
            if cancel.is_set():
                return None
            on_qr(url)
            account = login.wait(ticket, cancel=cancel, on_status=on_status)
            if cancel.is_set():
                return None
            keys = login.get_additional_tokens(account["stoken"], account["mid"])
            account["cookie"] = cookies.build_cookie(
                account["stuid"], account["mid"], keys["ltoken"], keys["cookie_token"]
            )
            return None if cancel.is_set() else {"device": profile, "account": account}
    except Exception as exc:
        if cancel.is_set():
            return None
        if isinstance(exc, TimeoutError):
            raise UserError("二维码已过期，请刷新后重新扫码。") from None
        if isinstance(exc, ApiError):
            raise UserError("连接米游社失败，请检查网络后重试。") from None
        raise UserError("登录未完成，请在米游社确认或重新扫码。") from None


@dataclass(frozen=True)
class Result:
    code: str
    detail: str
    role: str = field(default="", compare=False)

    @property
    def ok(self):
        return self.code in {"done", "already"}


LOGIN = Result("login", "登录已失效，请重新扫码")
VERIFY = Result("verify", "请在米游社 App 完成验证")
UNKNOWN = Result("unknown", "结果未确认，请到米游社查看")
NETWORK = Result("network", "连接失败，请检查网络")
INVALID = Result("error", "未识别签到状态，请到米游社查看")
FIRST = Result("first", "首次绑定，请在 App 签到一次")
NO_ROLE = Result("empty", "没有找到绑定角色")
DONE = Result("done", "签到成功")
ALREADY = Result("already", "今天已签到")


def problem(reply: dict) -> Result | None:
    code = reply.get("retcode")
    if code == -100:
        return LOGIN
    data = reply.get("data")
    if isinstance(data, dict) and (data.get("success") == 1 or data.get("gt_result")):
        return VERIFY
    if code == 0:
        return None
    message = str(reply.get("message", ""))
    if "登录" in message or "登陆" in message:
        return LOGIN
    if "验证" in message:
        return VERIFY
    if type(code) is int:
        return Result("error", f"米游社返回错误 {code}")
    return INVALID


class RewardClient(GameCheckin):
    """Check before submitting, verify after submitting. Never solve challenges."""

    def __init__(self, client, session):
        super().__init__(client, session, session["account"])

    def status(self, game, params):
        reply = self.client.get_json(game["info_url"], params=params, headers=self._headers(game))
        issue = problem(reply)
        if issue:
            return issue
        info = reply.get("data")
        if not isinstance(info, dict):
            return INVALID
        if info.get("is_sign") is True:
            return ALREADY
        if info.get("first_bind"):
            return FIRST
        if info.get("is_sign") is not False:
            return INVALID
        return None

    def one_role(self, game, role, *, read_only=False):
        if not isinstance(role, dict) or role.get("game_biz", game["game_biz"]) != game["game_biz"]:
            return INVALID
        uid, region = role.get("game_uid"), role.get("region")
        if not str(uid).isdecimal() or not isinstance(region, str) or not region.strip():
            return INVALID
        params = {"act_id": game["act_id"], "region": region, "uid": uid}
        before = self.status(game, params)
        if before:
            return before
        if read_only:
            return Result("pending", "今天还未签到")
        try:
            reply = self.client.post_json(game["sign_url"], json=params, headers=self._headers(game))
            if reply.get("retcode") == -5003:
                return ALREADY
            issue = problem(reply)
            if issue:
                return issue
        except ApiError:
            # A timed-out POST may already have succeeded. Only query status again.
            pass
        try:
            confirmed = self.status(game, params)
        except ApiError:
            return UNKNOWN
        if confirmed == ALREADY:
            return DONE
        return confirmed or UNKNOWN

    def game(self, key, *, read_only=False):
        game = GAMES[key]
        reply = self.client.get_json(ACCOUNT_ROLES_URL, params={"game_biz": game["game_biz"]},
                                     headers=self._headers(game))
        issue = problem(reply)
        if issue:
            return issue
        data = reply.get("data")
        roles = data.get("list") if isinstance(data, dict) else None
        if not isinstance(roles, list):
            return INVALID
        if not roles:
            return NO_ROLE
        results = []
        for role in roles:
            try:
                result = self.one_role(game, role, read_only=read_only)
            except ApiError:
                result = NETWORK
            if result in (LOGIN, VERIFY):
                return result
            results.append(result)
        if len(results) == 1:
            role = roles[0]
            uid = str(role.get("game_uid", "")) if isinstance(role, dict) else ""
            badge = f"UID •••• {uid[-4:]}" if len(uid) > 4 and uid.isdecimal() else ""
            return replace(results[0], role=badge)
        complete = sum(r.ok for r in results)
        failed = next((r for r in results if not r.ok), None)
        if failed:
            return Result(failed.code, f"{complete}/{len(results)} 个角色已签，{failed.detail}")
        code = "done" if DONE in results else "already"
        return Result(code, f"{complete} 个角色均已签到")


def execute(session, keys, on_result, *, read_only=False, client_factory=ApiClient, delay=1.0):
    """Dispatch only selected games. No persistence, notifications or other tasks here."""
    with client_factory() as client:
        account = session["account"]
        # Use the in-memory client session even if proactive renewal is temporarily unavailable.
        refresh_cookie_token(client, account, session["device"])
        api = RewardClient(client, session)
        stopped = None
        for index, key in enumerate(keys):
            if not stopped and index:
                time.sleep(delay)
            try:
                result = stopped or api.game(key, read_only=read_only)
            except ApiError:
                result = NETWORK
            except (KeyError, ValueError, TypeError, AttributeError):
                result = INVALID
            if result == LOGIN:
                stopped = LOGIN
            elif result == VERIFY:
                stopped = Result("verify", "已暂停，请先在 App 验证")
            on_result(key, result)
