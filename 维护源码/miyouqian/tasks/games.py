# -*- coding: utf-8 -*-
"""国内游戏社区签到。"""

from __future__ import annotations

from typing import Any, Callable

from .. import constants as c
from ..core import crypto
from ..core import device as devicelib
from ..core.http import ApiClient


class GameCheckin:
    def __init__(
        self,
        client: ApiClient,
        config: dict[str, Any],
        account: dict[str, Any],
        emit: Callable[[str], None] | None = None,
    ) -> None:
        self.client = client
        self.config = config
        self.account = account
        self.device = config["device"]
        self.emit = emit

    def _headers(self, game: dict[str, Any]) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "DS": crypto.ds(web=True),
            "x-rpc-channel": "miyousheluodi",
            "Origin": "https://act.mihoyo.com",
            "x-rpc-app_version": c.BBS_VERSION,
            "User-Agent": devicelib.mobile_ua(self.device),
            "x-rpc-client_type": "5",
            "Referer": "https://act.mihoyo.com/",
            "Accept-Language": "zh-CN,en-US;q=0.8",
            "X-Requested-With": "com.mihoyo.hyperion",
            "Cookie": str(self.account.get("cookie") or ""),
            "x-rpc-device_id": str(self.device["id"]),
        }
        headers.update(game.get("extra_headers") or {})
        return headers
