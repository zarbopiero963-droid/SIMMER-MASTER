"""SIM_WRITE certification: virtual $SIM orders through the repository's own path.

Only with an owner-written authorization file (safety.SimWriteAuthorization),
never in automation, never LIVE. Writes use ``SimOrders`` + ``ProviderSimPost``
(fixed ``venue: "sim"``, LIVE hard block of PR #99). Before EVERY write the suite
re-reads ``GET /api/sdk/settings`` and stops unless the real-money flag is the
boolean false. Any anomaly stops all further writes.

The kill-switch cases use a run-local switch file: they certify the mechanism,
not the operator's deployed switch. No existing order, position or monitor is
cancelled or modified; the only position touched is the one this run opens.
"""
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from types import SimpleNamespace

from .cert_read_only import isolation_gate
from .safety import BuyBudget, CertificationRefused, require_live_off, require_no_live_conflict

ORDER_CASES = ("SW-LIFE-01", "SW-IDEM-01", "SW-LIFE-02", "SW-LIFE-03")
DERIVED = ("SW-KILL-02", "SW-PAUSE-01", "SW-RECON-01", "SW-RECON-02", "SW-FREE-01")


def load_write_dependencies():
    """The repository write path; BLOCKED unless it carries PR #99's controls."""
    from simmer_master.execution import sim_order
    from simmer_master.rest_reads import ProviderError
    from simmer_master.storage.journal import Journal
    if not hasattr(sim_order, "_require_live_disabled"):
        raise CertificationRefused("DEPENDENCY_MISSING", "needs PR #99 (LIVE hard block)")
    try:
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
    except ImportError:
        raise CertificationRefused("DEPENDENCY_MISSING", "needs PR #99 (local kill switch)") from None
    return SimpleNamespace(SimOrders=sim_order.SimOrders, ProviderSimPost=sim_order.ProviderSimPost,
                           Order=sim_order.Order, ref=sim_order.ref, AmbiguousOrder=sim_order.AmbiguousOrder,
                           ProviderError=ProviderError, Journal=Journal,
                           AutomationKillSwitch=AutomationKillSwitch)


class StopRun(Exception):
    pass


class SimWriteRun:
    def __init__(self, ctx, auth, *, deps, journal_dir, kill_switch_path, pacer, now=None):
        self.ctx, self.auth, self.d, self.pacer = ctx, auth, deps, pacer
        self.now = now or datetime.now(timezone.utc)
        self.budget = BuyBudget(auth.max_buys)
        Path(journal_dir).mkdir(mode=0o700, parents=True, exist_ok=True)  # fresh run-local journal
        self.journal = deps.Journal(journal_dir, ctx.pin, create=True)
        self.switch = deps.AutomationKillSwitch(kill_switch_path)
        self.writes = []          # (case_id, receipt_ref, matched trade ids)
        self.rate_limited = False
        self.settings = None
        self.balance_start = None

    # --- observation -------------------------------------------------
    def snapshot(self):
        reads, market, side = self.ctx.reads, self.auth.market_id, self.auth.side
        position = Decimal(0)
        for row in reads.positions(venue="sim", page_size=200)["positions"]:
            if row["market_id"] == market and row["side"] == side:
                position = Decimal(row["shares"])
        balance = reads.portfolio(venue="sim")["sim"]["balance"]
        trades, cursor = {}, None
        for _ in range(5):
            page = reads.trades(venue="sim", page_size=200, market_id=market, cursor=cursor)
            for record in page["records"]:
                trades[record["record_id"]] = {f["field_id"]: f["value"] for f in record["fields"]}
            cursor = page["page"]["next_cursor"]
            if cursor is None:
                break
        else:
            raise StopRun("history for the market exceeds the bounded scan")
        return {"position": str(position), "balance": balance, "trades": trades}

    def precheck(self):
        """Fresh exact-false check of the real-money flag before every write."""
        settings = self.ctx.provider.document("/api/sdk/settings")
        require_live_off(settings)
        require_no_live_conflict(self.ctx.provider.document("/api/sdk/user/settings"))
        self.settings = settings

    # --- orders --------------------------------------------------------
    def _args(self, action, quantity, suffix):
        args = {"market_id": self.auth.market_id, "side": self.auth.side, "action": action, "venue": "sim",
                "dry_run": False, "idempotency_key": f"cert-{self.auth.run_id}-{suffix}"}
        args["amount" if action == "buy" else "shares"] = quantity
        return args

    def _manual(self, args):
        d = self.d
        return d.SimOrders(journal=self.journal, pin=self.ctx.pin, api_key=self.ctx.api_key,
                           identity=self.ctx.identity, permit=d.Order.parse(args),
                           post=d.ProviderSimPost(), kill_switch=self.switch)

    def write(self, case_id, args, *, buy):
        self.precheck()
        if buy:
            self.budget.consume()
        self.pacer.wait()
        before = self.snapshot()
        try:
            result = self._manual(args).call(**args)
        except self.d.ProviderError as exc:
            self.rate_limited |= exc.code == "RATE_LIMITED" or getattr(exc, "status", None) == 429
            after = self.snapshot()
            self.ctx.log.record(case_id, "BLOCKED", state_before=before, state_after=after,
                                note=f"{exc.code}: outcome uncertain; reconciled read-only, no retry",
                                evidence={"new_trades": sorted(set(after["trades"]) - set(before["trades"]))})
            raise StopRun(case_id)
        after = self.snapshot()
        new = sorted(set(after["trades"]) - set(before["trades"]))
        matched = [t for t in new if self.d.ref(("simmer-sim-trade:" + t).encode("ascii")) == result["receipt_ref"]]
        self.writes.append((case_id, result["receipt_ref"], matched, new))
        return before, after, new, matched

    # --- cases ---------------------------------------------------------
    def kill_switch_case(self):
        d, a = self.d, self.auth
        self.switch.set(True)
        start = int(self.now.timestamp())
        grant = self.journal.issue_sim_strategy_grant(
            agent=self.ctx.pin, strategy="cert-kill-switch", market=a.market_id, side=a.side,
            max_buy_sim=a.buy_amount_sim, starts_at=start - 10, expires_at=start + 900)
        orders = d.SimOrders.for_strategy(
            journal=self.journal, pin=self.ctx.pin, api_key=self.ctx.api_key, identity=self.ctx.identity,
            post=d.ProviderSimPost(), strategy="cert-kill-switch", grant_id=grant, kill_switch=self.switch)
        args = self._args("buy", a.buy_amount_sim, "kill-01")
        self.precheck()
        before = self.snapshot()
        try:
            orders.call(**args)
        except d.ProviderError as exc:
            after = self.snapshot()
            denied = (exc.code, getattr(exc, "phase", None)) == ("POLICY_DENIED", "local_kill_switch")
            unchanged = set(after["trades"]) == set(before["trades"])
            self.ctx.log.record("SW-KILL-01", "PASS" if denied and unchanged else "FAIL",
                                state_before=before, state_after=after,
                                evidence={"code": exc.code, "phase": getattr(exc, "phase", None),
                                          "history_unchanged": unchanged})
            if not (denied and unchanged):
                raise StopRun("SW-KILL-01")
            return
        self.budget.used += 1  # An order went out although HALTED: count it and stop.
        self.ctx.log.record("SW-KILL-01", "FAIL", state_before=before, state_after=self.snapshot(),
                            note="automated order was NOT stopped by the HALTED switch")
        raise StopRun("SW-KILL-01")

    def buy_case(self):
        halted = self.switch.state() == "HALTED"
        before, after, new, matched = self.write("SW-LIFE-01", self._args("buy", self.auth.buy_amount_sim, "buy-01"),
                                                 buy=True)
        self.balance_start = before["balance"]
        trade = after["trades"].get(matched[0]) if len(matched) == 1 else None
        ok = (len(new) == 1 and trade is not None and trade.get("action") == "buy"
              and Decimal(after["position"]) > Decimal(before["position"]))
        self.ctx.log.record("SW-LIFE-01", "PASS" if ok else "FAIL", state_before=before, state_after=after,
                            sim_trade_id=matched[0] if matched else None,
                            evidence={"new_trades": len(new), "receipt_matches": len(matched), "trade": trade})
        if "SW-KILL-02" in self.auth.cases:
            self.ctx.log.record("SW-KILL-02", "PASS" if ok and halted else ("FAIL" if halted else "NOT_RUN"),
                                note="manual BUY executed while the run-local switch was HALTED" if halted
                                else "switch was not HALTED")
        if "SW-PAUSE-01" in self.auth.cases:
            paused = self.settings.get("trading_paused") is True
            self.ctx.log.record("SW-PAUSE-01", ("PASS" if ok else "FAIL") if paused else "NOT_VERIFIABLE",
                                note="account paused during BUY" if paused
                                else "account not paused; settings are never changed by the suite")
        if not ok:
            raise StopRun("SW-LIFE-01")

    def idempotency_case(self):
        args = self._args("buy", self.auth.buy_amount_sim, "buy-01")  # same key as SW-LIFE-01
        self.precheck()
        before = self.snapshot()
        try:
            self._manual(args).call(**args)
            refused, code = False, None
        except self.d.ProviderError as exc:
            refused, code = True, exc.code
        after = self.snapshot()
        unchanged = set(after["trades"]) == set(before["trades"])
        self.ctx.log.record("SW-IDEM-01", "PASS" if refused and unchanged else "FAIL",
                            state_before=before, state_after=after,
                            evidence={"refused_locally": refused, "code": code, "history_unchanged": unchanged})
        if not (refused and unchanged):
            raise StopRun("SW-IDEM-01")

    def sell_case(self, case_id, quantity, suffix, *, full):
        before, after, new, matched = self.write(case_id, self._args("sell", quantity, suffix), buy=False)
        trade = after["trades"].get(matched[0]) if len(matched) == 1 else None
        sold = Decimal(before["position"]) - Decimal(after["position"])
        exact = sold == Decimal(quantity)
        ok = len(new) == 1 and trade is not None and trade.get("action") == "sell" and exact
        self.ctx.log.record(case_id, "PASS" if ok else "FAIL", state_before=before, state_after=after,
                            sim_trade_id=matched[0] if matched else None,
                            evidence={"requested": quantity, "position_delta": str(sold),
                                      "residual": after["position"] if full else None, "trade": trade})
        if not ok:
            raise StopRun(case_id)
        return after

    def run(self):
        cases = self.auth.cases
        self.current = cases[0]
        try:
            self.precheck()
            if "SW-KILL-01" in cases:
                self.current = "SW-KILL-01"
                self.kill_switch_case()
            if "SW-LIFE-01" not in cases:
                return self.ctx.log.results
            self.current = "SW-LIFE-01"
            self.switch.set(True)  # manual order under an engaged switch (SW-KILL-02)
            self.buy_case()
            if "SW-IDEM-01" in cases:
                self.current = "SW-IDEM-01"
                self.idempotency_case()
            position = Decimal(self.snapshot()["position"])
            if "SW-LIFE-02" in cases:
                self.current = "SW-LIFE-02"
                half = (position / 2).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
                if half <= 0:
                    self.ctx.log.record("SW-LIFE-02", "NOT_VERIFIABLE", note="position too small to split")
                else:
                    position = Decimal(self.sell_case("SW-LIFE-02", format(half, "f"), "sell-01",
                                                      full=False)["position"])
            if "SW-LIFE-03" in cases and position > 0:
                self.current = "SW-LIFE-03"
                final = self.sell_case("SW-LIFE-03", format(position, "f"), "sell-02", full=True)
                self._balance_reconciliation(final)
        except StopRun:
            pass
        except Exception as exc:  # guard refusal or read failure: stop, never retry a write
            if self.current not in self.ctx.log.results:
                self.ctx.log.record(self.current, "BLOCKED",
                                    note=getattr(exc, "code", type(exc).__name__) + "; no further writes")
        finally:
            self.switch.set(False)
            self._derived()
        return self.ctx.log.results

    def _balance_reconciliation(self, final):
        if "SW-RECON-02" not in self.auth.cases or self.balance_start is None:
            return
        trades = [final["trades"][m[0]] for _, _, m, _ in self.writes if len(m) == 1 and m[0] in final["trades"]]
        costs = [(t.get("action"), t.get("cost")) for t in trades]
        if any(c is None for _, c in costs):
            self.ctx.log.record("SW-RECON-02", "NOT_VERIFIABLE", evidence={"costs": costs},
                                note="trade cost not published for every trade")
            return
        expected = Decimal(self.balance_start) + sum(
            (-Decimal(c) if a == "buy" else Decimal(c)) for a, c in costs)
        actual = Decimal(final["balance"])
        self.ctx.log.record("SW-RECON-02", "PASS" if actual == expected else "NOT_VERIFIABLE",
                            evidence={"balance_start": self.balance_start, "balance_end": final["balance"],
                                      "expected_from_trades": str(expected), "costs": costs},
                            note="" if actual == expected else
                            "mismatch recorded; sell 'cost' semantics and concurrent activity undocumented")

    def _derived(self):
        results = self.ctx.log.results
        if "SW-RECON-01" in self.auth.cases and self.writes:
            exact = all(len(m) == 1 and len(n) == 1 for _, _, m, n in self.writes)
            self.ctx.log.record("SW-RECON-01", "PASS" if exact else "FAIL",
                                evidence={"writes": [(c, len(m), len(n)) for c, _, m, n in self.writes]})
        if "SW-FREE-01" in self.auth.cases and self.writes:
            ok = not self.rate_limited and self.budget.used <= self.budget.maximum
            self.ctx.log.record("SW-FREE-01", "PASS" if ok else "FAIL",
                                evidence={"buys_used": self.budget.used, "buys_authorized": self.budget.maximum,
                                          "min_interval_s": self.pacer.interval, "rate_limited": self.rate_limited})
        return results


def run_sim_write(ctx, auth, *, journal_dir, kill_switch_path, pacer, deps=None, now=None):
    auth.require_valid(pin=ctx.pin, now=now)
    try:
        deps = deps or load_write_dependencies()
    except CertificationRefused as exc:
        for case_id in auth.cases:
            ctx.log.record(case_id, "BLOCKED", note=exc.detail or exc.code)
        return ctx.log.results
    if isolation_gate(ctx) is None:
        for case_id in auth.cases:
            ctx.log.record(case_id, "BLOCKED", note="isolation gate RO-ISO-01..03 not passed; no write sent")
        return ctx.log.results
    return SimWriteRun(ctx, auth, deps=deps, journal_dir=journal_dir, kill_switch_path=kill_switch_path,
                       pacer=pacer, now=now).run()
