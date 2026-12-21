"""Owner-local, fixture-only PAPER scheduler. No provider or remote dispatch."""
import json
from fractions import Fraction

from .execution.paper import PaperLedger, Snapshot, _TOKEN, _decimal, _digest, _json, _ts
from .risk.paper_exit import decide_paper_exit
from .strategy_config import identifier
from .storage.journal import match


class PaperRuntime:
    """One dedicated PAPER account; authorization and receipts commit together."""

    def __init__(self, ledger):
        if type(ledger) is not PaperLedger or ledger._read_only:
            raise ValueError("Writable local PAPER ledger required")
        self._ledger = ledger
        with ledger._connect() as con:
            orders = con.execute("SELECT 1 FROM sqlite_master WHERE name='paper_orders'").fetchone()
            if orders and con.execute("SELECT 1 FROM paper_orders LIMIT 1").fetchone():
                raise ValueError("Runtime cannot adopt a PAPER account with existing orders")
            for stmt in (
                "CREATE TABLE IF NOT EXISTS sr_switch (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL)",
                "CREATE TABLE IF NOT EXISTS sr_grants (grant_id TEXT PRIMARY KEY, strategy TEXT NOT NULL, principal TEXT NOT NULL, expires INTEGER NOT NULL, allowed_kind TEXT NOT NULL, version INTEGER NOT NULL, interval_ms INTEGER NOT NULL, revoked INTEGER NOT NULL)",
                "CREATE TABLE IF NOT EXISTS sr_runs (strategy TEXT NOT NULL, run TEXT NOT NULL, intent TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(strategy,run))",
                "CREATE TABLE IF NOT EXISTS sr_owned (token TEXT PRIMARY KEY, strategy TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS sr_receipts (sequence INTEGER PRIMARY KEY, strategy TEXT NOT NULL, run TEXT NOT NULL, leg INTEGER NOT NULL, UNIQUE(strategy,run,leg))",
                "CREATE TABLE IF NOT EXISTS sr_ticks (strategy TEXT PRIMARY KEY, stamp INTEGER NOT NULL)",
                "CREATE TABLE IF NOT EXISTS sr_clock (id INTEGER PRIMARY KEY CHECK(id=1), stamp INTEGER NOT NULL)",
            ):
                con.execute(stmt)
            con.execute("INSERT OR IGNORE INTO sr_switch VALUES (1,0)")
            con.execute("INSERT OR IGNORE INTO sr_clock VALUES (1,0)")
            self._assert_managed(con)

    @staticmethod
    def _assert_managed(con):
        if con.execute("SELECT 1 FROM receipts r LEFT JOIN sr_receipts s ON r.seq=s.sequence WHERE s.sequence IS NULL LIMIT 1").fetchone():
            raise ValueError("Runtime requires a dedicated, fully attributed PAPER account")

    def enable(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Explicit local switch required")
        with self._ledger._connect() as con:
            con.execute("UPDATE sr_switch SET enabled=? WHERE id=1", (int(enabled),))

    def grant(self, grant_id, strategy, principal, *, expires, kind, version, interval_ms):
        self._kind(kind)
        with self._ledger._connect() as con:
            con.execute("INSERT INTO sr_grants VALUES (?,?,?,?,?,?,?,0)",
                        (identifier(grant_id), identifier(strategy), identifier(principal), _ts(expires), kind, _ts(version), _ts(interval_ms)))

    def revoke(self, grant_id):
        with self._ledger._connect() as con:
            if not con.execute("UPDATE sr_grants SET revoked=1 WHERE grant_id=?", (identifier(grant_id),)).rowcount:
                raise ValueError("Unknown grant")

    def result(self, strategy, run):
        """Read committed evidence after crash; no retry or network."""
        with self._ledger._connect() as con:
            row = con.execute("SELECT result FROM sr_runs WHERE strategy=? AND run=?",
                              (identifier(strategy), identifier(run))).fetchone()
            return json.loads(row[0]) if row else None

    @staticmethod
    def _kind(kind):
        if type(kind) is not str or kind not in {"MONITOR", "MANUAL_EXIT", "BATCH", "DUTCHING"}:
            raise ValueError("Unknown PAPER tick kind")

    def tick(self, *, grant, strategy, principal, run, version, now_ms, interval_ms, kind, legs):
        """Process one due time slot with explicit trusted synthetic snapshots.

        A leg is (token, side, decimal quantity, decimal limit, snapshot,
        stop_loss, take_profit). Only MONITOR uses thresholds, and only SELL.
        MANUAL_EXIT uses a distinct caller principal; fixture grants are local.
        """
        strategy, run, principal, grant = map(identifier, (strategy, run, principal, grant))
        now_ms, interval_ms, version = map(_ts, (now_ms, interval_ms, version))
        self._kind(kind)
        if type(legs) not in (tuple, list) or not 1 <= len(legs) <= 30:
            raise ValueError("Invalid fixture legs")
        spec = []
        for token, side, quantity, limit, snapshot, stop, profit in legs:
            match(_TOKEN, token)
            if (side not in {"BUY", "SELL"} or (kind in {"MONITOR", "MANUAL_EXIT"} and side != "SELL")
                    or not 0 < _decimal(quantity) or not 0 < _decimal(limit) <= 1
                    or type(snapshot) is not Snapshot):
                raise ValueError("Invalid PAPER fixture leg")
            if kind == "MONITOR":
                if stop is None and profit is None:
                    raise ValueError("Expected a PAPER exit threshold")
                for threshold in (stop, profit):
                    if threshold is not None and _decimal(threshold) <= 0:
                        raise ValueError("Invalid threshold")
            elif stop is not None or profit is not None:
                raise ValueError("Threshold outside monitor")
            spec.append([token, side, quantity, limit, stop, profit])
        request = _digest([strategy, principal, version, interval_ms, kind, spec])
        with self._ledger._connect() as con:
            self._assert_managed(con)
            if (con.execute("SELECT enabled FROM sr_switch WHERE id=1").fetchone() != (1,)
                    and kind != "MANUAL_EXIT"):
                raise ValueError("PAPER automation disabled")
            grant_row = con.execute("SELECT strategy,principal,expires,allowed_kind,version,interval_ms,revoked FROM sr_grants WHERE grant_id=?",
                                    (grant,)).fetchone()
            if grant_row is None or grant_row[:2] != (strategy, principal) or grant_row[2] <= now_ms or grant_row[3:6] != (kind, version, interval_ms) or grant_row[6]:
                raise ValueError("PAPER grant unavailable")
            if con.execute("SELECT stamp FROM sr_clock WHERE id=1").fetchone()[0] > now_ms:
                raise ValueError("Regressing PAPER runtime clock")
            prior = con.execute("SELECT intent,result FROM sr_runs WHERE strategy=? AND run=?", (strategy,run)).fetchone()
            if prior:
                if prior[0] != request:
                    raise ValueError("PAPER runtime intent already used")
                return json.loads(prior[1])
            previous = con.execute("SELECT stamp FROM sr_ticks WHERE strategy=?", (strategy,)).fetchone()
            if kind != "MANUAL_EXIT" and previous and now_ms - previous[0] < interval_ms:
                raise ValueError("PAPER strategy not due")
            out = []
            for index, leg in enumerate(legs):
                con.execute("SAVEPOINT paper_leg")
                try:
                    out.append(self._leg(con, strategy, run, index, kind, now_ms, leg))
                except ValueError:
                    con.execute("ROLLBACK TO paper_leg")
                    out.append({"leg": index, "status": "DENIED", "receipt": None})
                finally:
                    con.execute("RELEASE paper_leg")
            record = {"environment": "PAPER", "strategy": strategy, "run": run, "kind": kind,
                      "version": version, "observed_ms": now_ms, "legs": out}
            con.execute("INSERT INTO sr_runs VALUES (?,?,?,?)", (strategy, run, request, _json(record)))
            if kind != "MANUAL_EXIT":
                con.execute("INSERT OR REPLACE INTO sr_ticks VALUES (?,?)", (strategy, now_ms))
            con.execute("UPDATE sr_clock SET stamp=? WHERE id=1", (now_ms,))
            return record

    def _leg(self, con, strategy, run, index, kind, now_ms, leg):
        token, side, size, price, snapshot, stop, profit = leg
        qty, limit = _decimal(size), _decimal(price)
        owner = con.execute("SELECT strategy FROM sr_owned WHERE token=?", (token,)).fetchone()
        if owner and owner != (strategy,):
            raise ValueError("PAPER token belongs to another strategy")
        reason = None
        if kind == "MONITOR":
            held, basis = self._ledger._position(con, token)
            if held <= 0 or qty > held or self._ledger._untradeable(con, token):
                raise ValueError("No matching PAPER holding")
            decision = decide_paper_exit(
                mode="PAPER", token=token, quantity=qty, basis=basis * qty / held, snapshot=snapshot,
                now_ms=now_ms, freshness_ms=self._ledger.freshness,
                fee_rate=self._fee_text, stop_loss=stop, take_profit=profit)
            reason = decision.reason
            if reason not in {"STOP_LOSS", "TAKE_PROFIT"}:
                return {"leg": index, "status": reason, "receipt": None}
        key = _digest(["r101-paper-v1", strategy, run, index])
        receipt = self._ledger._match(con, key, token, side, qty, limit,
                                     _digest([token, side, str(qty), str(limit)]), snapshot, now_ms)
        if Fraction(receipt["position_quantity"]) > 0:
            con.execute("INSERT OR IGNORE INTO sr_owned VALUES (?,?)", (token, strategy))
        else:
            con.execute("DELETE FROM sr_owned WHERE token=? AND strategy=?", (token, strategy))
        con.execute("INSERT INTO sr_receipts VALUES (?,?,?,?)", (receipt["sequence"],strategy,run,index))
        return {"leg": index, "status": receipt["status"], "trigger": reason, "receipt": receipt}

    @property
    def _fee_text(self):
        amount = self._ledger.rate * 10**18
        return f"0.{int(amount):018d}"
