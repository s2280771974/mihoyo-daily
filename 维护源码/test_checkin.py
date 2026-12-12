"""Exercise the real request/response code with in-memory replies only."""
import json
import unittest
from threading import Event
from unittest.mock import patch

import httpx

import checkin
from miyouqian import constants
from miyouqian.core.http import ApiClient, ApiError


def ok(**data):
    return {"retcode": 0, "data": data}


def roles(*uids):
    return ok(list=[{"game_uid": uid, "region": "test_region"} for uid in uids])


ONE = roles("101")
PENDING = ok(is_sign=False)
SIGNED = ok(is_sign=True)
QR = ok(url="https://example.invalid/test-qr", ticket="test-ticket")


class OfflineTests(unittest.TestCase):
    def setUp(self):
        # Fail closed even if a future code path forgets to inject the client.
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request",
                                       side_effect=AssertionError("unexpected network access")))
        self.session = {"device": {"id": "test-device"}, "account": {"cookie": "test=session"}}

    def factory(self, *replies):
        self.calls = []
        queue = iter(replies)

        def respond(request):
            self.calls.append(request)
            response = next(queue, None)
            self.assertIsNotNone(response, f"Unexpected request: {request.method} {request.url.path}")
            if isinstance(response, Exception):
                raise response
            if isinstance(response, httpx.Response):
                return response
            return httpx.Response(200, json=response)

        return lambda: ApiClient(transport=httpx.MockTransport(respond))

    def run_games(self, *replies, keys=("planet",), read_only=False):
        results = {}
        checkin.execute(self.session, keys, results.__setitem__, read_only=read_only,
                        client_factory=self.factory(*replies), delay=0)
        self.assertEqual(list(results), list(keys))
        self.assertEqual(len(self.calls), len(replies))
        return list(results.values())


class RewardsTests(OfflineTests):
    def test_game_routes_and_confirmation(self):
        takumi = "api-takumi.mihoyo.com"
        routes = {
            "genshin": (takumi, "hk4e_cn", "hk4e", "e202311201442471"),
            "zzz": ("act-nap-api.mihoyo.com", "nap_cn", "zzz", "e202406242138391"),
            "planet": (takumi, "hyg_cn", "hyg", "e202611241658231"),
        }
        results = self.run_games(*([ONE, PENDING, ok(), SIGNED] * 3), keys=list(routes))
        self.assertEqual(results, [checkin.DONE] * 3)
        for i, (host, biz, tag, activity) in enumerate(routes.values()):
            lookup, before, submit, after = self.calls[i * 4:i * 4 + 4]
            self.assertEqual(lookup.method, "GET")
            self.assertEqual(str(lookup.url), f"{constants.ACCOUNT_ROLES_URL}?game_biz={biz}")
            params = {"uid": "101", "region": "test_region", "act_id": activity}
            for query in (before, after):
                self.assertEqual(query.method, "GET")
                self.assertEqual(query.url.host, host)
                self.assertEqual(query.url.path, f"/event/luna/{tag}/info")
                self.assertEqual(dict(query.url.params), {**params, "lang": "zh-cn"})
            self.assertEqual(submit.method, "POST")
            suffix = "?lang=zh-cn" if tag == "hyg" else ""
            self.assertEqual(str(submit.url), f"https://{host}/event/luna/{tag}/sign{suffix}")
            self.assertEqual(json.loads(submit.content), params)
            for req in (before, submit, after):
                self.assertEqual(req.headers["x-rpc-signgame"], tag)
                self.assertEqual(req.headers["cookie"], "test=session")

    def test_already_signed_and_concurrent_sign(self):
        self.assertEqual(self.run_games(ONE, SIGNED), [checkin.ALREADY])
        self.assertEqual(self.run_games(ONE, PENDING, {"retcode": -5003}), [checkin.ALREADY])

    def test_no_post_without_unambiguous_eligibility(self):
        for replies, expected in (
            ([roles()], checkin.NO_ROLE),
            ([ok(list="unexpected")], checkin.INVALID),
            ([roles("bad")], checkin.INVALID),
            ([ok(list=[dict(ONE["data"]["list"][0], game_biz="nap_cn")])], checkin.INVALID),
            ([ONE, ok(first_bind=True, is_sign=False)], checkin.FIRST),
            ([ONE, ok()], checkin.INVALID),
            ([ONE, ok(is_sign="false")], checkin.INVALID),
            ([ONE, httpx.ReadTimeout("test")], checkin.NETWORK),
        ):
            with self.subTest(replies=replies):
                self.assertEqual(self.run_games(*replies), [expected])
                self.assertTrue(all(r.method == "GET" for r in self.calls))

    def test_query_mode_checks_all_roles_without_claiming(self):
        result, = self.run_games(roles("101", "102"), SIGNED, PENDING, read_only=True)
        self.assertEqual(result.code, "pending")
        self.assertIn("1/2", result.detail)
        self.assertTrue(all(r.method == "GET" for r in self.calls))

    def test_multiple_roles_submit_only_for_eligible_role(self):
        result, = self.run_games(roles("101", "102", "103"), SIGNED, PENDING, ok(), SIGNED, SIGNED)
        self.assertTrue(result.ok)
        self.assertEqual([json.loads(r.content)["uid"] for r in self.calls if r.method == "POST"],
                         ["102"])

    def test_server_success_without_confirmation_is_unknown(self):
        self.assertEqual(self.run_games(ONE, PENDING, ok(), PENDING), [checkin.UNKNOWN])
        self.assertEqual(self.run_games(ONE, PENDING, ok(), httpx.ReadTimeout("test")),
                         [checkin.UNKNOWN])

    def test_timeout_after_submit_only_rechecks(self):
        for status, expected in [(SIGNED, checkin.DONE), (PENDING, checkin.UNKNOWN)]:
            with self.subTest(status=status):
                result, = self.run_games(ONE, PENDING, httpx.ReadTimeout("test"), status)
                self.assertEqual(result, expected)
                self.assertEqual([r.method for r in self.calls], ["GET", "GET", "POST", "GET"])

    def test_login_or_captcha_pauses_other_games(self):
        for replies, code in (
            ([{"retcode": -100}], "login"),
            ([ONE, {"retcode": -1, "message": "请重新登录"}], "login"),
            ([ONE, PENDING, {"retcode": -100}], "login"),
            ([ONE, PENDING, ok(success=1)], "verify"),
            ([ONE, PENDING, ok(gt_result={"challenge": "test"})], "verify"),
            ([ONE, {"retcode": -1, "message": "需要验证"}], "verify"),
        ):
            with self.subTest(replies=replies):
                results = self.run_games(*replies, keys=("planet", "genshin", "zzz"))
                self.assertEqual([result.code for result in results], [code] * 3)

    def test_server_message_not_displayed_and_other_game_still_runs(self):
        error = {"retcode": -19, "message": "test-private-detail"}
        first, second = self.run_games(error, ONE, SIGNED, keys=("zzz", "planet"))
        self.assertFalse(first.ok)
        self.assertNotIn(error["message"], first.detail)
        self.assertEqual(second, checkin.ALREADY)

    def test_no_offsite_requests_or_redirects(self):
        redirect = httpx.Response(302, headers={"Location": "https://example.invalid/"})
        with self.factory(redirect)() as client:
            with self.assertRaises(ApiError):
                client.get_json("https://example.invalid/")
            self.assertFalse(self.calls)
            with self.assertRaises(ApiError):
                client.get_json(constants.ACCOUNT_ROLES_URL)
            self.assertEqual(len(self.calls), 1)


class LoginTests(OfflineTests):
    def test_scan_confirm_refresh_then_read_status(self):
        cancel = Event()
        urls, states = [], []
        confirmed = ok(status="Confirmed", user_info={"aid": "123", "mid": "test-mid"},
                       tokens=[{"token": "v2_test"}])
        client = self.factory(QR, ok(status="Init"), ok(status="Scanned"), confirmed,
                              ok(token={"token": "test-lt"}), ok(token={"token": "test-ct"}))
        with patch.object(cancel, "wait", return_value=False):
            self.session = checkin.scan(cancel, urls.append, states.append,
                                        previous_device={"id": "test-device"}, client_factory=client)
        self.assertEqual(urls, [QR["data"]["url"]])
        self.assertEqual(states, ["Init", "Scanned", "Confirmed"])
        self.assertEqual(self.session["device"]["id"], "test-device")
        self.assertEqual(self.session["account"]["stuid"], "123")
        self.assertIn("cookie_token_v2=test-ct", self.session["account"]["cookie"])
        self.assertEqual([str(r.url) for r in self.calls], [constants.QRCODE_FETCH_URL] +
                         [constants.QRCODE_QUERY_URL] * 3 + [constants.TOKEN_EXCHANGE_URL] * 2)
        self.assertEqual(json.loads(self.calls[1].content), {"ticket": "test-ticket"})
        result, = self.run_games(ok(token={"token": "new-lt"}), ok(token={"token": "new-ct"}),
                                 ONE, PENDING, read_only=True)
        self.assertEqual(result.code, "pending")
        self.assertIn("cookie_token_v2=new-ct", self.calls[-1].headers["cookie"])
        self.assertNotIn("v2_test", self.calls[-1].headers["cookie"])
        self.assertEqual([r.method for r in self.calls], ["POST", "POST", "GET", "GET"])

    def test_cancelled_scan_does_not_exchange_credentials(self):
        cancel = Event()
        result = checkin.scan(cancel, lambda _: cancel.set(), self.fail, client_factory=self.factory(QR))
        self.assertIsNone(result)
        self.assertEqual(len(self.calls), 1)

    def test_failed_scan_does_not_show_server_message(self):
        error = {"retcode": -1, "message": "test-private-detail"}
        with self.assertRaises(checkin.UserError) as raised:
            checkin.scan(Event(), self.fail, self.fail, client_factory=self.factory(error))
        self.assertNotIn(error["message"], str(raised.exception))


if __name__ == "__main__":
    unittest.main()
