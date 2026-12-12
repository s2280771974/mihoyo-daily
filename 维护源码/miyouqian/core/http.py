"""仅向已列出的官方地址发送请求，禁用重定向及隐式代理。"""
import httpx
from .. import constants as c

_ENDPOINTS = {c.QRCODE_QUERY_URL, c.QRCODE_FETCH_URL, c.TOKEN_EXCHANGE_URL, c.ACCOUNT_ROLES_URL}
for item in c.GAMES.values():
    _ENDPOINTS.update([item["info_url"], item["sign_url"]])


class ApiError(RuntimeError):
    pass


class ApiClient:
    def __init__(self, timeout=12, *, transport=None):
        self._client = httpx.Client(timeout=timeout, transport=transport, trust_env=False,
                                    follow_redirects=False)

    def get_json(self, url, **kwargs):
        return self._request("GET", url, **kwargs)

    def post_json(self, url, **kwargs):
        return self._request("POST", url, **kwargs)

    def _request(self, method, url, **kwargs):
        if url not in _ENDPOINTS:
            raise ApiError("地址不在许可范围")
        params = kwargs.pop("params", {})
        target = httpx.URL(url).copy_merge_params(params)
        try:
            response = self._client.request(method, target, **kwargs)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise ApiError("请求失败") from None
        if not isinstance(data, dict):
            raise ApiError("响应异常")
        return data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._client.close()
