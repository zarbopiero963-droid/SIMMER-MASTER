"""Deterministic virtual fills from explicit instructions, never market forecasts."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
import hashlib
import json

from .tapes import bounded, ident, parse


def _digest(report):
    raw = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def execute(signal, q, *, slippage_bps, fee_bps, used, cash, held):
    """What one instruction gets from one row: (state, price, reference, notion, fee)."""
    buy = signal.action == "buy"
    price = reference = q.ask if buy else q.bid
    adverse = (price * slippage_bps + 9999) // 10_000
    price = min(1_000_000, price + adverse) if buy else max(0, price - adverse)
    notion = signal.quantity * price
    fee = (notion * fee_bps + 9999) // 10_000
    state = "virtual_fill"
    if used + signal.quantity > (q.ask_qty if buy else q.bid_qty) or reference == 0 or price == 0:
        state = "no_liquidity"
    elif buy and cash < notion + fee:
        state = "insufficient_cash"
    elif not buy and held < signal.quantity:
        state = "insufficient_position"
    return state, price, reference, notion, fee


def _simulate(datasets, *, slippage_bps, end_epoch_s):
    # All datasets share the exact same historical quote rows. Cash, positions,
    # receipts and fees remain local to each partition. Book depth is shared.
    if type(slippage_bps) is not int or not 0 <= slippage_bps <= 10_000:
        raise ValueError("Invalid slippage bps")
    quotes = defaultdict(list)
    for q in next(iter(datasets.values())).quote_rows:
        quotes[q.market].append(q)
    times = {m: [q.ts for q in group] for m, group in quotes.items()}
    plan = []
    ledger = {owner: [] for owner in datasets}
    holdings = {owner: defaultdict(int) for owner in datasets}
    depth = defaultdict(int)
    cash = {owner: d.starting_cash for owner, d in datasets.items()}
    fees = dict.fromkeys(datasets, 0)
    slippage_cost = dict.fromkeys(datasets, 0)
    for owner, dataset in datasets.items():
        for i, signal in enumerate(dataset.signals):
            idx = bisect_right(times[signal.market], signal.ts)
            group = quotes[signal.market]
            if idx == len(group) or group[idx].ts > signal.deadline:
                state = "censored" if end_epoch_s is not None and signal.deadline >= end_epoch_s else "expired"
                ledger[owner].append((i, state, None, None, 0, 0))
                continue
            q = group[idx]
            plan.append((q.ts, owner, i, signal, q))
    # Historical competition: execution time, stable partition ID, then input
    # ordinal. No fresh feeds, transport, or executable instructions.
    for ts, owner, i, s, q in sorted(plan):
        buy = s.action == "buy"
        key = (ts, s.market, s.action)
        state, price, reference, notion, fee = execute(
            s, q, slippage_bps=slippage_bps, fee_bps=datasets[owner].fee_bps, used=depth[key],
            cash=cash[owner], held=holdings[owner][s.market])
        if state == "virtual_fill":
            depth[key] += s.quantity
            holdings[owner][s.market] += s.quantity if buy else -s.quantity
            cash[owner] += -notion - fee if buy else notion - fee
            fees[owner] += fee
            slippage_cost[owner] += abs(price - reference) * s.quantity
        ledger[owner].append((i, state, ts, price, s.quantity if state == "virtual_fill" else 0,
                              fee if state == "virtual_fill" else 0))
    result = {}
    for owner, dataset in datasets.items():
        mark = sum(quantity * quotes[market][-1].bid for market, quantity in holdings[owner].items())
        report = dict(version=1, dataset_sha256=dataset.digest, dataset_source=dataset.source,
                      starting_cash_micros=dataset.starting_cash, ending_cash_micros=cash[owner],
                      open_mark_micros=mark,
                      pnl_marked_micros=cash[owner] + mark - dataset.starting_cash,
                      fee_micros=fees[owner], virtual_fills=sum(x[1] == "virtual_fill" for x in ledger[owner]),
                      outcomes=sorted(ledger[owner]),
                      positions=sorted((m, q) for m, q in holdings[owner].items() if q))
        if slippage_bps:
            report.update(slippage_bps=slippage_bps, slippage_micros=slippage_cost[owner])
        result[owner] = report | {"report_sha256": _digest(report)}
    return result


def replay(dataset, *, slippage_bps=0, end_epoch_s=None):
    """Legacy single-tape report; preserve its schema and digest."""
    return _simulate({"": dataset}, slippage_bps=slippage_bps, end_epoch_s=end_epoch_s)[""]


def replay_partitioned(tapes, *, end_epoch_s, slippage_bps=0):
    """Compare explicit, closed synthetic fixture tapes using one shared book.

    This is a pure retrospective report, not a runtime, provider adapter or
    scheduler consumer. Each partition's plans and starting cash are supplied
    directly in immutable synthetic tapes, never generated from T1 reports.
    An exclusive cutoff applies to observations, fills and marking.
    """
    bounded(end_epoch_s, 2, 4_102_444_800)
    if type(tapes) is not tuple or not 1 <= len(tapes) <= 32:
        raise ValueError("Expected bounded fixture partitions")
    datasets = {}
    common_quotes = None
    common_fee = None
    total_signals = total_bytes = 0
    for pair in tapes:
        if type(pair) is not tuple or len(pair) != 2:
            raise ValueError("Invalid fixture partition")
        owner, raw = pair
        ident(owner)
        if owner in datasets or type(raw) is not bytes:
            raise ValueError("Duplicate or invalid fixture partition")
        total_bytes += len(raw)
        if total_bytes > 2 * 1024 * 1024:
            raise ValueError("Fixture partition bytes exceed bound")
        dataset = parse(raw)
        if dataset.source != "synthetic":
            raise ValueError("Only explicitly synthetic fixture tapes")
        if common_quotes is None:
            common_quotes, common_fee = dataset.quote_rows, dataset.fee_bps
        elif (dataset.quote_rows, dataset.fee_bps) != (common_quotes, common_fee):
            raise ValueError("Fixture partitions must share the same book and fee schedule")
        total_signals += len(dataset.signals)
        if total_signals > 2000:
            raise ValueError("Fixture partition signals exceed bound")
        quotes = tuple(q for q in dataset.quote_rows if q.ts < end_epoch_s)
        signals = tuple(s for s in dataset.signals if s.ts < end_epoch_s)
        if not quotes or {s.market for s in signals} - {q.market for q in quotes}:
            raise ValueError("Missing quote history inside fixture cutoff")
        datasets[owner] = replace(dataset, quote_rows=quotes, signals=signals)
    rows = _simulate(dict(sorted(datasets.items())), slippage_bps=slippage_bps, end_epoch_s=end_epoch_s)
    fees = sum(row["fee_micros"] for row in rows.values())
    net = sum(row["pnl_marked_micros"] for row in rows.values())
    report = {"version": 1, "environment": "OFFLINE", "executable": False,
              "cutoff_exclusive_epoch_s": end_epoch_s, "strategies": rows,
              "net_pnl_micros": net, "fee_micros": fees, "gross_pnl_micros": net + fees}
    return report | {"report_sha256": _digest(report)}
