# -*- coding: utf-8 -*-
"""接口常量与业务映射。"""

from typing import Any

BBS_VERSION = "2.106.2"
QR_LOGIN_VERSION = "2.102.1"
PASSPORT_APP_VERSION = "2.90.1"
PASSPORT_SDK_VERSION = "2.44.0"

# K2，必须和 BBS_VERSION 配套；不匹配时分享接口会返回 -10001 invalid request
BBS_SALT = "f70f2a3fb531ea0960674df467b5ee4c"
BBS_WEB_SALT = "G1ktdwFL4IyGkHuuWSmz0wUe9Db9scyK"
BBS_X6_SALT = "t0qEgfub6cvueAPgR5m9aQWWVciEer7v"
PASSPORT_X4_SALT = "xV8v4Qu54lUKrEYFZkJhB8cuOh9Asafs"
PASSPORT_APP_SALT = "dDIQHbKOdaPaLuvQKVzUzqdeCaxjtaPV"
PASSPORT_EXCHANGE_SALT = "JwYDpKvLj6MrMqqYU6jTKF17KNO2PXoS"

PASSPORT_APP_ID = "bll8iq97cem8"
QRCODE_APP_APP_ID = "ddxf5dufpuyo"

TAKUMI_API = "https://api-takumi.mihoyo.com"
BBS_API = "https://bbs-api.miyoushe.com"
PASSPORT_API = "https://passport-api.mihoyo.com"
ZZZ_ACT_API = "https://act-nap-api.mihoyo.com"

ACCOUNT_ROLES_URL = f"{TAKUMI_API}/binding/api/getUserGameRolesByCookie"


def luna_endpoints(api: str, signgame: str) -> dict[str, Any]:
    """签到接口按游戏分路径（/event/luna/<signgame>/...），还必须带同名的 x-rpc-signgame 头。

    旧的不带游戏段的 /event/luna/... 正在灰度下线，部分账号会返回 -500001。"""
    base = f"{api}/event/luna/{signgame}"
    return {
        "home_url": f"{base}/home?lang=zh-cn",
        "info_url": f"{base}/info?lang=zh-cn",
        "sign_url": f"{base}/sign",
        "extra_headers": {"x-rpc-signgame": signgame},
    }


QRCODE_FETCH_URL = f"{PASSPORT_API}/account/ma-cn-passport/app/createQRLogin"
QRCODE_QUERY_URL = f"{PASSPORT_API}/account/ma-cn-passport/app/queryQRLoginStatus"
TOKEN_EXCHANGE_URL = f"{PASSPORT_API}/account/ma-cn-session/app/exchange"

WEBVIEW_CHROME_VERSION = "103.0.5060.129"

PASSPORT_APP_UA = f"Mozilla/5.0 miHoYoBBS/{PASSPORT_APP_VERSION} Capture/2.2.0"

GAMES = {
    "genshin": {
        "name": "原神",
        "role": "旅行者",
        "game_biz": "hk4e_cn",
        "act_id": "e202311201442471",
        **luna_endpoints(TAKUMI_API, "hk4e"),
    },
    "zzz": {
        "name": "绝区零",
        "role": "绳匠",
        "game_biz": "nap_cn",
        "act_id": "e202406242138391",
        **luna_endpoints(ZZZ_ACT_API, "zzz"),
    },
    "planet": {
        "name": "星布谷地",
        "role": "种星人",
        "game_biz": "hyg_cn",
        "act_id": "e202611241658231",
        **luna_endpoints(TAKUMI_API, "hyg"),
        "sign_url": f"{TAKUMI_API}/event/luna/hyg/sign?lang=zh-cn",
    },
}
