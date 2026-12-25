"""Local PAPER strategy engine: R1 rules decide, one shared PAPER ledger fills.

No network, provider, credential, listener or order dispatch. A trusted caller
supplies reconciled snapshots. Several strategies may hold the same token: each
owns its budget, quantity, basis and P&L, while the simulated depth is shared.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json

from .execution.paper import PaperLedger, Snapshot, _TOKEN, _decimal, _digest, _json, _ts
from .replay.strategy_rules import OfflineRuleStream, compile_replay_strategy
from .storage.journal import KEY, match
from .strategy_config import identifier
from .strategy_rules import Observation

_ZERO = Fraction(0)
# No price condition of its own: the visible book is the limit.
_HIGHEST, _LOWEST = Fraction(1), Fraction(1, 10**18)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_SCHEMA = (
    "CREATE TABLE ps_engine (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, halted INTEGER NOT NULL, halts INTEGER NOT NULL)",
    "CREATE TABLE ps_strategies (id TEXT PRIMARY KEY, token TEXT NOT NULL, spec TEXT NOT NULL, state TEXT NOT NULL,"
    " qty TEXT NOT NULL, basis TEXT NOT NULL, realized TEXT NOT NULL, fees TEXT NOT NULL,"
    " entries INTEGER NOT NULL,"
    " rules TEXT, seen INTEGER, pending TEXT)",
    "CREATE TABLE ps_events (seq INTEGER PRIMARY KEY, strategy TEXT, stamp INTEGER NOT NULL, kind TEXT NOT NULL,"
    " receipt INTEGER UNIQUE, detail TEXT NOT NULL)",
)
# Added after version 1: created on open, so an existing account keeps working.
_ADDED = (
    # A provider's token can be longer than an R1 market name: this links the two.
    "CREATE TABLE IF NOT EXISTS ps_markets (market TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL,"
    " provider TEXT NOT NULL, reference TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS ps_cashouts (request TEXT PRIMARY KEY, strategy TEXT NOT NULL, token TEXT NOT NULL,"
    " quantity TEXT, expires INTEGER NOT NULL, status TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS ps_events_kind ON ps_events(kind,strategy,seq)",
)
_NOTES = {"SERVICE_STARTED", "SERVICE_STOPPED", "FEED_UP", "FEED_DOWN", "FEED_DENIED", "RESULT_UNUSABLE"}
_STATES = {"start": ({"STOPPED"}, "RUNNING"), "stop": ({"RUNNING"}, "STOPPED"), "remove": ({"STOPPED"}, "REMOVED")}


class EngineError(ValueError):
    """Fixed diagnostics; never echoes a caller value."""


def _specification(recipe, budget, max_quantity, max_positions, stop_loss, take_profit):
    market, branches = compile_replay_strategy(recipe)
    cash, cap = _decimal(budget), _decimal(max_quantity)
    if cash <= 0 or cap <= 0 or type(max_positions) is not int or not 1 <= max_positions <= 10000:
        raise EngineError("ENGINE_LIMITS")
    for value, top in ((stop_loss, 1), (take_profit, None)):
        if value is not None and (_decimal(value) <= 0 or top is not None and _decimal(value) > top):
            raise EngineError("ENGINE_LIMITS")
    return market, branches, _json({"recipe": recipe, "budget": budget, "max_quantity": max_quantity, "max_positions": max_positions,
                                    "stop_loss": stop_loss, "take_profit": take_profit})


class PaperStrategyEngine:
    """One writer for a dedicated PAPER account; opening it never starts anything."""

    def __init__(self, ledger):
        if type(ledger) is not PaperLedger or ledger._read_only:
            raise EngineError("ENGINE_LEDGER")
        self._ledger = ledger
        # In memory on purpose: after a restart, or a halt from anywhere, an operator
        # must arm it again. Holds the number of halts seen when it was armed.
        self._armed = None
        with ledger._connect() as con:
            names = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "ps_engine" not in names:
                if "sr_switch" in names or con.execute("SELECT 1 FROM receipts LIMIT 1").fetchone() or (
                        "paper_orders" in names and con.execute("SELECT 1 FROM paper_orders LIMIT 1").fetchone()):
                    raise EngineError("ENGINE_ACCOUNT_IN_USE")
                for statement in _SCHEMA:
                    con.execute(statement)
                con.execute("INSERT INTO ps_engine VALUES (1,1,0,0)")
            elif con.execute("SELECT version FROM ps_engine").fetchall() != [(1,)]:
                raise EngineError("ENGINE_VERSION")
            for statement in _ADDED:
                con.execute(statement)
            self._replay(con)

    # Operator actions ---------------------------------------------------

    def arm(self):
        with self._ledger._connect() as con:
            self._armed = con.execute("SELECT halts FROM ps_engine").fetchone()[0]

    def disarm(self):
        self._armed = None

    def halt(self, *, now_ms):
        """Persistent kill switch: no evaluation or fill, and nothing left waiting."""
        self._armed = None
        with self._ledger._connect() as con:
            con.execute("UPDATE ps_engine SET halted=1,halts=halts+1")
            con.execute("UPDATE ps_strategies SET pending=NULL")
            con.execute("UPDATE ps_cashouts SET status='CANCELLED' WHERE status='WAITING'")
            self._event(con, None, _ts(now_ms), "HALTED")

    def release(self, *, now_ms):
        with self._ledger._connect() as con:
            con.execute("UPDATE ps_engine SET halted=0")
            self._event(con, None, _ts(now_ms), "RELEASED")

    def register_market(self, market, *, token, provider, reference, now_ms):
        """Bind a local market name to one provider outcome. A binding never changes."""
        market, token = identifier(market), match(_TOKEN, token)
        row = (market, token, identifier(provider), _json(reference))
        with self._ledger._connect() as con:
            old = con.execute("SELECT * FROM ps_markets WHERE market=? OR token=?", (market, token)).fetchall()
            if old == [row]:
                return
            if old:
                raise EngineError("ENGINE_MARKET_BOUND")
            con.execute("INSERT INTO ps_markets VALUES (?,?,?,?)", row)
            self._event(con, None, _ts(now_ms), "MARKET_ADDED", detail={"market": market})

    def markets(self):
        with self._ledger._connect() as con:
            return {token: {"market": market, "provider": provider, "reference": json.loads(reference)}
                    for market, token, provider, reference in con.execute("SELECT * FROM ps_markets")}

    def create(self, strategy, *, token, recipe, budget, max_quantity, max_positions, now_ms,
               stop_loss=None, take_profit=None):
        """Register a stopped strategy. Its budget is taken from the account's free cash.

        budget caps the cost still open plus losses (profits do not raise it), max_quantity the shares held,
        max_positions the entries opened since the strategy was last flat.
        """
        strategy, token = identifier(strategy), match(_TOKEN, token)
        market, _, spec = _specification(recipe, budget, max_quantity, max_positions, stop_loss, take_profit)
        with self._ledger._connect() as con:
            bound = con.execute("SELECT token FROM ps_markets WHERE market=?", (market,)).fetchone()
            if token != (bound[0] if bound else market):
                raise EngineError("ENGINE_MARKET")
            if self._ledger._untradeable(con, token):
                raise EngineError("ENGINE_MARKET_SETTLED")
            if con.execute("SELECT 1 FROM ps_strategies WHERE id=?", (strategy,)).fetchone():
                raise EngineError("ENGINE_STRATEGY_EXISTS")
            self._replay(con)
            # Profits stay reserved too: lost again, they must not eat another strategy's budget.
            promised = sum((_decimal(json.loads(spec)["budget"]) + Fraction(realized) - Fraction(basis)
                            for spec, realized, basis in con.execute(
                                "SELECT spec,realized,basis FROM ps_strategies WHERE state!='REMOVED'")), _ZERO)
            if promised + _decimal(budget) > self._ledger._wallet(con)[0]:
                raise EngineError("ENGINE_BUDGET_UNFUNDED")
            con.execute("INSERT INTO ps_strategies VALUES (?,?,?,'STOPPED','0','0','0','0',0,NULL,NULL,NULL)",
                        (strategy, token, spec))
            self._event(con, strategy, _ts(now_ms), "CREATED")

    def change(self, strategy, verb, *, now_ms):
        """start, stop or remove. Stopping never sells; a strategy with holdings cannot be removed."""
        if verb not in _STATES:
            raise EngineError("ENGINE_TRANSITION")
        allowed, target = _STATES[verb]
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            if row["state"] not in allowed or verb == "remove" and Fraction(row["qty"]):
                raise EngineError("ENGINE_TRANSITION")
            if verb == "start" and self._ledger._untradeable(con, row["token"]):
                raise EngineError("ENGINE_MARKET_SETTLED")
            con.execute("UPDATE ps_strategies SET state=?,pending=NULL WHERE id=?", (target, row["id"]))
            self._event(con, row["id"], _ts(now_ms), target)

    def cashout(self, strategy, *, quantity, snapshot, now_ms, request):
        """Explicit partial or total simulated exit, only from this strategy's own quantity."""
        now_ms, request, quantity = _ts(now_ms), identifier(request), _decimal(quantity)
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            key = _digest(["ps-cashout-v1", row["id"], request])
            # The first answer is final: a repeated request never sells twice.
            old = con.execute("SELECT intent,payload FROM receipts WHERE request_key=?", (key,)).fetchone()
            if old:
                if old[0] != self._intent(row["token"], "SELL", quantity):
                    raise EngineError("ENGINE_REQUEST_REUSED")
                return json.loads(old[1])
            if con.execute("SELECT halted FROM ps_engine").fetchone() != (0,):
                raise EngineError("ENGINE_HALTED")
            if not 0 < quantity <= Fraction(row["qty"]):
                raise EngineError("ENGINE_QUANTITY")
            self._replay(con)
            self._book(snapshot, row["token"], now_ms)
            return self._fill(con, row, "SELL", quantity, snapshot, now_ms, key, "CASHOUT")

    def ask_cashout(self, strategy, *, request, now_ms, expires_after_s, quantity=None):
        """Queue an exit for the next qualified book; without a quantity, everything held then."""
        now_ms, request = _ts(now_ms), identifier(request)
        if quantity is not None and _decimal(quantity) <= 0 or type(expires_after_s) is not int or not 1 <= expires_after_s <= 86400:
            raise EngineError("ENGINE_LIMITS")
        with self._ledger._connect() as con:
            row = self._row(con, strategy)
            old = con.execute("SELECT strategy,quantity,status FROM ps_cashouts WHERE request=?", (request,)).fetchone()
            if old:
                if old[:2] != (row["id"], quantity):
                    raise EngineError("ENGINE_REQUEST_REUSED")
                return old[2]
            if con.execute("SELECT halted FROM ps_engine").fetchone() != (0,):
                raise EngineError("ENGINE_HALTED")
            if not Fraction(row["qty"]) or quantity is not None and _decimal(quantity) > Fraction(row["qty"]):
                raise EngineError("ENGINE_QUANTITY")
            con.execute("INSERT INTO ps_cashouts VALUES (?,?,?,?,?,'WAITING')",
                        (request, row["id"], row["token"], quantity, now_ms + expires_after_s * 1000))
            self._event(con, row["id"], now_ms, "CASHOUT_ASKED", detail={"request": request})
            return "WAITING"

    def serve_cashouts(self, snapshot, *, now_ms):
        """Fill queued exits on this book, each at most once.

        A partial sale is final. With no bid at all the request waits until it expires.
        """
        now_ms, served = _ts(now_ms), []
        with self._ledger._connect() as con:
            if not self._ready(con):
                return served
            for request, strategy, quantity, expires in con.execute(
                    "SELECT request,strategy,quantity,expires FROM ps_cashouts WHERE token=? AND status='WAITING'"
                    " ORDER BY rowid", (snapshot.token,)).fetchall():
                row = self._row(con, strategy)
                held = Fraction(row["qty"])
                if now_ms >= expires:
                    status = "EXPIRED"
                elif not held:
                    status = "NOTHING_TO_SELL"
                else:
                    wanted = held if quantity is None else min(held, _decimal(quantity))
                    con.execute("SAVEPOINT ps_asked")
                    try:
                        status = self._fill(con, row, "SELL", wanted, snapshot, now_ms,
                                            _digest(["ps-asked-cashout-v1", request]), "CASHOUT")["status"]
                    except ValueError:
                        con.execute("ROLLBACK TO ps_asked")
                        break  # this book is not usable: wait for another one
                    else:
                        if status == "UNFILLED":
                            con.execute("ROLLBACK TO ps_asked")
                            continue
                    finally:
                        con.execute("RELEASE ps_asked")
                con.execute("UPDATE ps_cashouts SET status=? WHERE request=?", (status, request))
                served.append((request, status))
            self._reconcile(con)
        return served

    def settle(self, token, *, outcome, evidence_id, now_ms, payout=None):
        """Close a finished market for every strategy, from an explicit provider result.

        Allowed while halted: it is accounting, not trading. Its strategies stop.
        """
        token, evidence_id, now_ms = match(_TOKEN, token), match(KEY, evidence_id), _ts(now_ms)
        if outcome not in ("RESOLVED", "VOID") or (outcome == "VOID") != (payout is None):
            raise EngineError("ENGINE_RESULT")
        ratio = _decimal(payout) if payout is not None else None
        if ratio is not None and ratio > 1:
            raise EngineError("ENGINE_RESULT")
        with self._ledger._connect() as con:
            if self._ledger._resolution(con, token) is not None:
                return None  # the first result is final
            self._replay(con)
            receipt = self._ledger._settle(con, token, outcome, None if ratio is None else str(ratio), evidence_id)
            self._event(con, None, now_ms, "MARKET_SETTLED", receipt["sequence"], {"status": outcome, "payout": receipt["payout"]})
            for (strategy,) in con.execute("SELECT id FROM ps_strategies WHERE token=? AND state!='REMOVED' ORDER BY id",
                                           (token,)).fetchall():
                row = self._row(con, strategy)
                account = [Fraction(row[name]) for name in ("qty", "basis", "realized", "fees")]
                self._post_result(account, receipt["payout"])
                con.execute("UPDATE ps_strategies SET state='STOPPED',qty='0',basis='0',realized=?,entries=0,pending=NULL"
                            " WHERE id=?", (str(account[2]), strategy))
                self._event(con, strategy, now_ms, "SETTLED",
                            detail={"quantity": row["qty"], "net": str(account[2] - Fraction(row["realized"]))})
            con.execute("UPDATE ps_cashouts SET status='SETTLED' WHERE token=? AND status='WAITING'", (token,))
            self._reconcile(con)
            return receipt

    def watched(self):
        """Tokens that still need a feed (a running strategy, or something held), with their last start.

        A later start is a new explicit request, also for a feed that a provider refused.
        """
        with self._ledger._connect() as con:
            return {token: started or 0 for token, started in con.execute(
                "SELECT token,max((SELECT max(seq) FROM ps_events e WHERE e.kind='RUNNING' AND e.strategy=s.id))"
                " FROM ps_strategies s WHERE token IN"
                " (SELECT token FROM ps_strategies WHERE state='RUNNING' OR qty!='0') GROUP BY token")}

    def behind(self, token, stamp):
        """Whether a later book was already used, so this one cannot be evaluated."""
        with self._ledger._connect() as con:
            return con.execute("SELECT 1 FROM ps_strategies WHERE token=? AND seen>? UNION ALL"
                               " SELECT 1 FROM books WHERE token=? AND stamp>? LIMIT 1", (token, stamp, token, stamp)).fetchone() is not None

    def wants(self, token, stamp):
        """Whether a book of this time could still change anything."""
        with self._ledger._connect() as con:
            return con.execute(
                "SELECT 1 FROM ps_strategies WHERE token=? AND state='RUNNING' AND (seen IS NULL OR seen<?)"
                " UNION ALL SELECT 1 FROM ps_cashouts WHERE token=? AND status='WAITING' LIMIT 1",
                (token, stamp, token)).fetchone() is not None

    def note(self, kind, *, now_ms, **detail):
        """Persist an operating fact (service or feed) next to the trades it explains."""
        if kind not in _NOTES:
            raise EngineError("ENGINE_NOTE")
        with self._ledger._connect() as con:
            if kind == "SERVICE_STARTED":
                last = con.execute("SELECT kind FROM ps_events WHERE kind LIKE 'SERVICE_%' ORDER BY seq DESC LIMIT 1").fetchone()
                detail["after_crash"] = last == ("SERVICE_STARTED",)
            self._event(con, None, _ts(now_ms), kind, detail=detail)

    # Evaluation ---------------------------------------------------------

    def step(self, snapshot, *, now_ms):
        """Offer one reconciled book to every running strategy of its token.

        A rule sees this book; its action can only fill on a strictly later one,
        as in the R1 replay. A stop loss or take profit fills on this book.
        """
        now_ms = _ts(now_ms)
        with self._ledger._connect() as con:
            if not self._ready(con):
                return {"status": "NOT_ARMED", "results": []}
            try:
                bids, asks = self._book(snapshot, getattr(snapshot, "token", None), now_ms)
            except ValueError:
                return {"status": "NO_QUALIFIED_BOOK", "results": []}
            results = []
            ids = [row[0] for row in con.execute(
                "SELECT id FROM ps_strategies WHERE token=? AND state='RUNNING' ORDER BY id", (snapshot.token,))]
            # Shared depth is served in turn. The digest matters: round-second
            # timestamps alone would always put the same strategy first.
            turn = int(_digest(snapshot.event_ms), 16) % len(ids) if ids else 0
            for strategy in ids[turn:] + ids[:turn]:
                con.execute("SAVEPOINT ps_strategy")
                try:
                    outcome = self._evaluate(con, self._row(con, strategy), snapshot, bids, asks, now_ms)
                except ValueError:
                    con.execute("ROLLBACK TO ps_strategy")
                    outcome = ["DENIED"]
                con.execute("RELEASE ps_strategy")
                results.append({"strategy": strategy, "outcome": outcome})
            self._reconcile(con)
            return {"status": "EVALUATED", "results": results}

    def _evaluate(self, con, row, snapshot, bids, asks, now_ms):
        stamp = snapshot.event_ms
        if row["seen"] is not None and stamp <= row["seen"]:
            return ["NOT_NEW"]
        spec, outcome, pending = json.loads(row["spec"]), [], json.loads(row["pending"] or "null")
        if pending:
            if max(stamp, now_ms) >= pending["expires_ms"]:
                outcome.append("EXPIRED")
            else:
                key = _digest(["ps-rule-v1", row["id"], pending["decided_ms"]])
                outcome.append(self._attempt(con, row, spec, pending, snapshot, now_ms, key))
            row = self._row(con, row["id"])
        if Fraction(row["qty"]) and (spec["stop_loss"] or spec["take_profit"]):
            reason = self._protect(con, row, spec, snapshot, now_ms)
            if reason in {"STOP_LOSS", "TAKE_PROFIT"}:
                self._fill(con, row, "SELL", Fraction(row["qty"]), snapshot, now_ms,
                           _digest(["ps-exit-v1", row["id"], stamp]), reason)
            if reason:
                outcome.append(reason)
        _, branches = compile_replay_strategy(spec["recipe"])
        stream = (OfflineRuleStream.from_checkpoint(branches, json.loads(row["rules"])) if row["rules"]
                  else OfflineRuleStream(branches))
        at = _EPOCH + timedelta(milliseconds=stamp)
        action, _, _, _ = stream.advance(self._fields(bids, asks, at), at=at)
        decided = None
        if action is not None and not {"STOP_LOSS", "TAKE_PROFIT"} & set(outcome):
            decided = _json({"side": action.action.upper(), "quantity": str(action.quantity), "decided_ms": stamp,
                             "expires_ms": stamp + action.expires_after_s * 1000})
            outcome.append("DECIDED")
        con.execute("UPDATE ps_strategies SET rules=?,seen=?,pending=? WHERE id=?",
                    (_json(stream.checkpoint()), stamp, decided, row["id"]))
        return outcome or ["NO_ACTION"]

    def _protect(self, con, row, spec, snapshot, now_ms):
        """Threshold on what a full exit would really return: this book less the depth already used."""
        qty, basis = Fraction(row["qty"]), Fraction(row["basis"])
        con.execute("SAVEPOINT ps_exit")
        try:
            trial = self._ledger._match(con, _digest(["ps-exit-trial-v1", row["id"], snapshot.event_ms]), row["token"], "SELL",
                                        qty, _LOWEST, self._intent(row["token"], "SELL", qty), snapshot, now_ms)
        finally:
            con.execute("ROLLBACK TO ps_exit")
            con.execute("RELEASE ps_exit")
        if trial["status"] != "FILLED":
            return "EXIT_DEPTH_INSUFFICIENT"  # nothing is sold: see the documentation
        change = (Fraction(trial["gross"]) - Fraction(trial["fee"]) - basis) / basis
        if spec["stop_loss"] and change <= -_decimal(spec["stop_loss"]):
            return "STOP_LOSS"
        return "TAKE_PROFIT" if spec["take_profit"] and change >= _decimal(spec["take_profit"]) else None

    def _attempt(self, con, row, spec, pending, snapshot, now_ms, key):
        side, wanted, held = pending["side"], Fraction(pending["quantity"]), Fraction(row["qty"])
        if side == "SELL":
            if not held:
                return "NOTHING_TO_SELL"
            sold = self._fill(con, row, side, min(wanted, held), snapshot, now_ms, key, "RULE")
            return "SELL_" + sold["status"]
        if held + wanted > _decimal(spec["max_quantity"]):
            return "MAX_QUANTITY"
        if row["entries"] >= spec["max_positions"]:
            return "MAX_POSITIONS"
        con.execute("SAVEPOINT ps_buy")
        bought = self._fill(con, row, side, wanted, snapshot, now_ms, key, "RULE")
        after = self._row(con, row["id"])
        over = Fraction(after["basis"]) > self._allowance(spec, after["realized"])
        if over:
            con.execute("ROLLBACK TO ps_buy")
        con.execute("RELEASE ps_buy")
        return "BUDGET" if over else "BUY_" + bought["status"]

    def _fill(self, con, row, side, quantity, snapshot, now_ms, key, reason):
        receipt = self._ledger._match(con, key, row["token"], side, quantity, _HIGHEST if side == "BUY" else _LOWEST,
                                      self._intent(row["token"], side, quantity), snapshot, now_ms)
        filled, gross, fee = (Fraction(receipt[name]) for name in ("quantity", "gross", "fee"))
        account = [Fraction(row[name]) for name in ("qty", "basis", "realized", "fees")]
        self._post(account, side, filled, gross, fee)
        # Entries share one average cost, so a partial exit cannot close one of them.
        entries = 0 if not account[0] else row["entries"] + (side == "BUY" and filled > 0)
        con.execute("UPDATE ps_strategies SET qty=?,basis=?,realized=?,fees=?,entries=? WHERE id=?",
                    (*map(str, account), entries, row["id"]))
        self._event(con, row["id"], now_ms, reason, receipt["sequence"],
                    {"side": side, "status": receipt["status"], "quantity": receipt["quantity"]})
        return receipt

    # Reports ------------------------------------------------------------

    def report(self):
        """Every strategy with its own accounts, reconciled with the shared ledger."""
        with self._ledger._connect() as con:
            self._replay(con)
            cash, _ = self._ledger._wallet(con)
            halted, armed = con.execute("SELECT halted FROM ps_engine").fetchone()[0], self._ready(con)
            rows = [self._row(con, row[0]) for row in con.execute("SELECT id FROM ps_strategies ORDER BY id")]
            return {"mode": "PAPER", "unit": "PAPER", "armed": armed, "halted": bool(halted), "cash": str(cash),
                    "strategies": [{
                        "strategy": row["id"], "market": json.loads(row["spec"])["recipe"]["market"], "token": row["token"], "state": row["state"],
                        "budget": json.loads(row["spec"])["budget"], "quantity": row["qty"], "basis": row["basis"],
                        "realized_net": row["realized"], "fees": row["fees"], "open_entries": row["entries"], "waiting": row["pending"] is not None,
                        "last_book_ms": row["seen"]} for row in rows]}

    def events(self, *, after=0, limit=100):
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise EngineError("ENGINE_PAGE")
        with self._ledger._connect() as con:
            return [{"seq": seq, "strategy": strategy, "at_ms": stamp, "kind": kind, "receipt": receipt,
                     **json.loads(detail)} for seq, strategy, stamp, kind, receipt, detail in con.execute(
                         "SELECT * FROM ps_events WHERE seq>? ORDER BY seq LIMIT ?", (after, limit))]

    # Internals ----------------------------------------------------------

    def _ready(self, con):
        halted, halts = con.execute("SELECT halted,halts FROM ps_engine").fetchone()
        return not halted and self._armed == halts

    @staticmethod
    def _allowance(spec, realized):
        """Losses use the budget up; profits stay in the account as free cash."""
        return _decimal(spec["budget"]) + min(_ZERO, Fraction(realized))

    @staticmethod
    def _intent(token, side, quantity):
        return _digest([token, side, str(quantity), str(_HIGHEST if side == "BUY" else _LOWEST)])

    def _replay(self, con):
        """Rebuild every strategy's account from its own receipts; run when opened, changed or reported."""
        accounts, tokens = {}, {}
        for strategy, token in con.execute("SELECT id,token FROM ps_strategies"):
            accounts[strategy], tokens[strategy] = [_ZERO] * 4, token
        for strategy, payload in con.execute("SELECT e.strategy,r.payload FROM ps_events e JOIN receipts r"
                                             " ON r.seq=e.receipt ORDER BY e.seq"):
            receipt = json.loads(payload)
            if receipt["side"] == "SETTLE":  # one receipt closes the market for every strategy
                for name in [name for name, token in tokens.items() if token == receipt["token"]]:
                    self._post_result(accounts[name], receipt["payout"])
                continue
            filled, gross, fee = (Fraction(receipt[name]) for name in ("quantity", "gross", "fee"))
            account = accounts.get(strategy)
            if account is None or receipt["side"] == "SELL" and filled > account[0]:
                raise EngineError("ENGINE_RECONCILIATION")
            self._post(account, receipt["side"], filled, gross, fee)
        for strategy, *stored in con.execute("SELECT id,qty,basis,realized,fees FROM ps_strategies"):
            if [Fraction(value) for value in stored] != accounts[strategy]:
                raise EngineError("ENGINE_RECONCILIATION")
        self._reconcile(con)

    @staticmethod
    def _post_result(account, payout):
        """A void market gives the cost back."""
        if payout is not None:
            account[2] += account[0] * Fraction(payout) - account[1]
        account[0] = account[1] = _ZERO

    @staticmethod
    def _post(account, side, filled, gross, fee):
        """account: quantity, basis, realized, fees."""
        if side == "BUY":
            account[0] += filled
            account[1] += gross + fee
        elif filled:
            released = account[1] * filled / account[0]
            account[0] -= filled
            account[1] -= released
            account[2] += gross - fee - released
        account[3] += fee

    def _reconcile(self, con):
        """Strategy accounts must add up to the ledger, or nothing continues."""
        held, spent = {}, _ZERO
        for token, qty, basis, realized in con.execute("SELECT token,qty,basis,realized FROM ps_strategies"):
            held[token] = held.get(token, _ZERO) + Fraction(qty)
            spent += Fraction(basis) - Fraction(realized)
        stored = {token: Fraction(qty) for token, qty in con.execute("SELECT token,qty FROM positions")}
        orphan = con.execute("SELECT 1 FROM receipts r LEFT JOIN ps_events e ON e.receipt=r.seq"
                             " WHERE e.receipt IS NULL LIMIT 1").fetchone()
        if (orphan or {k: v for k, v in held.items() if v} != stored
                or self._ledger.initial - spent != self._ledger._wallet(con)[0]):
            raise EngineError("ENGINE_RECONCILIATION")

    def _book(self, snapshot, token, now_ms):
        if type(snapshot) is not Snapshot:
            raise EngineError("ENGINE_SNAPSHOT")
        return snapshot.normalized(token, now_ms=now_ms, freshness_ms=self._ledger.freshness)

    @staticmethod
    def _fields(bids, asks, at):
        """A missing side stays missing, so its rules are UNKNOWN; never a zero."""
        values = {}
        if bids:
            values |= {"bid_micros": bids[0][0] * 10**6, "bid_qty": bids[0][1]}
        if asks:
            values |= {"ask_micros": asks[0][0] * 10**6, "ask_qty": asks[0][1]}
        if bids and asks:
            values["spread_micros"] = values["ask_micros"] - values["bid_micros"]
        exact = {}
        for name, value in values.items():
            scaled = value * 10**12
            if scaled.denominator == 1:  # otherwise not representable: left out, not rounded
                whole, part = divmod(scaled.numerator, 10**12)
                exact[name] = Observation(f"{whole}.{part:012d}", at)
        return exact

    @staticmethod
    def _row(con, strategy):
        cursor = con.execute("SELECT * FROM ps_strategies WHERE id=?", (identifier(strategy),))
        found = cursor.fetchone()
        if found is None:
            raise EngineError("ENGINE_STRATEGY_UNKNOWN")
        return dict(zip((column[0] for column in cursor.description), found, strict=True))

    @staticmethod
    def _event(con, strategy, stamp, kind, receipt=None, detail=None):
        con.execute("INSERT INTO ps_events(strategy,stamp,kind,receipt,detail) VALUES (?,?,?,?,?)",
                    (strategy, stamp, kind, receipt, _json(detail or {})))
