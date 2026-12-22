"""Retrospective accounting of explicit synthetic receipts; never an order runtime.

A separate local database records closed historical observations, not intents,
provider receipts, orders to be sent, scheduler outputs or executable signals.
All amounts are integer minor units. No transport, credentials or provider I/O.
"""
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3

from .core import Environment
from .ledger import Account, MAX_UNITS, _identifier, _integer


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def _scope(account):
    if type(account) is not Account or account.profile.environment is not Environment.FIXTURE:
        raise ValueError('Only explicit synthetic FIXTURE accounts are accepted')
    return account.key()


@dataclass(frozen=True)
class HistoricalFill:
    receipt: str
    group: str
    strategy: str
    market: str
    outcome: str
    snapshot: str
    observed: int
    side: str
    quantity: int
    group_quantity: int
    price: int
    fee: int
    observed_depth: int

    def __post_init__(self):
        for value in (self.receipt, self.group, self.strategy, self.market, self.outcome, self.snapshot):
            _identifier(value)
        if self.side not in ('BUY', 'SELL'):
            raise ValueError('Invalid recorded side')
        _integer(self.observed, 0, MAX_UNITS)
        for value in (self.quantity, self.group_quantity, self.price, self.observed_depth):
            _integer(value, 1, MAX_UNITS)
        _integer(self.fee, 0, MAX_UNITS)
        if self.quantity > min(self.group_quantity, self.observed_depth):
            raise ValueError('Recorded quantity exceeds declared group or depth')
        _integer(self.quantity * self.price + self.fee, 1, MAX_UNITS)


class FixtureAccounting:
    """Append-only ledger for recorded synthetic histories, separate from runtime state."""

    def __init__(self, path):
        if not path or str(path) == ":memory:":
            raise ValueError("An explicit durable fixture database is required")
        self.path = Path(path).resolve()
        with self._transaction(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS fixture_budget_v1 (scope TEXT NOT NULL, strategy TEXT NOT NULL, opening INTEGER NOT NULL, PRIMARY KEY(scope,strategy))')
            db.execute('CREATE TABLE IF NOT EXISTS fixture_receipt_v1 (scope TEXT NOT NULL, ordinal INTEGER NOT NULL, receipt TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(scope,ordinal), UNIQUE(scope,receipt))')

    @contextmanager
    def _transaction(self, *, write=False):
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize_history(self, account, budgets):
        """Define separate fixed opening balances once; no transfers or deposits."""
        scope = _scope(account)
        if type(budgets) is not dict or not 1 <= len(budgets) <= 256:
            raise ValueError('Explicit bounded per-strategy opening balances required')
        for strategy, amount in budgets.items():
            _identifier(strategy)
            _integer(amount, 0, MAX_UNITS)
        _integer(sum(budgets.values()), 0, MAX_UNITS)
        with self._transaction(write=True) as db:
            existing = dict(db.execute('SELECT strategy,opening FROM fixture_budget_v1 WHERE scope=?', (scope,)))
            if existing:
                if existing != budgets:
                    raise ValueError('Opening history is immutable')
                return
            db.executemany('INSERT INTO fixture_budget_v1 VALUES (?,?,?)', ((scope, s, v) for s,v in sorted(budgets.items())))

    @staticmethod
    def _history(db, scope):
        budgets = dict(db.execute('SELECT strategy,opening FROM fixture_budget_v1 WHERE scope=? ORDER BY strategy', (scope,)))
        if not budgets:
            raise ValueError('Unknown fixture history')
        rows = list(db.execute('SELECT ordinal,receipt,payload FROM fixture_receipt_v1 WHERE scope=? ORDER BY ordinal', (scope,)))
        fills = []
        for expected, (ordinal, receipt, raw) in enumerate(rows, 1):
            f = HistoricalFill(**json.loads(raw))
            if ordinal != expected or f.receipt != receipt or _json(asdict(f)) != raw:
                raise ValueError('Incoherent fixture journal')
            fills.append(f)
        return budgets, fills

    @staticmethod
    def _summarize(budgets, fills):
        cash = dict(budgets)
        fee = dict.fromkeys(budgets, 0)
        realized = dict.fromkeys(budgets, 0)
        lots = defaultdict(deque)
        groups, books, observations = {}, {}, {}
        seen = set()
        last = -1
        for f in fills:
            if f.strategy not in cash or f.receipt in seen or f.observed < last:
                raise ValueError('Receipt identity, chronology or strategy conflict')
            seen.add(f.receipt)
            last = f.observed
            key = (f.strategy, f.market, f.outcome)
            # Snapshot identity cannot be refreshed by changing its observed time.
            identity = (f.market, f.outcome, f.snapshot)
            if observations.setdefault(identity, f.observed) != f.observed:
                raise ValueError('Snapshot identity reused with different observation time')
            book = (f.market, f.outcome, f.observed, f.side)
            b = (f.snapshot, f.price, f.observed_depth)
            old, consumed = books.get(book, (b, 0))
            if b != old or consumed + f.quantity > f.observed_depth:
                raise ValueError('Inconsistent or over-attributed historical depth')
            books[book] = b, consumed + f.quantity
            contract = (key, f.side, f.group_quantity)
            prior, filled = groups.get(f.group, (contract, 0))
            if prior != contract or filled + f.quantity > f.group_quantity:
                raise ValueError('Inconsistent historical partial group')
            groups[f.group] = contract, filled + f.quantity
            value = f.quantity * f.price
            if f.side == 'BUY':
                cash[f.strategy] -= value + f.fee
                lots[key].append((f.quantity, f.price))
            else:
                if sum(q for q,_ in lots[key]) < f.quantity:
                    raise ValueError('Recorded sale exceeds this strategy position')
                remaining = f.quantity
                basis = 0
                while remaining:
                    q, p = lots[key].popleft()
                    used = min(q, remaining)
                    basis += used * p
                    remaining -= used
                    if used < q:
                        lots[key].appendleft((q-used,p))
                cash[f.strategy] += value - f.fee
                realized[f.strategy] += value - basis
            fee[f.strategy] += f.fee
            _integer(cash[f.strategy], 0, MAX_UNITS)
            _integer(fee[f.strategy], 0, MAX_UNITS)
        strategies = {}
        aggregate = defaultdict(int)
        for s in budgets:
            positions = []
            for (owner,m,o), inventory in sorted(lots.items()):
                if owner != s or not inventory:
                    continue
                units = sum(q for q,_ in inventory)
                basis = sum(q*p for q,p in inventory)
                positions.append({'market':m, 'outcome':o, 'units':units, 'cost_basis':basis})
                aggregate[(m,o)] += units
            exposure = sum(p['cost_basis'] for p in positions)
            if cash[s] + exposure != budgets[s] + realized[s] - fee[s]:
                raise ValueError('Fixture balance conservation failed')
            strategies[s] = {'opening':budgets[s], 'cash':cash[s], 'cost_exposure':exposure,
                             'fees':fee[s], 'realized_gross':realized[s],
                             'realized_gross_less_all_fees':realized[s]-fee[s],
                             'mark_to_market_pnl':None, 'positions':positions}
        return {'environment':'FIXTURE', 'source':'EXPLICIT_SYNTHETIC_HISTORY', 'executable':False,
                'receipt_count':len(fills), 'strategies':strategies,
                'aggregate':{'opening':sum(budgets.values()), 'cash':sum(cash.values()),
                             'cost_exposure':sum(s['cost_exposure'] for s in strategies.values()),
                             'fees':sum(fee.values()), 'realized_gross':sum(realized.values()),
                             'realized_gross_less_all_fees':sum(realized.values())-sum(fee.values()),
                             'mark_to_market_pnl':None,
                             'positions':[{'market':m,'outcome':o,'units':q} for (m,o),q in sorted(aggregate.items())]}}

    def record_history(self, account, receipts):
        """Import already-recorded synthetic receipts atomically; identical replays are inert."""
        scope = _scope(account)
        if type(receipts) is not tuple or not 1 <= len(receipts) <= 2000 or any(type(f) is not HistoricalFill for f in receipts):
            raise ValueError('Explicit bounded historical receipts required')
        with self._transaction(write=True) as db:
            budgets, fills = self._history(db, scope)
            known = {f.receipt: f for f in fills}
            new = []
            for f in receipts:
                if f.receipt in known:
                    if known[f.receipt] != f:
                        raise ValueError('Conflicting receipt replay')
                    continue
                known[f.receipt] = f
                new.append(f)
            if len(fills)+len(new) > 20000:
                raise ValueError('Synthetic history exceeds supported review size')
            report = self._summarize(budgets, fills+new)
            db.executemany('INSERT INTO fixture_receipt_v1 VALUES (?,?,?,?)', ((scope, i, f.receipt, _json(asdict(f))) for i,f in enumerate(new,len(fills)+1)))
            return report

    def report(self, account):
        scope = _scope(account)
        with self._transaction() as db:
            return self._summarize(*self._history(db, scope)) | {'scope':scope}

    @classmethod
    def read_report(cls, path, account):
        """Strictly read-only open of an existing local fixture history."""
        scope = _scope(account)
        db = sqlite3.connect(Path(path).resolve(strict=True).as_uri()+"?mode=ro", uri=True, isolation_level=None)
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            return cls._summarize(*cls._history(db, scope)) | {"scope":scope}
        finally:
            db.close()

    @classmethod
    def compare_aggregate(cls, path, account, *, cash, positions, complete):
        """Compare a caller-supplied historical aggregate, never infer partition ownership.

        Incomplete evidence is unknown. This does not update the journal or assign
        differences to any strategy. No observation is fetched from a provider.
        """
        report = cls.read_report(path, account)
        if complete is not True:
            return {"status":"NOT_VERIFIABLE", "attribution_inferred":False}
        _integer(cash, 0, MAX_UNITS)
        if type(positions) is not tuple:
            raise ValueError("Explicit aggregate position tuple required")
        incoming = {}
        for p in positions:
            if type(p) is not tuple or len(p) != 3:
                raise ValueError("Invalid aggregate position")
            m,o,q = p
            _identifier(m); _identifier(o); _integer(q, 0, MAX_UNITS)
            if (m,o) in incoming:
                raise ValueError("Duplicate aggregate position")
            incoming[(m,o)] = q
        expected = {(p["market"],p["outcome"]):p["units"] for p in report["aggregate"]["positions"]}
        differences = [{"market":m,"outcome":o,"difference_units":incoming.get((m,o),0)-expected.get((m,o),0)}
                       for m,o in sorted(incoming.keys() | expected.keys())
                       if incoming.get((m,o),0) != expected.get((m,o),0)]
        cash_difference = cash-report["aggregate"]["cash"]
        return {"status":"MATCH" if not differences and not cash_difference else "MISMATCH",
                "cash_difference":cash_difference,"position_differences":differences,
                "attribution_inferred":False,"source":"CALLER_SUPPLIED_SYNTHETIC_AGGREGATE"}
