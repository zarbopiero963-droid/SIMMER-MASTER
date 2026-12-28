"""SIM_WRITE certification: virtual $SIM orders through the repository's own path.

Only with an owner-written authorization file (safety.SimWriteAuthorization),
never in automation, never LIVE. Writes use ``SimOrders`` + ``ProviderSimPost``
(fixed ``venue: "sim"``, LIVE hard block of PR #99). Before EVERY write the suite
re-reads ``GET /api/sdk/settings`` and stops unless the real-money flag is the
boolean false. Any anomaly stops all further writes.

The kill-switch cases use a run-local switch file: they certify the mechanism,
not the operator's deployed switch.

Protection of the account (blocking review findings on #100):
* every attempt that could reach ``POST /api/sdk/trade`` - including the
  kill-switch and idempotency probes - goes through ``_attempt``: fresh LIVE
  check, BUY budget, 120 s cooldown;
* the authorized market must be isolated: no position on either side and no
  trade of this agent in it before the run; otherwise no write is sent;
* the run sells only the shares it bought itself (``owned``), never more, and
  the positions outside the market must be unchanged after every write.
No existing order, position or monitor is cancelled or modified.
"""
import contextlib
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from types import SimpleNamespace

from .cert_read_only import isolation_gate
from .evidence import digest
from .safety import BuyBudget, CertificationRefused, require_live_off, require_no_live_conflict

ORDER_CASES = ("SW-LIFE-01", "SW-IDEM-01", "SW-LIFE-02", "SW-LIFE-03")
# Positions are published with 10 decimals, trades with more (authentic run of 28/12).
POSITION_STEP = Decimal("0.0000000001")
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
                           AutomationKillSwitch=AutomationKillSwitch,
                           count_trade_posts=lambda: _count_trade_posts(sim_order.httpx))


@contextlib.contextmanager
def _count_trade_posts(httpx_module):
    """Count the trade-POST transports the write path builds while the block runs.

    ``ProviderSimPost`` creates one ``httpx.AsyncHTTPTransport`` per send attempt,
    after the local idempotency claim. Zero constructions is direct evidence that
    no trade request could have left the process. The real class is still used.
    """
    real = httpx_module.AsyncHTTPTransport
    count = [0]

    def counting(*args, **kwargs):
        count[0] += 1
        return real(*args, **kwargs)
    httpx_module.AsyncHTTPTransport = counting
    try:
        yield count
    finally:
        httpx_module.AsyncHTTPTransport = real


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
        self.writes = []          # (case_id, receipt_ref, matched trade ids, new trade ids)
        self.unread = []          # case ids of writes whose trades were not read back
        self.owned = Decimal(0)   # shares bought by THIS run and not yet sold
        self.protected = None     # digest of every position outside the market
        self.rate_limited = False
        self.settings = None
        self.balance_start = None

    # --- observation -------------------------------------------------
    def snapshot(self):
        reads, market, side = self.ctx.reads, self.auth.market_id, self.auth.side
        position, other_side, outside = Decimal(0), Decimal(0), []
        page = reads.positions(venue="sim", page_size=200)
        if (page.get("page") or {}).get("truncated") is not False:
            # Positions beyond the page would escape the isolation check and the
            # digest of the pre-existing positions: refuse, never assume.
            raise CertificationRefused("POSITIONS_NOT_COMPLETE",
                                       "the SIM position list is truncated or its completeness is unknown")
        for row in page["positions"]:
            if row["market_id"] == market and row["side"] == side:
                position = Decimal(row["shares"])
            elif row["market_id"] == market:
                other_side += Decimal(row["shares"])
            else:
                outside.append((row["market_id"], row["side"], str(row["shares"])))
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
        return {"position": str(position), "other_side": str(other_side), "balance": balance,
                "trades": trades, "outside_sha256": digest(sorted(outside))}

    def require_isolated_market(self):
        """Before any write: the market is untouched by this agent on both sides."""
        state = self.snapshot()
        if Decimal(state["position"]) != 0 or Decimal(state["other_side"]) != 0 or state["trades"]:
            raise CertificationRefused("MARKET_NOT_ISOLATED",
                                       "the authorized market already has a position or trades of this agent")
        self.protected = state["outside_sha256"]
        return state

    def require_protected(self, state):
        if state["outside_sha256"] != self.protected or Decimal(state["other_side"]) != 0:
            raise StopRun("pre-existing positions changed")

    def _attempt(self, *, buy):
        """Gate for EVERY attempt that could reach the trade endpoint."""
        self.precheck()
        if buy:
            self.budget.consume()
        self.pacer.wait()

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
        self._attempt(buy=buy)
        before = self.snapshot()
        self.unread.append(case_id)  # until its trades are read back, this write proves nothing
        try:
            result = self._manual(args).call(**args)
            told, note = {"order_accepted": True, "receipt_ref": result["receipt_ref"]}, "order accepted"
        except self.d.ProviderError as exc:
            self.rate_limited |= exc.code == "RATE_LIMITED" or getattr(exc, "status", None) == 429
            result, told, note = None, {"order_accepted": None}, f"{exc.code}: outcome uncertain"
        try:
            after = self.snapshot()
        except Exception as exc:
            # Say what is known of the order, or a stopped run looks like one that sent nothing.
            self.ctx.log.record(case_id, "BLOCKED", state_before=before, evidence=told,
                                note=f"{note}; state not re-read ({getattr(exc, 'code', type(exc).__name__)}); "
                                     "no retry, no further writes")
            raise StopRun(case_id) from None
        new = sorted(set(after["trades"]) - set(before["trades"]))
        if result is None:
            self.ctx.log.record(case_id, "BLOCKED", state_before=before, state_after=after,
                                note=note + "; reconciled read-only, no retry", evidence={**told, "new_trades": new})
            raise StopRun(case_id)
        matched = [t for t in new if self.d.ref(("simmer-sim-trade:" + t).encode("ascii")) == result["receipt_ref"]]
        self.writes.append((case_id, result["receipt_ref"], matched, new))
        self.unread.remove(case_id)
        try:
            self.require_protected(after)
        except StopRun as stop:
            self.ctx.log.record(case_id, "FAIL", state_before=before, state_after=after, evidence=told,
                                note=f"{stop}; order accepted, no further writes")
            raise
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
        self._attempt(buy=True)  # counted and paced even though it must be refused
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
        self.ctx.log.record("SW-KILL-01", "FAIL", state_before=before, state_after=self.snapshot(),
                            note="automated order was NOT stopped by the HALTED switch")
        raise StopRun("SW-KILL-01")

    def buy_case(self):
        halted = self.switch.state() == "HALTED"
        before, after, new, matched = self.write("SW-LIFE-01", self._args("buy", self.auth.buy_amount_sim, "buy-01"),
                                                 buy=True)
        self.balance_start = before["balance"]
        trade = after["trades"].get(matched[0]) if len(matched) == 1 else None
        bought = Decimal(after["position"]) - Decimal(before["position"])
        # The run owns exactly the shares of ITS trade (correlated by receipt), and
        # the position must have moved by that much, to its last published decimal: any other movement is
        # foreign activity and stops the run before a single SELL.
        shares = Decimal(str(trade.get("shares"))) if trade is not None and trade.get("shares") is not None else None
        ok = (len(new) == 1 and trade is not None and trade.get("action") == "buy"
              and shares is not None and shares > 0 and bought > 0 and abs(bought - shares) < POSITION_STEP)
        if ok:
            self.owned += min(shares, bought)  # never more than either figure
        self.ctx.log.record("SW-LIFE-01", "PASS" if ok else "FAIL", state_before=before, state_after=after,
                            sim_trade_id=matched[0] if matched else None,
                            evidence={"new_trades": len(new), "receipt_matches": len(matched), "trade": trade,
                                      "position_delta": str(bought), "run_owned": str(self.owned)})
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
        self._attempt(buy=True)  # a broken guard would send a second BUY: budget + cooldown apply
        before = self.snapshot()
        refused, code, status = False, None, None
        with self.d.count_trade_posts() as posts:
            try:
                self._manual(args).call(**args)
            except self.d.ProviderError as exc:
                code, status = exc.code, getattr(exc, "status", None)
                # Only the local duplicate refusal counts: AmbiguousOrder /
                # AMBIGUOUS_COMMIT, no provider status, and no trade POST built.
                refused = isinstance(exc, self.d.AmbiguousOrder) and code == "AMBIGUOUS_COMMIT" and status is None
        sent = posts[0]
        after = self.snapshot()
        unchanged = set(after["trades"]) == set(before["trades"])
        ok = refused and sent == 0 and unchanged
        self.ctx.log.record("SW-IDEM-01", "PASS" if ok else "FAIL",
                            state_before=before, state_after=after,
                            evidence={"refused_locally": refused, "code": code, "provider_status": status,
                                      "trade_posts_built": sent, "history_unchanged": unchanged})
        if not ok:
            raise StopRun("SW-IDEM-01")

    def sell_case(self, case_id, quantity, suffix, *, full):
        if not 0 < Decimal(quantity) <= self.owned:
            raise CertificationRefused("SELL_EXCEEDS_RUN_SHARES", "the run sells only the shares it bought")
        before, after, new, matched = self.write(case_id, self._args("sell", quantity, suffix), buy=False)
        trade = after["trades"].get(matched[0]) if len(matched) == 1 else None
        sold = Decimal(before["position"]) - Decimal(after["position"])
        # Two rounded positions can differ from the trade by one whole step; the trade itself cannot.
        exact = abs(sold - Decimal(quantity)) <= POSITION_STEP
        ok = (len(new) == 1 and trade is not None and trade.get("action") == "sell" and exact
              and trade.get("shares") is not None and Decimal(str(trade["shares"])) == Decimal(quantity))
        if exact:
            self.owned -= Decimal(quantity)
        if full:
            ok = ok and self.owned == 0 and Decimal(after["position"]) == 0  # a residue is not a close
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
            try:
                self.require_isolated_market()
            except CertificationRefused as exc:
                for case_id in cases:
                    self.ctx.log.record(case_id, "BLOCKED", note=exc.code + "; no write sent")
                return self.ctx.log.results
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
            if "SW-LIFE-02" in cases:
                self.current = "SW-LIFE-02"
                half = (self.owned / 2).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
                if half <= 0:
                    self.ctx.log.record("SW-LIFE-02", "NOT_VERIFIABLE", note="position too small to split")
                else:
                    self.sell_case("SW-LIFE-02", format(half, "f"), "sell-01", full=False)
            if "SW-LIFE-03" in cases and self.owned > 0:
                self.current = "SW-LIFE-03"
                final = self.sell_case("SW-LIFE-03", format(self.owned, "f"), "sell-02", full=True)
                self._balance_reconciliation(final)
        except StopRun as stop:
            if self.current not in self.ctx.log.results:
                self.ctx.log.record(self.current, "FAIL", note=str(stop) + "; no further writes")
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
        self.ctx.log.record("SW-RECON-02", "PASS" if actual == expected else "FAIL",
                            evidence={"balance_start": self.balance_start, "balance_end": final["balance"],
                                      "expected_from_trades": str(expected), "costs": costs},
                            note="" if actual == expected else "balance does not reconcile with the run's trades")

    def _derived(self):
        results = self.ctx.log.results
        if "SW-RECON-01" in self.auth.cases and self.unread:
            self.ctx.log.record("SW-RECON-01", "BLOCKED", evidence={"not_reconciled": self.unread},
                                note="a write was not read back: one match per write cannot be shown")
        elif "SW-RECON-01" in self.auth.cases and self.writes:
            exact = all(len(m) == 1 and len(n) == 1 for _, _, m, n in self.writes)
            self.ctx.log.record("SW-RECON-01", "PASS" if exact else "FAIL",
                                evidence={"writes": [(c, len(m), len(n)) for c, _, m, n in self.writes]})
        if "SW-FREE-01" in self.auth.cases and self.writes:
            gaps = [b - a for a, b in zip(self.pacer.history, self.pacer.history[1:])]
            within = self.budget.used <= self.budget.maximum and all(g >= 120 for g in gaps)
            if self.rate_limited or not within:
                verdict = "FAIL"
            else:
                verdict = "PASS" if gaps else "NOT_VERIFIABLE"  # one attempt: no cooldown to measure
            self.ctx.log.record("SW-FREE-01", verdict,
                                evidence={"buys_used": self.budget.used, "buys_authorized": self.budget.maximum,
                                          "attempts": len(self.pacer.history),
                                          "min_gap_s": min(gaps) if gaps else None,
                                          "rate_limited": self.rate_limited})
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
