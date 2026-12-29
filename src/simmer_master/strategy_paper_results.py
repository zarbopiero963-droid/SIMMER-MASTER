"""What closed positions gave: read from the facts an account recorded, nothing is stored and nothing is estimated.

A position goes from the first purchase of a strategy to the moment it holds nothing. Its result counts when it closes;
the money of a sale that leaves something open counts in `realized_net` and in the curve on its own day.
Amounts are rounded to six decimals here only: the account keeps them exact.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from fractions import Fraction

_ZERO = Fraction(0)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
GROUPINGS = {"strategy", "group", "market", "league", "day", "month"}
MOST_ROWS, MOST_DAYS = 500, 1000
COLUMNS = ("strategy", "group", "market", "opened_ms", "closed_ms", "quantity", "cost", "returned", "fees", "net", "result", "closed_by")


def _day(stamp):
    return (_EPOCH + timedelta(milliseconds=stamp)).strftime("%Y-%m-%d")


def shown(value):
    """Six decimals without an exponent, or null: never a zero for something that cannot be told."""
    if value is None:
        return None
    whole = round(value * 10 ** 6)
    text = f"{abs(whole) // 10 ** 6}.{abs(whole) % 10 ** 6:06d}".rstrip("0").rstrip(".")
    return "-" + text if whole < 0 else text


def read(con, names):
    """(money that came in or went, closed positions) of these strategies, in the order it was recorded."""
    known = {name: (spec.get("group"), spec["recipe"]["market"]) for name, spec in (
        (name, json.loads(spec)) for name, spec in con.execute("SELECT id,spec FROM ps_strategies")) if name in names}
    moves, closed, held, verdict = [], [], {}, None
    for strategy, stamp, kind, detail, payload in con.execute(
            "SELECT e.strategy,e.stamp,e.kind,e.detail,r.payload FROM ps_events e LEFT JOIN receipts r ON r.seq=e.receipt"
            " WHERE r.seq IS NOT NULL OR e.kind='SETTLED' ORDER BY e.seq"):
        detail = json.loads(detail)
        if kind == "MARKET_SETTLED":
            verdict = detail["status"]  # the strategies of that market follow at once
        if strategy not in known:
            continue
        place = {"strategy": strategy, "group": known[strategy][0], "market": known[strategy][1]}
        account = held.get(strategy)
        slip = None
        if kind == "SETTLED":
            if account is None:
                continue
            net, fee, back = Fraction(detail["net"]), _ZERO, account["basis"] + Fraction(detail["net"])
            account["quantity"], reason = _ZERO, verdict
        else:
            receipt = json.loads(payload)
            filled, gross, fee = (Fraction(receipt[name]) for name in ("quantity", "gross", "fee"))
            if not filled:
                continue
            if receipt["side"] == "BUY":
                account = held.setdefault(strategy, place | {"opened_ms": stamp, "quantity": _ZERO, "basis": _ZERO, "bought": _ZERO,
                                                             "cost": _ZERO, "returned": _ZERO, "fees": _ZERO, "net": _ZERO})
                for name, more in (("quantity", filled), ("bought", filled), ("basis", gross + fee), ("cost", gross + fee), ("fees", fee)):
                    account[name] += more
                if detail.get("decided_ask"):
                    slip = gross - filled * Fraction(detail["decided_ask"])
                moves.append(place | {"at_ms": stamp, "net": _ZERO, "fees": fee, "slippage": slip})
                continue
            released = account["basis"] * filled / account["quantity"]
            account["quantity"] -= filled
            account["basis"] -= released
            net, back, reason = gross - fee - released, gross - fee, kind
        for name, more in (("net", net), ("fees", fee), ("returned", back)):
            account[name] += more
        moves.append(place | {"at_ms": stamp, "net": net, "fees": fee, "slippage": None})
        if not account["quantity"]:
            del held[strategy]
            closed.append(place | {"opened_ms": account["opened_ms"], "closed_ms": stamp, "quantity": account["bought"], "closed_by": reason, **{
                name: account[name] for name in ("cost", "returned", "fees", "net")},
                "result": "VOID" if reason == "VOID" else "WON" if account["net"] > 0 else "LOST" if account["net"] < 0 else "EVEN"})
    return moves, closed


def _within(rows, name, since, until):
    return [row for row in rows if (since is None or row[name] >= since) and (until is None or row[name] < until)]


def measure(moves, closed):
    """The figures of some money and of some closed positions. A void market is neither won nor lost."""
    total = best = drawdown = _ZERO
    for move in moves:
        total += move["net"]
        best = max(best, total)
        drawdown = max(drawdown, best - total)
    count = {result: sum(row["result"] == result for row in closed) for result in ("WON", "LOST", "EVEN", "VOID")}
    won = sum((row["net"] for row in closed if row["result"] == "WON"), _ZERO)
    lost = -sum((row["net"] for row in closed if row["result"] == "LOST"), _ZERO)
    cost, net = sum((row["cost"] for row in closed), _ZERO), sum((row["net"] for row in closed), _ZERO)
    runs = {"WON": 0, "LOST": 0}
    last, run = None, 0
    for row in closed:
        if row["result"] == "VOID":
            continue
        last, run = row["result"], run + 1 if row["result"] == last else 1
        if last in runs:
            runs[last] = max(runs[last], run)
    slips = [move["slippage"] for move in moves if move["slippage"] is not None]
    lasted = [row["closed_ms"] - row["opened_ms"] for row in closed]
    decided = count["WON"] + count["LOST"]
    return {"realized_net": shown(total), "fees": shown(sum((move["fees"] for move in moves), _ZERO)), "max_drawdown": shown(drawdown),
            "positions": len(closed), "won": count["WON"], "lost": count["LOST"], "even": count["EVEN"], "void": count["VOID"],
            "win_rate": shown(Fraction(count["WON"], decided) if decided else None),
            "won_net": shown(won), "lost_net": shown(-lost), "profit_factor": shown(won / lost if lost else None),
            "closed_cost": shown(cost), "closed_net": shown(net), "yield": shown(net / cost if cost else None),
            "longest_wins": runs["WON"], "longest_losses": runs["LOST"],
            "average_minutes": shown(Fraction(sum(lasted), 60000 * len(lasted)) if lasted else None),
            "longest_minutes": shown(Fraction(max(lasted), 60000) if lasted else None),
            "entry_slippage": shown(sum(slips, _ZERO) if slips else None), "entries_with_slippage": len(slips)}


def results(moves, closed, *, since=None, until=None, by=None, capital=None):
    """The figures of a period; `by` repeats them for each strategy, group, market, competition, day or month."""
    moves, closed = _within(moves, "at_ms", since, until), _within(closed, "closed_ms", since, until)
    whole = measure(moves, closed)
    net = sum((move["net"] for move in moves), _ZERO)
    answer = {"from_ms": since, "to_ms": until, "capital": shown(capital),
              "total": whole | {"roi": shown(net / capital if capital else None)}}
    days = {}
    for move in moves:
        if move["net"]:
            days[_day(move["at_ms"])] = days.get(_day(move["at_ms"]), _ZERO) + move["net"]
    curve, total = [], _ZERO
    for day, amount in sorted(days.items()):
        total += amount
        curve.append({"day": day, "net": shown(amount), "total": shown(total)})
    answer |= {"curve": curve[-MOST_DAYS:], "curve_days": len(curve)}
    if by is not None:
        size = {"day": 10, "month": 7}.get(by)

        def key(row, name):
            return _day(row[name])[:size] if size else row[by]
        parts = {}
        for place, (rows, name) in enumerate(((moves, "at_ms"), (closed, "closed_ms"))):
            for row in rows:
                parts.setdefault(key(row, name), ([], []))[place].append(row)
        ordered = sorted(parts.items(), key=lambda part: (part[0] is None, part[0] or ""))
        kept = ordered[-MOST_ROWS:] if size else ordered[:MOST_ROWS]
        answer |= {"by": by, "rows": [{by: name} | measure(*rows) for name, rows in kept], "rows_found": len(ordered)}
    return answer


def positions(closed, *, since=None, until=None, after=0, limit=100, as_csv=False):
    """Closed positions, oldest first, in pages; `next` is null on the last one."""
    rows = _within(closed, "closed_ms", since, until)
    page = [{name: shown(row[name]) if isinstance(row[name], Fraction) else row[name] for name in COLUMNS} for row in rows[after:after + limit]]
    answer = {"found": len(rows), "next": after + limit if after + limit < len(rows) else None}
    if not as_csv:
        return answer | {"positions": page}
    text = io.StringIO()
    writer = csv.DictWriter(text, COLUMNS, lineterminator="\n")
    if not after:
        writer.writeheader()
    writer.writerows(page)
    return answer | {"csv": text.getvalue()}
