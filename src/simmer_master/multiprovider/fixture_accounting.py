"""Retrospective accounting of explicit synthetic receipts; never an order runtime.

A separate local database records closed historical observations, not intents,
provider receipts, orders to be sent, scheduler outputs or executable signals.
All amounts are integer minor units. No transport, credentials or provider I/O.
"""
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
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
            db.execute('CREATE TABLE IF NOT EXISTS fixture_integrity_v1 (scope TEXT PRIMARY KEY NOT NULL, digest TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS fixture_mark_v1 (scope TEXT NOT NULL, observed INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(scope,observed))')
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
                prior, fills = self._history(db,scope)
                self._check_binding(db,scope,prior,fills)
                return
            # A missing opening row is not a new account if any evidence of
            # its existence remains. Never overwrite an orphaned binding.
            for table in ('fixture_integrity_v1','fixture_mark_v1','fixture_receipt_v1'):
                if db.execute(f'SELECT 1 FROM {table} WHERE scope=? LIMIT 1', (scope,)).fetchone():
                    raise ValueError('Orphaned fixture history requires independent recovery')
            db.executemany('INSERT INTO fixture_budget_v1 VALUES (?,?,?)', ((scope, s, v) for s,v in sorted(budgets.items())))
            self._write_binding(db, scope, budgets, [])

    @staticmethod
    def _history(db, scope):
        budgets = dict(db.execute('SELECT strategy,opening FROM fixture_budget_v1 WHERE scope=? ORDER BY strategy LIMIT 257', (scope,)))
        if not budgets or len(budgets)>256:
            raise ValueError('Unknown or invalid fixture history')
        for strategy, amount in budgets.items():
            _identifier(strategy); _integer(amount,0,MAX_UNITS)
        _integer(sum(budgets.values()),0,MAX_UNITS)
        rows = list(db.execute('SELECT ordinal,receipt,payload FROM fixture_receipt_v1 WHERE scope=? ORDER BY ordinal LIMIT 20001', (scope,)))
        if len(rows)>20000:
            raise ValueError('Invalid synthetic history size')
        fills = []
        for expected, (ordinal, receipt, raw) in enumerate(rows, 1):
            f = HistoricalFill(**json.loads(raw))
            if ordinal != expected or f.receipt != receipt or _json(asdict(f)) != raw:
                raise ValueError('Incoherent fixture journal')
            fills.append(f)
        return budgets, fills

    @staticmethod
    def _mark_payload(marks):
        if type(marks) is not tuple or len(marks) > 20000:
            raise ValueError('Explicit bounded mark tuple required')
        result = {}
        for entry in marks:
            if type(entry) is not tuple or len(entry) != 3:
                raise ValueError('Invalid synthetic mark')
            m,o,v = entry
            _identifier(m); _identifier(o); _integer(v,0,MAX_UNITS)
            if (m,o) in result:
                raise ValueError('Duplicate synthetic mark')
            result[(m,o)] = v
        return _json(sorted((m,o,v) for (m,o),v in result.items()))

    @classmethod
    def _marks_history(cls, db, scope):
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fixture_mark_v1'").fetchone()
        if not exists:
            return []
        rows = list(db.execute('SELECT observed,payload FROM fixture_mark_v1 WHERE scope=? ORDER BY observed LIMIT 20001',(scope,)))
        if len(rows)>20000:
            raise ValueError('Invalid mark history size')
        for observed,raw in rows:
            _integer(observed, 0, MAX_UNITS)
            entries = tuple(tuple(p) for p in json.loads(raw))
            if cls._mark_payload(entries) != raw:
                raise ValueError('Incoherent synthetic mark snapshot')
        return rows

    @classmethod
    def _latest_marks(cls, db, scope):
        rows = cls._marks_history(db,scope)
        if not rows:
            return None, {}
        observed,raw = rows[-1]
        return observed, {(m,o):v for m,o,v in json.loads(raw)}

    @classmethod
    def _binding(cls, db, scope, budgets, fills):
        data = _json({'scope':scope,'budgets':budgets,'fills':[asdict(f) for f in fills],
                      'marks':cls._marks_history(db,scope)})
        return hashlib.sha256(data.encode()).hexdigest()

    @classmethod
    def _check_binding(cls, db, scope, budgets, fills):
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fixture_integrity_v1'").fetchone()
        row=db.execute('SELECT digest FROM fixture_integrity_v1 WHERE scope=?',(scope,)).fetchone() if exists else None
        if not row:
            # Never certify old aggregate or draft data from its own contents.
            return 'LEGACY_UNBOUND'
        if row[0] != cls._binding(db,scope,budgets,fills):
            raise ValueError('Fixture journal integrity mismatch')
        return 'BOUND'

    @classmethod
    def _write_binding(cls, db, scope, budgets, fills):
        value=cls._binding(db,scope,budgets,fills)
        db.execute('INSERT INTO fixture_integrity_v1 VALUES (?,?) ON CONFLICT(scope) DO UPDATE SET digest=excluded.digest',(scope,value))

    @classmethod
    def _require_bound(cls, db, scope, budgets, fills):
        if cls._check_binding(db,scope,budgets,fills) != 'BOUND':
            raise ValueError('Legacy history requires independent explicit re-import into a new account history')

    @classmethod
    def _read_state(cls,db,scope):
        budgets,fills=cls._history(db,scope)
        status=cls._check_binding(db,scope,budgets,fills)
        return cls._summarize(budgets,fills,*cls._latest_marks(db,scope)) | {'scope':scope,'integrity':status}

    def record_marks(self, account, *, observed, marks):
        """Append an explicit already-observed synthetic valuation, never fetch a price."""
        scope = _scope(account)
        _integer(observed,0,MAX_UNITS)
        raw = self._mark_payload(marks)
        with self._transaction(write=True) as db:
            budgets,fills = self._history(db,scope)
            self._require_bound(db,scope,budgets,fills)
            latest,_ = self._latest_marks(db,scope)
            prior = db.execute('SELECT payload FROM fixture_mark_v1 WHERE scope=? AND observed=?',(scope,observed)).fetchone()
            if prior:
                if prior[0] != raw:
                    raise ValueError('Conflicting synthetic mark replay')
                return
            if (latest is not None and observed <= latest) or (fills and observed <= fills[-1].observed):
                raise ValueError('Out-of-order synthetic valuation')
            self._summarize(budgets,fills,observed,{(m,o):v for m,o,v in json.loads(raw)})
            db.execute('INSERT INTO fixture_mark_v1 VALUES (?,?,?)',(scope,observed,raw))
            self._write_binding(db,scope,budgets,fills)

    @staticmethod
    def _summarize(budgets, fills, mark_stamp=None, marks=None):
        cash = dict(budgets)
        fee = dict.fromkeys(budgets, 0)
        realized = dict.fromkeys(budgets, 0)
        realized_fee = dict.fromkeys(budgets, 0)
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
                lots[key].append((f.quantity, f.price, f.fee))
            else:
                if sum(q for q,_,_ in lots[key]) < f.quantity:
                    raise ValueError('Recorded sale exceeds this strategy position')
                remaining = f.quantity
                basis = 0
                while remaining:
                    q, p, open_fee = lots[key].popleft()
                    used = min(q, remaining)
                    basis += used * p
                    allocated = open_fee * used // q
                    realized_fee[f.strategy] += allocated
                    remaining -= used
                    if used < q:
                        lots[key].appendleft((q-used,p,open_fee-allocated))
                cash[f.strategy] += value - f.fee
                realized[f.strategy] += value - basis
                realized_fee[f.strategy] += f.fee
            fee[f.strategy] += f.fee
            _integer(cash[f.strategy], 0, MAX_UNITS)
            _integer(fee[f.strategy], 0, MAX_UNITS)
        fresh_marks = (marks or {}) if mark_stamp is not None and mark_stamp > last else {}
        strategies = {}
        aggregate = defaultdict(int)
        for s in budgets:
            positions = []
            for (owner,m,o), inventory in sorted(lots.items()):
                if owner != s or not inventory:
                    continue
                units = sum(q for q,_,_ in inventory)
                basis = sum(q*p for q,p,_ in inventory)
                deferred = sum(f for _,_,f in inventory)
                mark = fresh_marks.get((m,o))
                positions.append({'market':m, 'outcome':o, 'units':units, 'cost_basis':basis,
                                  'unrealized_fee_basis':deferred, 'synthetic_mark':mark,
                                  'marked_value':None if mark is None else mark*units})
                aggregate[(m,o)] += units
            exposure = sum(p['cost_basis'] for p in positions)
            if cash[s] + exposure != budgets[s] + realized[s] - fee[s]:
                raise ValueError('Fixture balance conservation failed')
            deferred = sum(p['unrealized_fee_basis'] for p in positions)
            if realized_fee[s] + deferred != fee[s]:
                raise ValueError('Fixture fee conservation failed')
            marked = sum(p['marked_value'] for p in positions) if all(p['marked_value'] is not None for p in positions) else None
            gross_unrealized = None if marked is None else marked-exposure
            net = None if marked is None else cash[s]+marked-budgets[s]
            if net is not None and net != realized[s]-realized_fee[s]+gross_unrealized-deferred:
                raise ValueError('Fixture marked P&L conservation failed')
            strategies[s] = {'opening':budgets[s], 'cash':cash[s], 'cost_exposure':exposure,
                             'fees':fee[s], 'realized_gross':realized[s],
                             'realized_gross_less_all_fees':realized[s]-fee[s],
                             'realized_fee':realized_fee[s], 'realized_net':realized[s]-realized_fee[s],
                             'unrealized_fee_basis':deferred, 'marked_value':marked, 'marks_complete':marked is not None,
                             'unrealized_gross':gross_unrealized,
                             'unrealized_net':None if gross_unrealized is None else gross_unrealized-deferred,
                             'pnl_gross':None if net is None else net+fee[s],
                             'mark_to_market_pnl':net, 'positions':positions}
        for row in strategies.values():
            for k,v in row.items():
                if k not in ('positions','marks_complete') and v is not None:
                    _integer(v,-MAX_UNITS,MAX_UNITS)
            for position in row['positions']:
                for k,v in position.items():
                    if k not in ('market','outcome') and v is not None:
                        _integer(v,0,MAX_UNITS)
        def total(field):
            values = [s[field] for s in strategies.values()]
            if not all(v is not None for v in values):
                return None
            result=sum(values)
            _integer(result,-MAX_UNITS,MAX_UNITS)
            return result
        # Keep the entire report and the independent compare domain aligned.
        # Atomic import/mark rejects rather than publishing an out-of-range total.
        for value in (sum(cash.values()),sum(budgets.values()),*aggregate.values()):
            _integer(value,0,MAX_UNITS)
        return {'environment':'FIXTURE', 'source':'EXPLICIT_SYNTHETIC_HISTORY', 'executable':False,
                'receipt_count':len(fills), 'mark_observed':mark_stamp,
                'mark_status':'SNAPSHOT_AFTER_LAST_RECEIPT' if mark_stamp is not None and mark_stamp > last else 'UNKNOWN_OR_STALE',
                'strategies':strategies,
                'aggregate':{'opening':sum(budgets.values()), 'cash':sum(cash.values()),
                             'cost_exposure':total('cost_exposure'),
                             'fees':total('fees'), 'realized_gross':total('realized_gross'),
                             'realized_gross_less_all_fees':total('realized_gross_less_all_fees'),
                             'realized_fee':total('realized_fee'), 'realized_net':total('realized_net'),
                             'unrealized_fee_basis':total('unrealized_fee_basis'), 'marked_value':total('marked_value'),
                             'marks_complete':all(s['marks_complete'] for s in strategies.values()),
                             'unrealized_gross':total('unrealized_gross'), 'unrealized_net':total('unrealized_net'),
                             'pnl_gross':total('pnl_gross'), 'mark_to_market_pnl':total('mark_to_market_pnl'),
                             'positions':[{'market':m,'outcome':o,'units':q} for (m,o),q in sorted(aggregate.items())]}}

    def record_history(self, account, receipts):
        """Import already-recorded synthetic receipts atomically; identical replays are inert."""
        scope = _scope(account)
        if type(receipts) is not tuple or not 1 <= len(receipts) <= 2000 or any(type(f) is not HistoricalFill for f in receipts):
            raise ValueError('Explicit bounded historical receipts required')
        with self._transaction(write=True) as db:
            budgets, fills = self._history(db, scope)
            self._require_bound(db,scope,budgets,fills)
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
            report = self._summarize(budgets, fills+new, *self._latest_marks(db,scope))
            db.executemany('INSERT INTO fixture_receipt_v1 VALUES (?,?,?,?)', ((scope, i, f.receipt, _json(asdict(f))) for i,f in enumerate(new,len(fills)+1)))
            self._write_binding(db,scope,budgets,fills+new)
            return report | {'scope':scope,'integrity':'BOUND'}

    def report(self, account):
        scope = _scope(account)
        with self._transaction() as db:
            return self._read_state(db,scope)

    @classmethod
    def read_report(cls, path, account):
        """Strictly read-only open of an existing local fixture history."""
        scope = _scope(account)
        db = sqlite3.connect(Path(path).resolve(strict=True).as_uri()+"?mode=ro", uri=True, isolation_level=None)
        try:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            return cls._read_state(db,scope)
        finally:
            db.close()

    @classmethod
    def compare_aggregate(cls, path, account, *, cash, positions, complete):
        """Compare a caller-supplied historical aggregate, never infer partition ownership.

        Incomplete evidence is unknown. This does not update the journal or assign
        differences to any strategy. No observation is fetched from a provider.
        """
        report = cls.read_report(path, account)
        if complete is not True or report['integrity'] != 'BOUND':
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
