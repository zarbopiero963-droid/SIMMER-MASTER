"""Offline R1 replay of one versioned rule set; no network or order dispatch."""

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone

from simmer_master.strategy_rules import (
    Field, Observation, Rule, Truth, compile_rule, content_sha256, evaluate,
)

from .backtest import replay
from .tapes import Signal, TapeError, bounded, ident, parse


@dataclass(frozen=True)
class Branch:
    name: str
    condition: Rule
    action: str
    quantity: int
    expires_after_s: int


def _node_count(node):
    return 1 + sum(_node_count(c) for c in node.children)


def replay_rules(
    raw_tape: bytes, strategy: dict, *, end_epoch_s: int, slippage_bps: int = 0,
) -> dict:
    """Evaluate only the current tape row; use strictly later rows for fills.

    The cutoff is exclusive for decisions, fills and marks. Each ordered branch
    is eligible only when every higher-priority branch is FALSE. UNKNOWN blocks
    that row instead of being treated as an inactive higher-priority branch.
    """
    dataset = parse(raw_tape)
    bounded(end_epoch_s, 2, 4_102_444_800)
    if dataset.signals:
        raise TapeError("Rule replay rejects precomputed tape signals")
    if type(strategy) is not dict or set(strategy) != {"version", "market", "branches"}:
        raise TapeError("Invalid rule strategy")
    if type(strategy["version"]) is not int or strategy["version"] != 1:
        raise TapeError("Unsupported rule strategy version")
    market = ident(strategy["market"])
    specs = strategy["branches"]
    if type(specs) is not list or not 1 <= len(specs) <= 8:
        raise TapeError("Invalid number of branches")
    fields = {name: Field("decimal", timedelta()) for name in
              ("bid_micros", "ask_micros", "bid_qty", "ask_qty", "spread_micros")}
    branches = []
    names = set()
    for spec in specs:
        if type(spec) is not dict or set(spec) != {
            "id", "condition", "action", "quantity", "expires_after_s",
        }:
            raise TapeError("Invalid branch")
        name, action = ident(spec["id"]), spec["action"]
        if name in names or type(action) is not str or action not in {"buy", "sell"}:
            raise TapeError("Duplicate branch ID or invalid action")
        names.add(name)
        branches.append(Branch(
            name, compile_rule(spec["condition"], fields), action,
            bounded(spec["quantity"], 1, 10**6), bounded(spec["expires_after_s"], 1, 3600),
        ))
    rows = tuple(q for q in dataset.quote_rows if q.market == market and q.ts < end_epoch_s)
    if not rows:
        raise TapeError("No quotes observed for selected market within window")
    if len(rows) * sum(_node_count(b.condition.root) for b in branches) > 150_000:
        raise TapeError("Potential decision trace exceeds offline limit")
    signals = []
    trace = []
    for q in rows:
        at = datetime.fromtimestamp(q.ts, timezone.utc)
        snapshot = {name: Observation(value, at) for name, value in {
            "bid_micros": q.bid, "ask_micros": q.ask, "bid_qty": q.bid_qty,
            "ask_qty": q.ask_qty, "spread_micros": q.ask - q.bid,
        }.items()}
        decisions = []
        selected = None
        for branch in branches:
            found = evaluate(branch.condition, snapshot, at=at)
            decisions.append({"rule_id": branch.name, "decision": asdict(found)})
            if found.truth == Truth.UNKNOWN:
                break
            if found.truth == Truth.TRUE:
                if len(signals) >= 2000:
                    raise TapeError("Generated signal count exceeds tape limit")
                selected = len(signals)
                signals.append(Signal(q.ts, market, branch.action, branch.quantity,
                                      min(q.ts + branch.expires_after_s, 4_102_444_800)))
                break
        trace.append({"epoch_s": q.ts, "examined": decisions, "signal_index": selected})
    result = replay(replace(dataset, quote_rows=rows, signals=tuple(signals)),
                    slippage_bps=slippage_bps, end_epoch_s=end_epoch_s)
    report = dict(version=1, environment="OFFLINE", strategy_sha256=content_sha256(
        dict(version=1, market=market, branches=[asdict(b) for b in branches])),
        cutoff_exclusive_epoch_s=end_epoch_s, trace=trace, replay=result,
        net_pnl_micros=result["pnl_marked_micros"],
        gross_pnl_micros=result["pnl_marked_micros"] + result["fee_micros"])
    return report | {"report_sha256": content_sha256(report)}
