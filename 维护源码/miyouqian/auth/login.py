# -*- coding: utf-8 -*-
"""扫码登录与凭证刷新。"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any

from .. import constants as c
from ..core import cookies, crypto
from ..core import device as devicelib
from ..core.http import ApiClient


class _QrRefreshed(Exception):
    pass


# 通行证换票接口的 token 类型
TOKEN_TYPE_STOKEN = 1
TOKEN_TYPE_LTOKEN = 2
TOKEN_TYPE_COOKIE_TOKEN = 4
_LIFECYCLE_ID = str(uuid.uuid4())


class PassportLogin:
    def __init__(self, client: ApiClient, device: dict[str, Any]) -> None:
        self.client = client
        self.device = device
        self.device_id = str(device.get("id") or "")
        # 没有 fp 就是空串，各个请求头据此省略 x-rpc-device_fp，不拿随机串顶替
        self.device_fp = devicelib.effective_fp(device)
        self.device_model = devicelib.device_model(device)
        self.device_name = devicelib.device_name(device)

    def _fp_header(self) -> dict[str, str]:
        return {"x-rpc-device_fp": self.device_fp} if self.device_fp else {}

    def get_additional_tokens(self, stoken: str, mid: str) -> dict[str, str]:
        """用 v2 stoken 换 ltoken_v2（365 天）和 cookie_token_v2（48 小时）。"""
        ltoken = self._exchange_token(stoken, mid, TOKEN_TYPE_LTOKEN, "ltoken_v2")
        cookie_token = self._exchange_token(stoken, mid, TOKEN_TYPE_COOKIE_TOKEN, "cookie_token_v2")
        return {"ltoken": ltoken, "cookie_token": cookie_token}

    def _exchange_headers(self, body: str) -> dict[str, str]:
        return {
            "content-type": "application/json",
            "DS": crypto.ds_exchange(body),
            "user-agent": devicelib.mobile_ua(self.device),
            "x-rpc-app_version": c.BBS_VERSION,
            "x-rpc-client_type": "2",
            "x-rpc-app_id": c.PASSPORT_APP_ID,
            "x-rpc-device_id": self.device_id,
            **self._fp_header(),
            "x-rpc-device_name": self.device_name,
            "x-rpc-device_model": self.device_model,
            "x-rpc-game_biz": "bbs_cn",
            "x-rpc-sdk_version": c.PASSPORT_SDK_VERSION,
            "x-rpc-account_version": c.PASSPORT_SDK_VERSION,
            "x-rpc-lifecycle_id": _LIFECYCLE_ID,
        }

    def _exchange_token(self, stoken: str, mid: str, token_type: int, label: str) -> str:
        body = json.dumps(
            {"dst_token_type": token_type, "src_token": {"token": stoken, "token_type": TOKEN_TYPE_STOKEN}, "mid": mid},
            separators=(",", ":"),
        )
        data = self.client.post_json(c.TOKEN_EXCHANGE_URL, content=body, headers=self._exchange_headers(body))
        ensure_ok(data, f"stoken 换 {label} 失败")
        token = str(((data.get("data") or {}).get("token") or {}).get("token") or "")
        if not token:
            raise RuntimeError(f"stoken 换 {label} 失败: 接口未返回 token")
        return token


class QRLogin(PassportLogin):
    def fetch(self) -> tuple[str, str]:
        body = "{}"
        data = self.client.post_json(
            c.QRCODE_FETCH_URL,
            json={},
            headers=self._headers(body),
        )
        ensure_ok(data, "生成二维码失败")
        url = str(data.get("data", {}).get("url", ""))
        ticket = str(data.get("data", {}).get("ticket", ""))
        if not url or not ticket:
            raise RuntimeError("二维码接口未返回 url/ticket")
        return url, ticket

    def wait(self, ticket: str, timeout: int = 120, cancel: threading.Event | None = None, on_status=None) -> dict[str, str]:
        started = time.time()
        last_status = ""
        while time.time() - started < timeout:
            if cancel is not None and cancel.is_set():
                raise _QrRefreshed()
            body = json.dumps({"ticket": ticket}, separators=(",", ":"))
            data = self.client.post_json(
                c.QRCODE_QUERY_URL,
                json={"ticket": ticket},
                headers=self._headers(body),
            )
            ensure_ok(data, "查询二维码状态失败")
            status_data = data.get("data", {})
            status = str(status_data.get("status", ""))
            if status != last_status:
                if on_status:
                    on_status(status)
                last_status = status
            if status == "Confirmed":
                user_info = status_data.get("user_info", {})
                mid = str(user_info.get("mid") or "")
                aid = str(user_info.get("aid") or "")
                tokens = status_data.get("tokens", [])
                stoken = str(tokens[0].get("token") or "") if tokens else ""
                if not stoken or not mid or not aid:
                    raise RuntimeError("扫码结果缺少 stoken/mid/aid")
                return {"stoken": stoken, "mid": mid, "stuid": aid}
            if cancel is not None:
                cancel.wait(2)
            else:
                time.sleep(2)
        raise TimeoutError("扫码登录超时")

    def _headers(self, body: str) -> dict[str, str]:
        return {
            "User-Agent": c.PASSPORT_APP_UA,
            "Accept": "*/*",
            "Accept-Language": "zh-cn",
            "x-rpc-client_type": "3",
            "x-rpc-app_version": c.PASSPORT_APP_VERSION,
            "x-rpc-device_id": self.device_id,
            **self._fp_header(),
            "x-rpc-game_biz": "bbs_cn",
            "x-rpc-app_id": c.PASSPORT_APP_ID,
            "x-rpc-sdk_version": c.PASSPORT_APP_VERSION,
            "x-rpc-device_model": self.device_model,
            "x-rpc-device_name": self.device_name,
            "x-rpc-account_version": c.PASSPORT_APP_VERSION,
            "DS": crypto.ds_x4(body=body),
            "Content-Type": "application/json; charset=UTF-8",
        }


def refresh_cookie_token(client: ApiClient, account: dict[str, Any], device: dict[str, Any] | None = None) -> bool:
    """用 v2 stoken 重新换一组 V2 凭证并重建整条 cookie，旧版 V1 cookie 也顺带迁成 V2。

    v1 stoken 换不了 V2 凭证，只能重新扫码登录。"""
    cookie = str(account.get("cookie") or "")
    stoken = str(account.get("stoken") or "")
    mid = str(account.get("mid") or cookies.guess_mid(cookie))
    uid = str(account.get("stuid") or cookies.guess_uid(cookie))
    if not stoken.startswith("v2_") or not mid or not uid:
        return False
    try:
        tokens = PassportLogin(client, device or {}).get_additional_tokens(stoken, mid)
    except Exception:
        return False
    account["cookie"] = cookies.build_cookie(uid, mid, tokens["ltoken"], tokens["cookie_token"])
    return True


def ensure_ok(data: dict[str, Any], message: str) -> None:
    if data.get("retcode") != 0:
        raise RuntimeError(message)
