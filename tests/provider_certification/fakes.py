"""Offline doubles for the certification runners (no network, no credentials)."""
import contextlib
from decimal import Decimal
import hashlib
import json
from types import SimpleNamespace

import httpx

PIN = "cert-fixture-agent"
KEY = "fixture-key-0123456789abcdef"
MARKET = "11111111-2222-4333-8444-555555555555"
OTHER = "99999999-8888-4777-8666-555555555555"


class World:
    """A provider double holding one agent's SIM ledger."""

    def __init__(self, *, paused=True, live=False, identity=None):
        self.settings = {"sdk_real_trading_enabled": live, "trading_paused": paused,
                         "sdk_daily_limit": 100, "sdk_daily_spent": 0, "sdk_max_trade_amount": 10,
                         "wallet_address": "0x" + "ab" * 20}
        self.user = {"trading_paused": paused}
        self.identity = identity or {"agent_id": PIN, "real_trading_enabled": True, "status": "active"}
        self.balance = Decimal("1000.125")  # more than two decimals: not a rounded figure
        self.positions = {(OTHER, "no"): Decimal("3")}
        self.trades = [{"trade_id": "t-old-%d" % i, "market_id": OTHER, "side": "no", "action": "buy",
                        "shares": "1", "cost": "0.5"} for i in range(5)]
        self.posts, self.gets = [], []
        self.status_override = {}

    # Raw REST, as the GET-only client sees it.
    def transport(self):
        def handle(request):
            assert request.method == "GET", "certification reads must be GET"
            path = request.url.path
            self.gets.append(path)
            if path in self.status_override:
                return httpx.Response(self.status_override[path], headers={"Location": "https://example.com/"})
            body = {
                "/api/sdk/settings": lambda: self.settings,
                "/api/sdk/user/settings": lambda: self.user,
                "/api/sdk/agents/me": lambda: self.identity,
                "/api/sdk/portfolio": lambda: {"sim": self._bucket()},
                "/api/sdk/positions": lambda: {"positions": [
                    {"market_id": m, "venue": "sim", "shares_yes": float(q) if s == "yes" else 0,
                     "shares_no": float(q) if s == "no" else 0} for (m, s), q in self.positions.items() if q]},
                "/api/sdk/trades": lambda: {"trades": [
                    {"id": t["trade_id"], "agent_id": PIN, "venue": "sim", "market_id": t["market_id"],
                     "side": t["side"], "action": t["action"], "shares": float(t["shares"])}
                    for t in self.trades[:int(request.url.params.get("limit", "50"))]],
                    "total_count": len(self.trades)},
                "/api/sdk/markets": lambda: {"markets": [
                    {"id": "m-%d" % i, "current_probability": 0.1 * (i + 1)}
                    for i in range(int(request.url.params.get("limit", "5")))]},
            }[path]()
            return httpx.Response(200, stream=httpx.ByteStream(json.dumps(body).encode()),
                                  headers={"Content-Type": "application/json", "X-RateLimit-Remaining": "59"})
        return httpx.MockTransport(handle)

    def _bucket(self):
        return {"balance": float(self.balance), "pnl": 0, "total_exposure": float(sum(self.positions.values())),
                "positions_count": sum(1 for q in self.positions.values() if q)}

    # Order execution, as the provider would apply it.
    def execute(self, args):
        assert args["venue"] == "sim" and args["dry_run"] is False
        self.posts.append(dict(args))
        key = (args["market_id"], args["side"])
        trade_id = "t-new-%d" % len(self.posts)
        if args["action"] == "buy":
            amount = Decimal(args["amount"])
            shares, cost = amount * 2, amount
            self.balance -= amount
            self.positions[key] = self.positions.get(key, Decimal(0)) + shares
        else:
            shares = Decimal(args["shares"])
            cost = shares / 2
            self.balance += cost
            self.positions[key] = self.positions.get(key, Decimal(0)) - shares
        self.trades.append({"trade_id": trade_id, "market_id": args["market_id"], "side": args["side"],
                            "action": args["action"], "shares": str(shares), "cost": str(cost)})
        return trade_id


class FakeReads:
    """Shape-compatible with simmer_master.portfolio.PortfolioReads projections."""

    def __init__(self, world):
        self.w = world

    def portfolio(self, *, venue):
        assert venue == "sim"
        b = self.w._bucket()
        return {"currency": "SIM", "sim": {"balance": str(self.w.balance), "pnl": "0",
                                          "total_exposure": str(Decimal(str(b["total_exposure"]))),
                                          "positions_count": b["positions_count"]}}

    def positions(self, *, venue, page_size=50):
        assert venue == "sim"
        rows = [{"market_id": m, "side": s, "shares": str(q)} for (m, s), q in self.w.positions.items() if q]
        return {"positions": rows[:page_size], "page": {"truncated": len(rows) > page_size}}

    def trades(self, *, venue, page_size=50, cursor=None, market_id=None):
        assert venue == "sim"
        rows = [t for t in self.w.trades if market_id is None or t["market_id"] == market_id]
        offset = int(cursor[2:]) if cursor else 0
        chunk = rows[offset:offset + page_size]
        end = offset + len(chunk)
        records = [{"record_id": t["trade_id"], "fields": [
            {"field_id": k, "value": t[k]} for k in ("market_id", "side", "action", "shares", "cost")]}
            for t in chunk]
        return {"records": records, "page": {"total": len(rows),
                                             "next_cursor": "o:%d" % end if end < len(rows) else None}}


class FakeProviderError(Exception):
    def __init__(self, code, *, phase=None, status=None):
        super().__init__(code)
        self.code, self.phase, self.status = code, phase, status


class FakeAmbiguous(FakeProviderError):
    def __init__(self):
        super().__init__("AMBIGUOUS_COMMIT")


def fake_ref(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class FakeSwitch:
    def __init__(self, path):
        self.path, self.value = path, False

    def set(self, halted):
        self.value = halted
        return self.state()

    def state(self):
        return "HALTED" if self.value else "RUNNING"

    def halted(self):
        return self.value


def fake_deps(world, *, ignore_kill_switch=False, fail_with=None, broken_idempotency=None, duplicate_error=None):
    """``broken_idempotency``: an exception the provider raises once a duplicate
    key slips past a broken local guard (the trade POST is then counted as sent)."""
    claimed = set()
    counters = []

    class Orders:
        def __init__(self, *, journal, pin, api_key, identity, permit, post, kill_switch=None):
            self.permit, self.kill_switch, self.strategy = permit, kill_switch, False

        @classmethod
        def for_strategy(cls, *, journal, pin, api_key, identity, post, strategy, grant_id, kill_switch=None):
            orders = cls(journal=journal, pin=pin, api_key=api_key, identity=identity, permit=None,
                         post=post, kill_switch=kill_switch)
            orders.strategy = True
            return orders

        def call(self, **args):
            if self.strategy and self.kill_switch is not None and self.kill_switch.halted() \
                    and not ignore_kill_switch:
                raise FakeProviderError("POLICY_DENIED", phase="local_kill_switch")
            if not self.strategy and args != self.permit:
                raise FakeProviderError("BLOCKED_AUTHORIZATION")
            duplicate = args["idempotency_key"] in claimed
            if duplicate and broken_idempotency is None:
                raise duplicate_error or FakeAmbiguous()
            claimed.add(args["idempotency_key"])
            for counter in counters:
                counter[0] += 1  # the trade POST leaves the process from here on
            if duplicate:
                raise broken_idempotency
            if fail_with is not None:
                raise fail_with
            trade_id = world.execute(args)
            return {"state": "submitted", "receipt_ref": fake_ref(("simmer-sim-trade:" + trade_id).encode())}

    class Journal:
        def __init__(self, root, pin, create=False):
            self.root = root

        def issue_sim_strategy_grant(self, **policy):
            return "grant-fixture-0001"

    class Order:
        @staticmethod
        def parse(args):
            if args.get("venue") != "sim":
                raise FakeProviderError("POLICY_DENIED")
            return dict(args)

    @contextlib.contextmanager
    def count_trade_posts():
        counter = [0]
        counters.append(counter)
        try:
            yield counter
        finally:
            counters.remove(counter)

    return SimpleNamespace(SimOrders=Orders, ProviderSimPost=lambda: object(), Order=Order, ref=fake_ref,
                           AmbiguousOrder=FakeAmbiguous, ProviderError=FakeProviderError, Journal=Journal,
                           AutomationKillSwitch=FakeSwitch, count_trade_posts=count_trade_posts)
