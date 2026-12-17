"""PR-A matrix: SIM fully operational, LIVE structurally impossible, kill switch local.

Offline only: every provider GET and POST is an ``httpx.MockTransport`` and the direct
provider HTTPS reader is patched where reached. Nothing here reaches the network,
a provider account or a real-money venue.

Sources for the semantics (MASTER CONTROL #88, Simmer Support 15/12/2026):
* ``trading_paused`` does not block SIM BUY/SELL nor SIM automatic exits;
* ``GET /api/sdk/settings`` ``sdk_real_trading_enabled`` is the real-money flag
  and must be exactly ``false``;
* ``/api/sdk/agents/me`` ``real_trading_enabled`` only means "claimed".
"""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

import httpx

from simmer_master.execution.sim_kill_switch import AutomationKillSwitch, main as kill_switch_main
from simmer_master.execution.sim_order import (
    Order, ProviderSimPost, SimOrders, SimPost, parse_sim_operator_config,
)
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal


AGENT = "fixture-agent"
STRATEGY = "fixture-strategy"
MARKET = "fixture-market"
TRADE_URL = "https://api.simmer.markets/api/sdk/trade"


def args(action="buy", quantity="1.25", key="pr-a-matrix-order-0001", venue="sim", dry_run=False):
    field = "amount" if action == "buy" else "shares"
    return {"market_id": MARKET, "side": "yes", "action": action, "venue": venue,
            "dry_run": dry_run, "idempotency_key": key, field: quantity}


def receipt_for(request):
    sent = json.loads(request.content)
    body = {field: sent[field] for field in ("market_id", "side", "action", "venue", "dry_run")}
    body.update(success=True, trade_id="trade-" + sent["idempotency_key"][-8:], new_price=0.5,
                fill_status="filled")
    if sent["action"] == "buy":
        body.update(shares_bought=2, cost=sent["amount"])
    else:
        body.update(shares_sold=sent["shares"])
    return httpx.Response(200, json=body)


class ProviderFixture:
    """Mocked provider: three preflight GETs plus the SIM trade POST."""

    def __init__(self, *, user_settings, sdk_settings, identity=None):
        self.documents = {"/api/sdk/user/settings": user_settings,
                          "/api/sdk/settings": sdk_settings,
                          "/api/sdk/agents/me": identity or {"agent_id": AGENT,
                                                             "real_trading_enabled": True}}
        self.gets, self.posts = [], []

    def get(self, request):
        assert request.method == "GET" and request.url.host == "api.simmer.markets"
        self.gets.append(request.url.path)
        return httpx.Response(200, stream=httpx.ByteStream(
            json.dumps(self.documents[request.url.path]).encode()),
            headers={"Content-Type": "application/json"})

    def post(self, request):
        assert request.method == "POST" and str(request.url) == TRADE_URL
        self.posts.append(json.loads(request.content))
        return receipt_for(request)

    def patches(self):
        return (patch("httpx.HTTPTransport", return_value=httpx.MockTransport(self.get)),
                patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(self.post)))


class MatrixBase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.journal = Journal(self.root, AGENT, create=True)
        self.switch_path = self.root / "switch" / "sim-automation.json"

    def run_provider(self, fixture, fn):
        get_patch, post_patch = fixture.patches()
        with get_patch, post_patch:
            return fn()

    def manual(self, request_args):
        return SimOrders(journal=self.journal, pin=AGENT, api_key="fixture-bearer",
                         identity=lambda: {"agent_id": AGENT, "real_trading_enabled": True},
                         permit=Order.parse(request_args), post=ProviderSimPost(),
                         kill_switch=AutomationKillSwitch(self.switch_path))


class SimOperationalTests(MatrixBase):
    """SIM PASS: the provider pause never blocks SIM orders."""

    def test_manual_sim_buy_and_sell_succeed_while_account_is_paused(self):
        fixture = ProviderFixture(user_settings={"trading_paused": True},
                                  sdk_settings={"sdk_real_trading_enabled": False,
                                                "trading_paused": True})
        buy = args("buy", "1.25", "pr-a-matrix-buy-00001")
        sell = args("sell", "2", "pr-a-matrix-sell-0001")
        results = self.run_provider(fixture, lambda: [self.manual(buy).call(**buy),
                                                      self.manual(sell).call(**sell)])
        self.assertEqual([r["state"] for r in results], ["submitted", "submitted"])
        self.assertEqual([(p["action"], p["venue"], p["dry_run"]) for p in fixture.posts],
                         [("buy", "sim", False), ("sell", "sim", False)])
        # Each order re-runs the full preflight (before the journal and again at the
        # send boundary); every run reads all three documents in order.
        triple = ["/api/sdk/user/settings", "/api/sdk/settings", "/api/sdk/agents/me"]
        self.assertEqual(len(fixture.gets) % 3, 0)
        self.assertEqual(fixture.gets, triple * (len(fixture.gets) // 3))

    def test_manual_sim_order_is_not_stopped_by_an_engaged_kill_switch(self):
        AutomationKillSwitch(self.switch_path).set(True)
        fixture = ProviderFixture(user_settings={"trading_paused": True},
                                  sdk_settings={"sdk_real_trading_enabled": False})
        buy = args()
        result = self.run_provider(fixture, lambda: self.manual(buy).call(**buy))
        self.assertEqual(result["state"], "submitted")
        self.assertEqual(len(fixture.posts), 1)


class KillSwitchAutomationTests(MatrixBase):
    """Kill switch stops automated (strategy-grant) SIM orders only, and is releasable."""

    def setUp(self):
        super().setUp()
        self.posts = []
        now = int(time())
        self.grant = self.journal.issue_sim_strategy_grant(
            agent=AGENT, strategy=STRATEGY, market=MARKET, side="yes", max_buy_sim="10",
            max_sell_shares="10", starts_at=now - 10, expires_at=now + 300)

    def strategy_orders(self, switch):
        def submit(request):
            self.posts.append(json.loads(request.content))
            return receipt_for(request)
        return SimOrders.for_strategy(
            journal=self.journal, pin=AGENT, api_key="fixture-bearer",
            identity=lambda: {"agent_id": AGENT, "real_trading_enabled": False},
            post=SimPost(transport=httpx.MockTransport(submit)), strategy=STRATEGY,
            grant_id=self.grant, kill_switch=switch)

    def assert_halted(self, orders, key):
        with self.assertRaises(ProviderError) as raised:
            orders.call(**args(key=key))
        self.assertEqual((raised.exception.code, raised.exception.phase),
                         ("POLICY_DENIED", "local_kill_switch"))

    def test_absent_switch_halts_automation_until_the_owner_initializes_it(self):
        # First initialization: absent file is fail-closed (HALTED_UNINITIALIZED).
        switch = AutomationKillSwitch(self.switch_path)
        self.assertEqual(switch.state(), "HALTED_UNINITIALIZED")
        orders = self.strategy_orders(switch)
        self.assert_halted(orders, "pr-a-auto-uninit-001")
        self.assertEqual(self.posts, [])
        self.assertEqual(kill_switch_main([str(self.switch_path), "--resume"]), 0)
        orders.call(**args(key="pr-a-auto-run-000001"))
        self.assertEqual(len(self.posts), 1)

    def test_lost_switch_file_or_directory_keeps_automation_halted(self):
        # Accidental loss is not a release: a deleted HALTED file (or its
        # directory) stays fail-closed; only an explicit --resume releases.
        switch = AutomationKillSwitch(self.switch_path)
        orders = self.strategy_orders(switch)
        for lose in ("file", "directory"):
            with self.subTest(lose):
                switch.set(True)
                if lose == "file":
                    self.switch_path.unlink()
                else:
                    self.switch_path.unlink()
                    self.switch_path.parent.rmdir()
                self.assertEqual(switch.state(), "HALTED_UNINITIALIZED")
                self.assert_halted(orders, f"pr-a-auto-lost-{lose[:4]}0")
        self.assertEqual(self.posts, [])

    def test_manual_sim_stays_operational_when_switch_is_absent_lost_or_invalid(self):
        fixture = ProviderFixture(user_settings={"trading_paused": True},
                                  sdk_settings={"sdk_real_trading_enabled": False})
        for n, prepare in enumerate((lambda: None,
                                     lambda: (AutomationKillSwitch(self.switch_path).set(True),
                                              self.switch_path.unlink()),
                                     lambda: (AutomationKillSwitch(self.switch_path).set(False),
                                              self.switch_path.write_text("{")))):
            prepare()
            buy = args(key=f"pr-a-manual-switch-0{n}")
            self.assertEqual(self.run_provider(fixture, lambda: self.manual(buy).call(**buy))["state"],
                             "submitted")
        self.assertEqual(len(fixture.posts), 3)

    def test_halt_blocks_before_journal_or_network_and_resume_restores(self):
        switch = AutomationKillSwitch(self.switch_path)
        self.assertEqual(switch.set(True), "HALTED")
        orders = self.strategy_orders(switch)
        with patch.object(self.journal, "authorize_sim_strategy",
                          side_effect=AssertionError("journal must not be touched")), \
             patch.object(self.journal, "prepare", side_effect=AssertionError("no prepare")):
            self.assert_halted(orders, "pr-a-auto-halt-00001")
        self.assertEqual(self.posts, [])
        self.assertEqual(switch.set(False), "RUNNING")
        orders.call(**args(key="pr-a-auto-resume-001"))
        self.assertEqual(len(self.posts), 1)

    def test_halt_during_preflight_stops_the_order_before_the_journal(self):
        # A --halt issued while the (slow) preflight runs stops this order too:
        # the switch is re-read after the preflight, before prepare/claim/POST.
        switch = AutomationKillSwitch(self.switch_path)
        switch.set(False)
        def identity():
            switch.set(True)  # owner halts while the preflight is in flight
            return {"agent_id": AGENT, "real_trading_enabled": False}
        def submit(request):
            self.posts.append(json.loads(request.content))
            return receipt_for(request)
        orders = SimOrders.for_strategy(
            journal=self.journal, pin=AGENT, api_key="fixture-bearer", identity=identity,
            post=SimPost(transport=httpx.MockTransport(submit)), strategy=STRATEGY,
            grant_id=self.grant, kill_switch=switch)
        with patch.object(self.journal, "prepare_sim_strategy_attempt",
                          side_effect=AssertionError("no prepare after halt")):
            self.assert_halted(orders, "pr-a-auto-midflight-1")
        self.assertEqual(self.posts, [])

    def test_change_applies_to_the_next_automated_order(self):
        switch = AutomationKillSwitch(self.switch_path)
        switch.set(False)  # explicit owner initialization
        orders = self.strategy_orders(switch)
        orders.call(**args(key="pr-a-auto-next-00001"))
        switch.set(True)
        self.assert_halted(orders, "pr-a-auto-next-00002")
        self.assertEqual(len(self.posts), 1)

    def test_invalid_switch_file_fails_closed_for_automation(self):
        switch = AutomationKillSwitch(self.switch_path)
        switch.set(False)
        self.switch_path.write_text("not json")
        self.assert_halted(self.strategy_orders(switch), "pr-a-auto-invalid-01")
        self.assertEqual(self.posts, [])

    def test_constructor_rejects_foreign_switch_objects(self):
        class Fake:
            def halted(self):
                return False
        with self.assertRaises(ValueError):
            self.strategy_orders(Fake())


class StrategyCashoutProviderLaneTests(MatrixBase):
    """Strategy SimClose on the provider lane: halted switch -> 0 GET, 0 POST, no journal."""

    def test_halted_strategy_cashout_makes_no_provider_call(self):
        from simmer_master.portfolio import PortfolioReads, safe_position_ref
        from simmer_master.rest_reads import SimmerRestReads
        from simmer_master.settlement_sim import SimClose

        now = int(time())
        grant = self.journal.issue_sim_strategy_grant(
            agent=AGENT, strategy=STRATEGY, market=MARKET, side="yes",
            max_sell_shares="10", starts_at=now - 10, expires_at=now + 300)
        # Provider-mode reads (no fixture transport): any HTTP GET would be
        # recorded by ProviderFixture, which patches the httpx transports.
        direct_reads = []
        def no_direct_read(method, url, headers, timeout, **flags):
            direct_reads.append(url)
            raise AssertionError("no provider read while halted")
        https_patch = patch("simmer_master.rest_reads._provider_https", no_direct_read)
        https_patch.start()
        self.addCleanup(https_patch.stop)
        portfolio = PortfolioReads(SimmerRestReads(
            api_key="fixture-bearer", authorised_sim_agent_id=AGENT, portfolio_enabled=True))
        switch = AutomationKillSwitch(self.switch_path)
        orders = SimOrders.for_strategy(
            journal=self.journal, pin=AGENT, api_key="fixture-bearer",
            identity=lambda: {"agent_id": AGENT, "real_trading_enabled": False},
            post=ProviderSimPost(), strategy=STRATEGY, grant_id=grant, kill_switch=switch)
        fixture = ProviderFixture(user_settings={"trading_paused": True},
                                  sdk_settings={"sdk_real_trading_enabled": False})
        position = safe_position_ref(AGENT, MARKET, "yes")
        for state in ("uninitialized", "halted", "lost"):
            with self.subTest(state):
                if state == "halted":
                    switch.set(True)
                elif state == "lost":
                    self.switch_path.unlink()
                for close_all, shares in ((False, "1"), (True, None)):
                    with patch.object(self.journal, "authorize_sim_strategy",
                                      side_effect=AssertionError("journal must not be touched")), \
                         patch.object(self.journal, "prepare", side_effect=AssertionError("no prepare")), \
                         self.assertRaises(ProviderError) as raised:
                        self.run_provider(fixture, lambda: SimClose(portfolio, orders).call(
                            position_ref=position, venue="sim", dry_run=False, close_all=close_all,
                            idempotency_key=f"pr-a-provider-close-{state}-{close_all}", shares=shares))
                    self.assertEqual((raised.exception.code, raised.exception.phase),
                                     ("POLICY_DENIED", "local_kill_switch"))
        self.assertEqual((fixture.gets, fixture.posts, direct_reads), ([], [], []))

    def test_running_switch_lets_the_strategy_cashout_reach_the_provider(self):
        # Control: with an explicit --resume the same provider path does read
        # (so the zero-GET assertion above is meaningful).
        from simmer_master.portfolio import PortfolioReads, safe_position_ref
        from simmer_master.rest_reads import SimmerRestReads
        from simmer_master.settlement_sim import SimClose

        now = int(time())
        grant = self.journal.issue_sim_strategy_grant(
            agent=AGENT, strategy=STRATEGY, market=MARKET, side="yes",
            max_sell_shares="10", starts_at=now - 10, expires_at=now + 300)
        direct_reads = []
        def direct_read(method, url, headers, timeout, **flags):
            # Offline stand-in for the direct provider HTTPS reader: records the
            # path and refuses, so no socket is ever opened.
            direct_reads.append(url.split("?")[0])
            raise ProviderError("UPSTREAM_UNAVAILABLE", "offline fixture")
        https_patch = patch("simmer_master.rest_reads._provider_https", direct_read)
        https_patch.start()
        self.addCleanup(https_patch.stop)
        portfolio = PortfolioReads(SimmerRestReads(
            api_key="fixture-bearer", authorised_sim_agent_id=AGENT, portfolio_enabled=True))
        switch = AutomationKillSwitch(self.switch_path)
        switch.set(False)
        orders = SimOrders.for_strategy(
            journal=self.journal, pin=AGENT, api_key="fixture-bearer",
            identity=lambda: {"agent_id": AGENT, "real_trading_enabled": False},
            post=ProviderSimPost(), strategy=STRATEGY, grant_id=grant, kill_switch=switch)
        fixture = ProviderFixture(user_settings={"trading_paused": True},
                                  sdk_settings={"sdk_real_trading_enabled": False})
        with self.assertRaises(ProviderError) as raised:
            # Reaching the (offline, refusing) provider reader proves the call
            # went past the kill switch to the provider reads.
            self.run_provider(fixture, lambda: SimClose(portfolio, orders).call(
                position_ref=safe_position_ref(AGENT, MARKET, "yes"), venue="sim",
                dry_run=False, close_all=True, idempotency_key="pr-a-provider-close-running"))
        self.assertNotEqual(raised.exception.phase, "local_kill_switch")
        self.assertEqual(fixture.gets[:3], ["/api/sdk/user/settings", "/api/sdk/settings",
                                            "/api/sdk/agents/me"])
        self.assertTrue(direct_reads)
        self.assertTrue(all(url.startswith("https://api.simmer.markets/") for url in direct_reads))
        self.assertEqual(fixture.posts, [])


class KillSwitchUnitTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "k" / "switch.json"
        self.switch = AutomationKillSwitch(self.path)

    def write(self, data, mode=0o600):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(data)
        os.chmod(self.path, mode)

    def test_states(self):
        self.assertEqual(self.switch.state(), "HALTED_UNINITIALIZED")
        self.assertTrue(self.switch.halted())
        self.assertEqual(self.switch.set(True), "HALTED")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(self.switch.halted())
        self.assertEqual(self.switch.set(False), "RUNNING")
        self.assertFalse(self.switch.halted())
        with self.assertRaises(ValueError):
            self.switch.set("yes")

    def test_untrusted_or_malformed_files_are_halted(self):
        valid = b'{"schema_version":"1","automation_halted":false}'
        cases = {
            "group_readable": (valid, 0o640),
            "world_readable": (valid, 0o604),
            "bad_json": (b"{", 0o600),
            "extra_field": (b'{"schema_version":"1","automation_halted":false,"x":1}', 0o600),
            "missing_field": (b'{"schema_version":"1"}', 0o600),
            "string_bool": (b'{"schema_version":"1","automation_halted":"false"}', 0o600),
            "int_bool": (b'{"schema_version":"1","automation_halted":0}', 0o600),
            "version": (b'{"schema_version":"2","automation_halted":false}', 0o600),
            "array": (b"[]", 0o600),
            "oversize": (b" " * 300 + valid, 0o600),
        }
        for name, (data, mode) in cases.items():
            with self.subTest(name):
                self.write(data, mode)
                self.assertEqual(self.switch.state(), "HALTED_INVALID")
        self.write(valid)
        self.assertEqual(self.switch.state(), "RUNNING")

    def test_symlink_and_directory_are_halted(self):
        target = self.path.parent / "target.json"
        self.path.parent.mkdir(parents=True)
        target.write_bytes(b'{"schema_version":"1","automation_halted":false}')
        os.chmod(target, 0o600)
        self.path.symlink_to(target)
        self.assertEqual(self.switch.state(), "HALTED_INVALID")
        self.path.unlink()
        self.path.mkdir()
        self.assertEqual(self.switch.state(), "HALTED_INVALID")

    def test_cli(self):
        with patch("builtins.print") as printed:
            kill_switch_main([str(self.path), "--halt"])
            kill_switch_main([str(self.path), "--status"])
            kill_switch_main([str(self.path), "--resume"])
        self.assertEqual([json.loads(call.args[0])["sim_automation_kill_switch"]
                          for call in printed.call_args_list], ["HALTED", "HALTED", "RUNNING"])


class LiveHardBlockTests(MatrixBase):
    """LIVE DENY: every case ends before any POST, with a fixed denial code."""

    def assert_denied_without_post(self, fixture, request_args=None, *, gets):
        request_args = request_args or args()
        with self.assertRaises(ProviderError) as raised:
            self.run_provider(fixture, lambda: self.manual(request_args).call(**request_args))
        self.assertEqual((raised.exception.code, raised.exception.phase),
                         ("BLOCKED_AUTHORIZATION", "local_preflight"))
        self.assertEqual(fixture.posts, [])
        self.assertEqual(fixture.gets, gets)
        self.assertNotIn("/api/sdk/agents/me", fixture.gets)

    def test_live_flag_must_be_exactly_false(self):
        both = ["/api/sdk/user/settings", "/api/sdk/settings"]
        for paused in (False, True):
            for sdk in ({"sdk_real_trading_enabled": True}, {}, {"sdk_real_trading_enabled": None},
                        {"sdk_real_trading_enabled": 0}, {"sdk_real_trading_enabled": "false"},
                        {"sdk_real_trading_enabled": []}, {"sdk_real_trading_enabled": {}}):
                with self.subTest(paused=paused, sdk=sdk):
                    self.assert_denied_without_post(
                        ProviderFixture(user_settings={"trading_paused": paused}, sdk_settings=sdk),
                        gets=both)

    def test_conflicting_account_live_flag_is_denied(self):
        for value in (True, None, 1, "false"):
            with self.subTest(value=value):
                self.assert_denied_without_post(
                    ProviderFixture(user_settings={"sdk_real_trading_enabled": value},
                                    sdk_settings={"sdk_real_trading_enabled": False}),
                    gets=["/api/sdk/user/settings"])

    def test_live_block_applies_to_sell_and_ignores_kill_switch_state(self):
        AutomationKillSwitch(self.switch_path).set(False)
        sell = args("sell", "1", "pr-a-matrix-live-sell")
        self.assert_denied_without_post(
            ProviderFixture(user_settings={"trading_paused": False},
                            sdk_settings={"sdk_real_trading_enabled": True}), sell,
            gets=["/api/sdk/user/settings", "/api/sdk/settings"])

    def test_unreadable_or_failing_preflight_is_a_denial(self):
        def failing(error):
            def handler(request):
                raise error
            return handler

        for name, handler in (
                ("http_500", lambda r: httpx.Response(500, json={})),
                ("redirect", lambda r: httpx.Response(302, headers={"Location": "https://example.com/"})),
                ("not_json", lambda r: httpx.Response(200, content=b"<html>")),
                ("connect", failing(httpx.ConnectError("down"))),
                ("timeout", failing(httpx.ReadTimeout("slow"))),
                ("runtime", failing(RuntimeError("unexpected")))):
            posts = []
            with self.subTest(name), \
                 patch("httpx.HTTPTransport", return_value=httpx.MockTransport(handler)), \
                 patch("httpx.AsyncHTTPTransport",
                       return_value=httpx.MockTransport(lambda r: posts.append(r))), \
                 self.assertRaises(ProviderError) as raised:
                ProviderSimPost().send(Order.parse(args()), "fixture-bearer", pin=AGENT)
            self.assertEqual((raised.exception.code, raised.exception.phase),
                             ("BLOCKED_AUTHORIZATION", "local_preflight"))
            self.assertEqual(posts, [])

    def test_identity_must_match_pin_even_with_live_off(self):
        fixture = ProviderFixture(user_settings={}, sdk_settings={"sdk_real_trading_enabled": False},
                                  identity={"agent_id": "other-agent", "real_trading_enabled": True})
        with self.assertRaises(ProviderError):
            self.run_provider(fixture, lambda: self.manual(args()).call(**args()))
        self.assertEqual(fixture.posts, [])

    def test_non_sim_venue_is_never_parsed(self):
        for venue in ("polymarket", "kalshi", "live", "SIM", "Sim", "", None, ["sim"]):
            with self.subTest(venue=venue), self.assertRaises(ProviderError) as raised:
                Order.parse(args(venue=venue))
            self.assertEqual(raised.exception.code, "POLICY_DENIED")

    def test_wire_is_always_the_fixed_sim_venue(self):
        for action, quantity in (("buy", "1.25"), ("sell", "3")):
            wire = json.loads(Order.parse(args(action, quantity)).wire())
            self.assertEqual((wire["venue"], wire["dry_run"]), ("sim", False))
            self.assertEqual(set(wire), {"market_id", "side", "action", "venue", "dry_run",
                                         "idempotency_key", "amount" if action == "buy" else "shares"})

    def test_operator_configuration_cannot_select_live(self):
        for mode, venue in (("LIVE", "polymarket"), ("LIVE", "kalshi"), ("SIM", "polymarket"),
                            ("LIVE", "sim"), ("live", "sim")):
            raw = json.dumps({"schema_version": "1", "mode": mode, "venue": venue,
                              "limits": {"max_buy_sim": None, "max_sell_shares": None}}).encode()
            with self.subTest(mode=mode, venue=venue), self.assertRaises(ValueError):
                parse_sim_operator_config(raw)
        ok = json.dumps({"schema_version": "1", "mode": "SIM", "venue": "sim",
                         "limits": {"max_buy_sim": None, "max_sell_shares": None}}).encode()
        parse_sim_operator_config(ok)

    def test_preflight_redirect_is_not_followed(self):
        # A redirect on a preflight read is never followed: the order is denied
        # with no POST, even if the redirect target would serve a valid document.
        for path in ("/api/sdk/user/settings", "/api/sdk/settings", "/api/sdk/agents/me"):
            with self.subTest(path):
                fixture = ProviderFixture(user_settings={},
                                          sdk_settings={"sdk_real_trading_enabled": False})
                serve = fixture.get
                def get(request, path=path, serve=serve):
                    if request.url.path == path and not request.url.query:
                        fixture.gets.append(request.url.path)
                        return httpx.Response(302, headers={"Location": path + "?followed=1"})
                    return serve(request)
                fixture.get = get
                order = args(key="pr-a-preflight-redirect")
                with self.assertRaises(ProviderError) as raised:
                    self.run_provider(fixture, lambda: self.manual(order).call(**order))
                self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
                self.assertEqual(fixture.posts, [])
                self.assertNotIn(path, fixture.gets[fixture.gets.index(path) + 1:])

    def test_provider_trade_redirect_is_not_followed(self):
        seen = []

        def redirect(request):
            seen.append(str(request.url))
            return httpx.Response(307, headers={"Location": "https://example.com/live-trade"})

        fixture = ProviderFixture(user_settings={}, sdk_settings={"sdk_real_trading_enabled": False})
        with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(fixture.get)), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(redirect)):
            response = ProviderSimPost().send(Order.parse(args()), "fixture-bearer", pin=AGENT)
        self.assertEqual(response.status, 307)
        self.assertEqual(seen, [TRADE_URL])


if __name__ == "__main__":
    unittest.main()
