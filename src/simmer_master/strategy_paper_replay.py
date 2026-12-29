"""Backtest of PAPER strategies: the same engine, over recorded prices, with the clock of the tape.

Nothing is imitated: stops, limits, shared budgets, hedges, sets of outcomes and hours are those of the PAPER program,
because it is the PAPER engine, in an account of its own that is thrown away. No network, no credential, no order, and the
accounts of the program are never opened.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

from .execution.paper import PaperLedger, Snapshot, _decimal
from .strategy_config import identifier
from .storage.journal import private_dir
from .strategy_paper import INCIDENTS, EngineError, PaperStrategyEngine
from .strategy_paper_results import shown

FORMAT = "simmer-master-paper-tape"
SOURCES = ("imported", "synthetic")
_MOST_BYTES, _MOST_LINE, _MOST_ROWS, _MOST_LEVELS, _MOST_MARKETS = 256 << 20, 1 << 16, 500_000, 200, 1000
_LAST_MS = 4_102_444_800_000
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
COLUMNS = ("at_ms", "market", "bid", "ask", "bid_qty", "ask_qty", "result")
_MOST_PERIODS = 100
ASKED_ROWS = 3000  # in one answer to a client, that is waiting
STRESS = {"gap_ms", "depth_share", "worse_price", "empty_every", "outages"}


class ReplayError(ValueError):
    """Fixed codes only."""


def _strict(items):
    found = dict(items)
    if len(found) != len(items):
        raise ReplayError("TAPE_INVALID")
    return found


def _whole(value, low=1, high=_LAST_MS):
    if type(value) is not int or not low <= value <= high:
        raise ReplayError("TAPE_INVALID")
    return value


def _levels(rows):
    if type(rows) is not list or len(rows) > _MOST_LEVELS or any(type(row) is not list or len(row) != 2 for row in rows):
        raise ReplayError("TAPE_INVALID")
    for price, size in rows:
        try:
            if not 0 < _decimal(price) < 1 or _decimal(size) <= 0:
                raise ValueError
        except ValueError:
            raise ReplayError("TAPE_INVALID") from None
    return tuple((price, size) for price, size in rows)


@dataclass(frozen=True)
class Tape:
    sha256: str
    source: str
    provider: str
    markets: dict  # name -> {"token", "reference"}
    rows: tuple  # (kind, at_ms, token, ...) in order


def parse(lines, sha256):
    """The first line says what it is, every other one is a fact, in order of time. One that cannot be read refuses them all."""
    lines = iter(lines)
    try:
        head = json.loads(next(lines, ""), object_pairs_hook=_strict)
        if (type(head) is not dict or set(head) != {"format", "version", "source", "provider", "markets"} or head["format"] != FORMAT
                or type(head["version"]) is not int or head["version"] != 1 or head["source"] not in SOURCES or type(head["provider"]) is not str
                or type(head["markets"]) is not dict or not 1 <= len(head["markets"]) <= _MOST_MARKETS):
            raise ReplayError("TAPE_INVALID")
        for name, market in head["markets"].items():
            if identifier(name) != name or type(market) is not dict or set(market) != {"token", "reference"} or type(market["token"]) is not str:
                raise ReplayError("TAPE_INVALID")
        tokens = {market["token"] for market in head["markets"].values()}
        if len(tokens) != len(head["markets"]):
            raise ReplayError("TAPE_INVALID")
        rows, last, seen, over = [], 0, {}, set()
        for line in lines:
            if len(rows) >= _MOST_ROWS:
                raise ReplayError("TAPE_TOO_LONG")
            row = json.loads(line, object_pairs_hook=_strict)
            if type(row) is not list or len(row) < 3 or type(row[2]) is not str or row[2] not in tokens or row[2] in over:
                raise ReplayError("TAPE_INVALID")  # also a price after the result of its market
            kind, at, token, *rest = row
            last = _whole(at, max(last, 1))
            if kind == "book" and len(rest) in (2, 3):
                extra = rest[2] if len(rest) == 3 else {}
                if type(extra) is not dict or not extra.keys() <= {"game", "start_ms"} or at <= seen.get(token, 0):
                    raise ReplayError("TAPE_INVALID")
                game = extra.get("game")
                if game is not None and (type(game) is not dict or any(type(value) is not int for value in game.values())):
                    raise ReplayError("TAPE_INVALID")
                start = extra.get("start_ms")
                rows.append((kind, at, token, _levels(rest[0]), _levels(rest[1]), game, None if start is None else _whole(start)))
                seen[token] = at
            elif kind == "down" and len(rest) == 1 and rest[0] in INCIDENTS:
                rows.append((kind, at, token, rest[0]))
            elif kind == "result" and len(rest) == 1 and (rest[0] is None or 0 <= _decimal(rest[0]) <= 1):
                rows.append((kind, at, token, rest[0]))  # null: annulled, the money comes back
                over.add(token)
            else:
                raise ReplayError("TAPE_INVALID")
    except ReplayError:
        raise
    except (ValueError, TypeError, RecursionError):
        raise ReplayError("TAPE_INVALID") from None
    if not seen:
        raise ReplayError("TAPE_EMPTY")
    return Tape(sha256, head["source"], head["provider"], head["markets"], tuple(rows))


def load(path):
    """A private regular file, read once: what is hashed is what is used."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise ReplayError("TAPE_UNAVAILABLE") from None
    with os.fdopen(fd, "rb") as stream:
        found = os.fstat(stream.fileno())
        if not stat.S_ISREG(found.st_mode) or found.st_uid != os.geteuid() or found.st_mode & 0o077:
            raise ReplayError("TAPE_NOT_PRIVATE")
        if found.st_size > _MOST_BYTES:
            raise ReplayError("TAPE_TOO_LONG")
        digest = hashlib.sha256()

        def lines():
            while line := stream.readline(_MOST_LINE + 1):
                if len(line) > _MOST_LINE:
                    raise ReplayError("TAPE_INVALID")
                digest.update(line)
                yield line
        tape = parse(lines(), "")
    return Tape(digest.hexdigest(), tape.source, tape.provider, tape.markets, tape.rows)


def _stress(value):
    """What makes the past harder than it was. Nothing chosen: the prices as they are on the tape."""
    value = {} if value is None else value
    if type(value) is not dict or not value.keys() <= STRESS:
        raise ReplayError("STRESS_INVALID")
    try:
        gap, empty = value.get("gap_ms", 0), value.get("empty_every", 0)
        share, worse = _decimal(value.get("depth_share", "1")), _decimal(value.get("worse_price", "0"))
        outages = value.get("outages", [])
        if (type(gap) is not int or not 0 <= gap <= 86400000 or type(empty) is not int or not (empty == 0 or 2 <= empty <= 10**6)
                or not 0 < share <= 1 or not 0 <= worse < 1 or type(outages) not in (list, tuple) or len(outages) > 1000
                or any(type(row) not in (list, tuple) or len(row) != 2 or _whole(row[0]) >= _whole(row[1]) for row in outages)):
            raise ReplayError("STRESS_INVALID")
    except ValueError:
        raise ReplayError("STRESS_INVALID") from None
    return gap, empty, share, worse, [tuple(row) for row in outages]


def _exact(value):
    """At most 18 decimals, always downwards: a size that is never more than it was."""
    whole = value * 10**18 // 1
    return f"{whole // 10**18}.{whole % 10**18:018d}".rstrip("0").rstrip(".")


def _harder(levels, share, sign, worse):
    if share == 1 and not worse:
        return levels
    out = []
    for price, size in levels:
        price, size = Fraction(price) + sign * worse, _exact(Fraction(size) * share)
        if 0 < price < 1 and size != "0":
            out.append((_exact(price), size))
    return tuple(out)


def _start(engine, now_ms):
    """Everything that is there: groups with their markets, then what stands alone, then the hedges."""
    for group in engine.report()["groups"]:
        if group["state"] == "STOPPED":
            engine.change_group(group["group"], "start", now_ms=now_ms)
    rows = [row for row in engine.report()["strategies"] if row["state"] == "STOPPED"]
    for row in sorted(rows, key=lambda row: (row["settings"]["hedge"] is not None, row["strategy"])):
        engine.change(row["strategy"], "start", now_ms=now_ms)


def replay(document, tape, *, check, opening_cash, fee_rate, markets=None, groups=None, limits=None, pools=(), stress=None,
           from_ms=None, to_ms=None, by="strategy"):
    """The settings of a file (export_settings) on a tape, from an empty account.

    markets: {market of the file: market of the tape}. groups: {group of the file: [markets of the tape]}, in the place of its automatic
    choice, that needs the lists of the provider. limits and pools: those of the account. from_ms is included, to_ms is not."""
    gap, empty, share, worse, outages = _stress(stress)
    if type(document) is not dict or type(document.get("markets")) is not dict:
        raise EngineError("ENGINE_TRANSFER")
    markets, groups = dict(markets or {}), dict(groups or {})
    if not set(markets.values()) <= set(tape.markets) or any(type(names) not in (list, tuple) or not set(names) <= set(tape.markets) for names in groups.values()):
        raise ReplayError("MARKET_NOT_ON_TAPE")
    named = {market["token"]: name for name, market in tape.markets.items()}
    if document.get("provider") == tape.provider:  # the same outcome, whatever each calls it
        markets = {name: named[row["token"]] for name, row in document["markets"].items()
                   if type(row) is dict and type(row.get("token")) is str and row["token"] in named} | markets
    rows = [row for row in tape.rows if (from_ms is None or row[1] >= from_ms) and (to_ms is None or row[1] < to_ms)]
    if not any(row[0] == "book" for row in rows):
        raise ReplayError("NO_PRICES_IN_PERIOD")
    now = rows[0][1]
    # In memory where there is such a folder: nothing here has to outlive a power cut, and every price is one transaction.
    memory = "/dev/shm" if os.access("/dev/shm", os.W_OK | os.X_OK) else None
    with TemporaryDirectory(prefix="simmer-paper-replay-", dir=memory) as folder:
        root = Path(folder).resolve()
        os.chmod(root, 0o700)
        engine = PaperStrategyEngine(PaperLedger(root, "replay", mode="PAPER", opening_cash=opening_cash, fee_rate=fee_rate, freshness_ms=1000))
        for name, market in tape.markets.items():
            engine.register_market(name, token=market["token"], provider=tape.provider, reference=check(market["token"], market["reference"]), now_ms=now)
        made = engine.import_settings(document, provider=tape.provider, now_ms=now, check=check, markets=markets)
        if not made["imported"]:
            raise ReplayError("MARKET_NOT_ON_TAPE")
        for group, names in groups.items():
            for name in names:
                engine.add_group_market(group, market=name, now_ms=now)
        if limits:
            engine.limit_account(now_ms=now, **limits)
        for pool in pools:
            engine.share_budget(pool["pool"], budget=pool["budget"], strategies=pool["strategies"], groups=pool["groups"], now_ms=now)
        _start(engine, now)
        engine.arm()
        used, bids = _feed(engine, rows, gap, empty, share, worse, outages)
        return _answer(engine, tape, document, rows, used, bids, made, by, stress)


def _feed(engine, rows, gap, empty, share, worse, outages):
    used, last, count, bids, dark = Counter(), {}, Counter(), {}, set()
    for kind, now, token, *rest in rows:
        out = any(begin <= now < end for begin, end in outages)
        if out and token not in dark:
            engine.incident([token], "TEMPORARY", code="REPLAY_OUTAGE", now_ms=now)
            dark.add(token)
        elif not out:
            dark.discard(token)
        if kind == "result":  # it is not trading: it arrives also after a failure
            engine.settle(token, outcome="VOID" if rest[0] is None else "RESOLVED", payout=rest[0], now_ms=now,
                          evidence_id="replay-" + hashlib.sha256(token.encode()).hexdigest()[:32])
            bids.pop(token, None)
            used["results"] += 1
        elif kind == "down":
            engine.incident([token], rest[0], code="TAPE_" + rest[0], now_ms=now)
            used["failures"] += 1
        elif out:
            used["books_in_outages"] += 1
        elif now - last.get(token, -gap) < gap:
            used["books_too_close"] += 1
        else:
            last[token], (buy, sell, game, start) = now, rest
            count[token] += 1
            buy, sell = _harder(buy, share, -1, worse), _harder(sell, share, 1, worse)
            if empty and count[token] % empty == 0:
                buy, sell = (), ()
                used["books_emptied"] += 1
            mark = f"replay-{now}"
            status = engine.step(Snapshot(token, now, mark, mark, now, buy, sell, buy, sell, "OPEN"), now_ms=now,
                                 game=None if game is None else (now, game), start=None if start is None else (now, start))["status"]
            used["books" if status == "EVALUATED" else "books_refused"] += 1
            if status == "EVALUATED" and buy:
                bids[token] = max(Fraction(price) for price, _ in buy)
    return used, bids


def _answer(engine, tape, document, rows, used, bids, made, by, stress):
    found, open_, value, cost = engine.report(), [], Fraction(0), Fraction(0)
    for row in found["strategies"]:
        if Fraction(row["quantity"]):
            bid = bids.get(row["token"])
            worth = None if bid is None else Fraction(row["quantity"]) * bid
            value, cost = None if None in (value, worth) else value + worth, cost + Fraction(row["basis"])
            open_.append({"strategy": row["strategy"], "market": row["market"], "quantity": shown(Fraction(row["quantity"])), "cost": shown(Fraction(row["basis"])),
                          "at_last_bid": shown(worth)})
    with engine._ledger._connect() as con:
        events = dict(con.execute("SELECT kind,count(*) FROM ps_events GROUP BY kind ORDER BY kind").fetchall())
        reasons = dict(con.execute("SELECT json_extract(detail,'$.reason'),count(*) FROM ps_events WHERE kind='NOT_EXECUTED' GROUP BY 1 ORDER BY 1").fetchall())
    results = engine.results(by=by)
    settings = {name: value for name, value in document.items() if name not in ("exported_ms", "account")}
    seen = {row[2] for row in rows if row[0] == "book"}
    return {"mode": "BACKTEST", "tape": {"sha256": tape.sha256, "source": tape.source, "provider": tape.provider},
            "settings_sha256": hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "from_ms": rows[0][1], "to_ms": rows[-1][1], "stress": stress or {}, "used": dict(sorted(used.items())),
            "results": results, "open": open_, "open_cost": shown(cost), "open_at_last_bid": shown(value),
            "net_with_open": None if value is None else shown(sum((Fraction(row["realized_net"]) for row in found["strategies"]), Fraction(0)) + value - cost),
            "events": events, "not_executed": reasons, "left_out": made["left_out"],
            "without_prices": sorted({row["strategy"] for row in found["strategies"] if row["token"] not in seen})}


def walk(documents, tape, *, train_ms, test_ms, **kw):
    """Period after period: the settings that did best in one are tried on the next one, that nobody had looked at.

    Every period starts from an empty account. The candidates are those given: none is invented and none is changed."""
    if type(documents) is not dict or not 1 <= len(documents) <= 20:
        raise ReplayError("PERIODS_INVALID")
    if any(type(value) is not int or value < 1 for value in (train_ms, test_ms)) or {"from_ms", "to_ms"} & kw.keys():
        raise ReplayError("PERIODS_INVALID")
    begin, end, periods = tape.rows[0][1], tape.rows[-1][1], []
    while begin + train_ms <= end:
        middle = begin + train_ms
        if len(periods) == _MOST_PERIODS:
            raise ReplayError("PERIODS_INVALID")
        period = {"train_from_ms": begin, "test_from_ms": middle, "test_to_ms": middle + test_ms}
        try:
            seen = {name: replay(document, tape, from_ms=begin, to_ms=middle, **kw)["net_with_open"] for name, document in sorted(documents.items())}
            if None in seen.values():
                raise ReplayError("NO_BID_FOR_OPEN")
            best = max(seen, key=lambda name: Fraction(seen[name]))  # the first by name, when two are equal
            after = replay(documents[best], tape, from_ms=middle, to_ms=middle + test_ms, **kw)
            if after["net_with_open"] is None:
                raise ReplayError("NO_BID_FOR_OPEN")
            period |= {"train_net": seen, "chosen": best, "test_net": after["net_with_open"], "test_positions": after["results"]["total"]["positions"]}
        except ReplayError as exc:
            if str(exc) not in ("NO_PRICES_IN_PERIOD", "NO_BID_FOR_OPEN"):
                raise
            period |= {"code": str(exc)}  # a hole in the tape is said, not filled
        periods.append(period)
        begin += test_ms
    if not periods:
        raise ReplayError("PERIODS_INVALID")
    done = [period for period in periods if "code" not in period]
    return {"mode": "BACKTEST", "tape": {"sha256": tape.sha256, "source": tape.source, "provider": tape.provider}, "periods": periods,
            "test_net": shown(sum((Fraction(period["test_net"]) for period in done), Fraction(0))),
            "test_periods_gained": sum(Fraction(period["test_net"]) > 0 for period in done), "test_periods": len(done)}


def convert(lines, provider, markets, check):
    """The lines of a tape from a table of best prices (COLUMNS). A side without a price has nothing to buy or to sell.

    Times are UTC milliseconds: a local time without its zone would have to be guessed."""
    yield json.dumps({"format": FORMAT, "version": 1, "source": "imported", "provider": provider, "markets": {
        name: {"token": row["token"], "reference": check(row["token"], row["reference"])} for name, row in markets.items()}})
    table = csv.DictReader(lines, strict=True)
    if table.fieldnames is None or tuple(table.fieldnames) != COLUMNS:
        raise ReplayError("TABLE_INVALID")
    for row in table:
        if None in row or None in row.values() or row["market"] not in markets or not re.fullmatch(r"[0-9]{1,13}", row["at_ms"]):
            raise ReplayError("TABLE_INVALID")
        at, token, prices = int(row["at_ms"]), markets[row["market"]]["token"], [row[name] for name in COLUMNS[2:6]]
        if row["result"]:
            if any(prices):
                raise ReplayError("TABLE_INVALID")
            yield json.dumps(["result", at, token, None if row["result"] == "void" else row["result"]])
            continue
        sides = []
        for price, size in ((prices[0], prices[2]), (prices[1], prices[3])):
            if bool(price) != bool(size):
                raise ReplayError("TABLE_INVALID")  # a price without its size is not a price that can be had
            sides.append([[price, size]] if price else [])
        yield json.dumps(["book", at, token, *sides])


def tapes(root):
    """The tapes a client can ask for: those an operator put in the private folder `tapes`, next to the accounts."""
    folder = Path(root) / "tapes"
    if not folder.is_dir():
        return []
    return [{"tape": path.stem, "bytes": path.stat().st_size} for path in sorted(private_dir(folder).iterdir())
            if path.suffix == ".jsonl" and _NAME.fullmatch(path.stem) and path.is_file() and not path.is_symlink()][:1000]


def ask(engine, provider, check, *, tape, now, strategies=None, groups=None, markets=None, group_markets=None, stress=None, from_ms=None, to_ms=None,
        by="strategy"):
    """The strategies of an account on a tape, with its limits and shared budgets. The account is only read."""
    if type(tape) is not str or not _NAME.fullmatch(tape):
        raise ReplayError("TAPE_UNAVAILABLE")
    folder = Path(engine._ledger.root) / "tapes"
    if not folder.is_dir():
        raise ReplayError("TAPE_UNAVAILABLE")
    found = load(private_dir(folder) / (tape + ".jsonl"))
    if sum((from_ms is None or row[1] >= from_ms) and (to_ms is None or row[1] < to_ms) for row in found.rows) > ASKED_ROWS:
        raise ReplayError("PERIOD_TOO_LONG")
    document, report = engine.export_settings(provider=provider, now_ms=now, strategies=strategies, groups=groups), engine.report()
    there = {row["name"] for row in document["strategies"]}, {row["name"] for row in document["groups"]}
    pools, left = [], []
    for pool in report["shared_budgets"]:
        mine = {"pool": pool["pool"], "budget": pool["budget"], "strategies": sorted(set(pool["strategies"]) & there[0]),
                "groups": sorted(set(pool["groups"]) & there[1])}
        (pools if len(mine["strategies"]) + len(mine["groups"]) > 1 else left).append(mine)
    answer = replay(document, found, check=check, opening_cash=_exact(engine._ledger.initial), fee_rate=_exact(engine._ledger.rate), markets=markets,
                    groups=group_markets, limits=report["limits"], pools=pools, stress=stress, from_ms=from_ms, to_ms=to_ms, by=by)
    return answer | {"shared_budgets_left_out": [pool["pool"] for pool in left]}


def _json_file(path):
    with open(path, encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=_strict)


def main(argv=None):
    from .strategy_paper_service import SOURCES as PROVIDERS, ServiceError
    cli = argparse.ArgumentParser(description="Backtest of PAPER strategies on a file of prices. No network, no orders.")
    cli.add_argument("command", choices=("run", "walk", "convert"))
    cli.add_argument("--tape", required=True, help="the tape to read, or for convert the one to write")
    cli.add_argument("--settings", action="append", default=[], help="a file made by export_settings; several are compared")
    cli.add_argument("--options", help="JSON: opening_cash, fee_rate, markets, groups, limits, pools, from_ms, to_ms, by, and a list of stress")
    cli.add_argument("--train-ms", type=int), cli.add_argument("--test-ms", type=int)
    cli.add_argument("--table", help="for convert: CSV with " + ",".join(COLUMNS))
    cli.add_argument("--markets", help='for convert: JSON {"provider": P, "markets": {name: {"token": T, "reference": R}}}')
    args = cli.parse_args(argv)
    try:
        if args.command == "convert":
            if not args.table or not args.markets:
                cli.error("convert needs --table and --markets")
            chosen = _json_file(args.markets)
            fd = os.open(args.tape, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out, open(args.table, encoding="utf-8", newline="") as table:
                    out.writelines(line + "\n" for line in convert(table, chosen["provider"], chosen["markets"], PROVIDERS[chosen["provider"]].check))
                tape = load(args.tape)
            except BaseException:
                os.unlink(args.tape)  # half a tape would look like a whole one
                raise
            answer = {"tape": args.tape, "sha256": tape.sha256, "rows": len(tape.rows)}
        else:
            if not args.settings or len({Path(path).stem for path in args.settings}) != len(args.settings):
                cli.error("--settings is needed, each file with its own name")
            tape, options = load(args.tape), _json_file(args.options) if args.options else {}
            options = {"opening_cash": "1000", "fee_rate": "0"} | options | {"check": PROVIDERS[tape.provider].check}
            harder = options.pop("stress", None) or [None]
            documents = {Path(path).stem: _json_file(path) for path in args.settings}
            if args.command == "walk":
                answer = [walk(documents, tape, train_ms=args.train_ms, test_ms=args.test_ms, stress=stress, **options) for stress in harder]
            else:
                answer = [{"settings": name} | replay(document, tape, stress=stress, **options) for name, document in documents.items() for stress in harder]
    except (ReplayError, EngineError, ServiceError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    except (OSError, KeyError, TypeError, ValueError):
        print(json.dumps({"error": "INVALID_INPUT"}))
        return 1
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
