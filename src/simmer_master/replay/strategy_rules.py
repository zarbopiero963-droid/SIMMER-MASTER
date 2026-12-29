"""Offline R1 replay of one versioned rule set; no network or order dispatch."""

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone

from simmer_master.strategy_rules import (
    Field, Observation, Rule, TemporalEvaluator, Term, Truth, compile_rule, content_sha256,
)

from .backtest import execute, replay
from .tapes import Signal, TapeError, bounded, ident, parse

REPLAY_FIELD_NAMES = ("bid_micros", "ask_micros", "bid_qty", "ask_qty", "spread_micros")


@dataclass(frozen=True)
class Action:
    action: str
    quantity: int
    expires_after_s: int


@dataclass(frozen=True)
class Branch:
    name: str
    condition: Rule
    then: Action
    otherwise: Action | None


def _action(spec):
    action = spec["action"]
    if type(action) is not str or action not in {"buy", "sell"}:
        raise TapeError("Invalid simulated action")
    return Action(action, bounded(spec["quantity"], 1, 10**6),
                  bounded(spec["expires_after_s"], 1, 3600))


def _node_count(node):
    return 1 + sum(_node_count(c) for c in node.children) + sum(_term_count(side) for side in node.values if isinstance(side, Term))


def _term_count(term):
    return 1 + sum(map(_term_count, term.terms))


def compile_replay_strategy(strategy: dict, extra=None) -> tuple[str, tuple[Branch, ...]]:
    """Validate and compile an R1 recipe without market data or execution.

    ``extra``: fields that only the caller can observe; a tape has none of them."""
    if type(strategy) is not dict or set(strategy) != {"version", "market", "branches"}:
        raise TapeError("Invalid rule strategy")
    if type(strategy["version"]) is not int or strategy["version"] != 1:
        raise TapeError("Unsupported rule strategy version")
    market = ident(strategy["market"])
    specs = strategy["branches"]
    if type(specs) is not list or not 1 <= len(specs) <= 8:
        raise TapeError("Invalid number of branches")
    fields = {name: Field("decimal", timedelta()) for name in REPLAY_FIELD_NAMES} | (extra or {})
    branches = []
    names = set()
    required = {"id", "condition", "action", "quantity", "expires_after_s"}
    action_keys = {"action", "quantity", "expires_after_s"}
    for spec in specs:
        if type(spec) is not dict or set(spec) not in (required, required | {"else"}):
            raise TapeError("Invalid branch")
        name = ident(spec["id"])
        if name in names:
            raise TapeError("Duplicate branch ID")
        names.add(name)
        condition = compile_rule(spec["condition"], fields)
        otherwise = None
        if "else" in spec:
            raw_else = spec["else"]
            if type(raw_else) is not dict or set(raw_else) != action_keys or condition.root.op == "ONCE":
                raise TapeError("Invalid ELSE or incompatible ONCE")
            otherwise = _action(raw_else)
        branches.append(Branch(name, condition, _action(spec), otherwise))
    return market, tuple(branches)


class OfflineRuleStream:
    """Shared R1 arbitration for backtest and synthetic streams.

    State is in memory. A durable caller must reconstruct it from trusted
    chronological inputs in its own transaction before admitting a new row.
    The returned action is a simulation descriptor, never a dispatch request.
    """

    def __init__(self, branches: tuple[Branch, ...]):
        self._branches = branches
        self._evaluators = tuple(TemporalEvaluator(b.condition) for b in branches)
        self.refused = set()  # the actions, not allowed, that the last selection passed over

    def checkpoint(self):
        """Snapshot state after a completed selection."""
        return [engine.checkpoint() for engine in self._evaluators]

    @classmethod
    def from_checkpoint(cls, branches, state):
        if type(state) is not list or len(state) != len(branches):
            raise ValueError("Incompatible stream checkpoint")
        stream = cls(branches)
        stream._evaluators = tuple(TemporalEvaluator.from_checkpoint(branch.condition, blob)
                                   for branch, blob in zip(branches, state, strict=True))
        if any(blob["at"] != state[0]["at"] for blob in state):
            raise ValueError("Inconsistent branch times")
        return stream

    def advance(self, snapshot, *, at, refuse=(), off=(), hold=()):
        """``refuse``: "buy", "sell" or both, not allowed on this row. Their branches decline, and do not consume ONCE.

        ``hold``: actions that cannot be carried out now. Their branch wins as usual, so those below stay silent, but
        nothing is returned, ONCE is not consumed and ``held`` is true.
        ``off``: names of branches passed over whatever they say. They go on observing."""
        self.refused, self.held = set(), False
        # Even deferred branches update observation histories. Only the branch
        # that won arbitration may consume ONCE.
        decisions = tuple(engine.step(snapshot, at=at) for engine in self._evaluators)
        trace = tuple({"rule_id": b.name, "decision": asdict(d)}
                      for b, d in zip(self._branches, decisions, strict=True))
        for i, (branch, engine, found) in enumerate(
                zip(self._branches, self._evaluators, decisions, strict=True)):
            if branch.name in off:
                continue
            if found.truth == Truth.UNKNOWN:
                return None, None, trace[:i + 1], trace[i + 1:]
            action = branch.then if found.truth == Truth.TRUE else branch.otherwise
            if action is None:
                continue
            if action.action in refuse:
                self.refused.add(action.action)
                continue
            if action.action in hold:
                self.held = True
                return None, None, trace[:i + 1], trace[i + 1:]
            if branch.condition.root.op == "ONCE":
                engine.consume()
            side = "THEN" if found.truth == Truth.TRUE else "ELSE"
            return action, side, trace[:i + 1], trace[i + 1:]
        return None, None, trace, ()

def replay_rules(
    raw_tape: bytes, strategy: dict, *, end_epoch_s: int, slippage_bps: int = 0,
) -> dict:
    """Evaluate only the current tape row; use strictly later rows for fills.

    The cutoff is exclusive for decisions, fills and marks. Each ordered branch
    is eligible only when every higher-priority branch declined the row.
    FALSE may select an explicit ELSE. UNKNOWN blocks lower branches and ELSE.
    As in PAPER, without shares a sale still comes before the branches below it,
    but is not decided and does not consume ONCE: its row says ``nothing_to_sell``.
    """
    dataset = parse(raw_tape)
    bounded(end_epoch_s, 2, 4_102_444_800)
    if dataset.signals:
        raise TapeError("Rule replay rejects precomputed tape signals")
    market, branches = compile_replay_strategy(strategy)
    stream = OfflineRuleStream(branches)
    rows = tuple(q for q in dataset.quote_rows if q.market == market and q.ts < end_epoch_s)
    if not rows:
        raise TapeError("No quotes observed for selected market within window")
    if len(rows) * sum(_node_count(b.condition.root) for b in branches) > 150_000:
        raise TapeError("Potential decision trace exceeds offline limit")
    if type(slippage_bps) is not int or not 0 <= slippage_bps <= 10_000:
        raise ValueError("Invalid slippage bps")
    signals = []
    trace = []
    cash, held, pending = dataset.starting_cash, 0, None
    for q in rows:
        # The instruction of the row before gets this row or nothing, as in the replay below.
        if pending is not None and q.ts <= pending.deadline:
            state, _, _, notion, fee = execute(pending, q, slippage_bps=slippage_bps, fee_bps=dataset.fee_bps,
                                               used=0, cash=cash, held=held)
            if state == "virtual_fill":
                buy = pending.action == "buy"
                held += pending.quantity if buy else -pending.quantity
                cash += -notion - fee if buy else notion - fee
        pending = None
        at = datetime.fromtimestamp(q.ts, timezone.utc)
        snapshot = {name: Observation(value, at) for name, value in {
            "bid_micros": q.bid, "ask_micros": q.ask, "bid_qty": q.bid_qty,
            "ask_qty": q.ask_qty, "spread_micros": q.ask - q.bid,
        }.items()}
        action, selected_side, examined, deferred = stream.advance(snapshot, at=at, hold=() if held else ("sell",))
        selected = None
        if action is not None:
            if len(signals) >= 2000:
                raise TapeError("Generated signal count exceeds tape limit")
            selected = len(signals)
            pending = Signal(q.ts, market, action.action, action.quantity,
                             min(q.ts + action.expires_after_s, 4_102_444_800))
            signals.append(pending)
        trace.append({"epoch_s": q.ts, "examined": list(examined), "deferred": list(deferred),
                      "selected_side": selected_side, "signal_index": selected}
                     | ({"nothing_to_sell": True} if stream.held else {}))
    result = replay(replace(dataset, quote_rows=rows, signals=tuple(signals)),
                    slippage_bps=slippage_bps, end_epoch_s=end_epoch_s)
    report = dict(version=1, environment="OFFLINE", strategy_sha256=content_sha256(
        dict(version=1, market=market, branches=[asdict(b) for b in branches])),
        cutoff_exclusive_epoch_s=end_epoch_s, trace=trace, replay=result,
        net_pnl_micros=result["pnl_marked_micros"],
        gross_pnl_micros=result["pnl_marked_micros"] + result["fee_micros"])
    return report | {"report_sha256": content_sha256(report)}
