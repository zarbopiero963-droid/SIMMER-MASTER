"""One purchase over several outcomes of a PAPER account, in fixed shares, and what each result would then give.

A dutch is a group whose markets have no rules: together they buy `sets` times their shares, once, when all of them
cost no more than `max_total` for one set, fees included. Every leg fills on its own next book, so a set can stay
incomplete: what happens then is chosen when it is created. The accounts, the budget and the receipts are those of a group.
"""
from fractions import Fraction
import json

_ZERO = Fraction(0)
_TERMS = {"shares", "stake", "max_total", "complete_within_s", "if_incomplete"}


def _error(code):
    from .strategy_paper import EngineError
    return EngineError(code)


def _terms(shares, stake, max_total, complete_within_s, if_incomplete, least=1):
    from .strategy_paper import _decimal
    if type(shares) is not dict or not 2 <= len(shares) <= 20 or any(
            type(name) is not str or type(number) is not int or not least <= number <= 1000 for name, number in shares.items()) or not any(shares.values()):
        raise _error("ENGINE_DUTCH")
    # More than the shares of the best outcome can never come back.
    if _decimal(stake) <= 0 or not 0 < _decimal(max_total) <= sum(shares.values()):
        raise _error("ENGINE_LIMITS")
    if type(complete_within_s) is not int or not 10 <= complete_within_s <= 86400 or if_incomplete not in ("KEEP", "SELL"):
        raise _error("ENGINE_DUTCH")
    return {"shares": shares, "stake": stake, "max_total": max_total, "complete_within_s": complete_within_s, "if_incomplete": if_incomplete}


def create(engine, con, name, terms, now_ms, detail=None, least=1):
    if type(terms) is not dict or set(terms) != _TERMS:
        raise _error("ENGINE_DUTCH")
    terms = _terms(**terms, least=least)
    engine._insert_group(con, name, {"recipe": {}, "budget": terms["stake"], "market_budget": terms["stake"],
                                     "max_markets": len(terms["shares"]), "dutch": terms}, now_ms, detail)
    con.execute("INSERT INTO ps_dutches VALUES (?,'WAITING',0,0)", (name,))
    return {market: engine._add_market(con, name, market, now_ms) for market in sorted(terms["shares"])}


def _market(row):
    return json.loads(row["spec"])["recipe"]["market"]


def _read(engine, con, group):
    """(terms, stage, sets, deadline, [(row, shares)] of what was not removed)"""
    name, spec, _ = engine._group(con, group)
    if "dutch" not in spec:
        raise _error("ENGINE_DUTCH")
    stage = con.execute("SELECT stage,sets,deadline FROM ps_dutches WHERE id=?", (name,)).fetchone()
    return name, spec, *stage, [(row, spec["dutch"]["shares"][_market(row)])
                                for row in engine._members(con, name) if row["state"] != "REMOVED"]


def _stage(engine, con, name, now_ms, stage, kind=None, **detail):
    con.execute("UPDATE ps_dutches SET stage=? WHERE id=?", (stage, name))
    if kind:
        engine._event(con, None, now_ms, kind, detail={"group": name, **detail})


def _missing(sets, legs):
    return {row["id"]: sets * share - Fraction(row["qty"]) for row, share in legs}


def _over(engine, con, name, terms, sets, missing, now_ms):
    """No more purchases: whole, or as it is; the stage it ends in."""
    if not any(missing.values()):
        _stage(engine, con, name, now_ms, "OPEN", "DUTCH_COMPLETE", sets=sets)
        return "OPEN"
    stage = "CLOSING" if terms["if_incomplete"] == "SELL" else "OPEN"
    _stage(engine, con, name, now_ms, stage, "DUTCH_INCOMPLETE",
           missing={leg: str(number) for leg, number in missing.items() if number}, then=terms["if_incomplete"])
    return stage


def started(engine, con, group):
    """An operator starts it: what holds nothing any more may buy again, once."""
    name, _, stage, _, _, legs = _read(engine, con, group)
    if stage != "WAITING" and not any(Fraction(row["qty"]) for row, _ in legs):
        con.execute("UPDATE ps_dutches SET stage='WAITING',sets=0,deadline=0 WHERE id=?", (name,))
        stage = "WAITING"
    if stage == "WAITING" and any(share and engine._ledger._untradeable(con, row["token"]) for row, share in legs):
        raise _error("ENGINE_MARKET_SETTLED")  # it could never be whole


def halted(con):
    """The kill switch also forgets what was decided and not yet begun; a set already begun stays to be completed."""
    con.execute("UPDATE ps_dutches SET stage='WAITING',sets=0,deadline=0 WHERE stage='OPENING' AND NOT EXISTS (SELECT 1 FROM ps_strategies"
                " WHERE qty!='0' AND json_extract(spec,'$.group')=ps_dutches.id)")


def settled(engine, con, token, now_ms):
    """A market is about to be closed: a set still without some of its shares can no longer have them, and one not begun never will."""
    for name, in con.execute("SELECT id FROM ps_dutches WHERE stage IN ('WAITING','OPENING') AND id IN (SELECT json_extract(spec,'$.group') FROM ps_strategies"
                             " WHERE token=? AND state!='REMOVED') ORDER BY id", (token,)).fetchall():
        _, spec, stage, sets, _, legs = _read(engine, con, name)
        if not any(share and row["token"] == token for row, share in legs):
            continue
        if stage == "WAITING":
            if engine._group(con, name)[2] != "STOPPED":
                for row, _ in legs:
                    if row["state"] != "STOPPED":
                        engine._change(con, row, "stop", now_ms)
                con.execute("UPDATE ps_groups SET state='STOPPED' WHERE id=?", (name,))
                engine._event(con, None, now_ms, "GROUP_STOPPED", detail={"group": name, "why": "MARKET_SETTLED"})
        else:
            _over(engine, con, name, spec["dutch"], sets, _missing(sets, legs), now_ms)


def close(engine, con, group, now_ms):
    """Sell every leg, each on its next book. Those stopped alone do not sell: the answer names them."""
    name, _, stage, _, _, legs = _read(engine, con, group)
    if stage == "WAITING" or not any(Fraction(row["qty"]) for row, _ in legs):
        raise _error("ENGINE_QUANTITY")
    if stage != "CLOSING":
        _stage(engine, con, name, now_ms, "CLOSING", "DUTCH_CLOSING")
    return {"stopped": [row["id"] for row, _ in legs if Fraction(row["qty"]) and row["state"] == "STOPPED"]}


def rebalance(engine, con, group, shares, max_total, now_ms):
    """New shares for the same number of sets: what is too much is sold, what is missing is bought within the same time."""
    from .strategy_paper import _decimal, _json
    name, spec, stage, sets, _, legs = _read(engine, con, group)
    old = spec["dutch"]
    if stage not in ("OPENING", "OPEN") or engine._group(con, name)[2] != "RUNNING":
        raise _error("ENGINE_TRANSITION")
    if type(shares) is not dict or set(shares) != set(old["shares"]):
        raise _error("ENGINE_DUTCH")
    new = spec | {"dutch": _terms(**old | {"shares": shares, "max_total": max_total}, least=0)}
    if any(share and engine._ledger._untradeable(con, row["token"]) for row, share in ((row, shares[_market(row)]) for row, _ in legs)):
        raise _error("ENGINE_MARKET_SETTLED")
    if con.execute("SELECT 1 FROM ps_cashouts WHERE status='WAITING' AND strategy IN (SELECT value FROM json_each(?))",
                   (json.dumps([row["id"] for row, _ in legs]),)).fetchone():
        raise _error("ENGINE_DUTCH")  # what it is about to sell would be bought again
    if any(row["state"] != "RUNNING" and (shares[_market(row)] or Fraction(row["qty"])) for row, _ in legs):
        raise _error("ENGINE_TRANSITION")  # it would neither buy nor sell
    if more := [row for row, _ in legs if sets * shares[_market(row)] > Fraction(row["qty"])]:
        # Refused now, whole: begun and left without money, it could end by selling what was complete.
        cost = _decimal(max_total) * sets - sum((Fraction(row["basis"]) for row, _ in legs), _ZERO)
        # What stays after the sales was already paid: with that alone over the most, nothing more could ever be bought.
        kept = sum((Fraction(row["basis"]) * min(1, sets * shares[_market(row)] / Fraction(row["qty"])) for row, _ in legs if Fraction(row["qty"])), _ZERO)
        if kept >= _decimal(max_total) * sets or cost > _room(engine, con, name, new, legs, now_ms) or _refused(engine, con, name, more, now_ms):
            raise _error("ENGINE_LIMITS")
    con.execute("UPDATE ps_groups SET spec=? WHERE id=?", (_json(new), name))
    con.execute("UPDATE ps_dutches SET stage='OPENING',deadline=? WHERE id=?", (now_ms + old["complete_within_s"] * 1000, name))
    engine._event(con, None, now_ms, "GROUP_EDITED", detail={"group": name, "before": spec, "after": new})


def busy(engine, con, row):
    """Whether this strategy is a leg that is still buying or already selling: a sale by hand would be undone, or done twice."""
    group = json.loads(row["spec"]).get("group")
    return group and con.execute("SELECT 1 FROM ps_dutches WHERE id=? AND stage IN ('OPENING','CLOSING')", (group,)).fetchone() is not None


def _unit(engine, price):
    return price + engine._ledger.rate * price * (1 - price)


def _asks(engine, con, legs, now_ms, own, asks):
    """{strategy: what one share costs at the best price seen} of the legs whose last book is still good."""
    answer = {own: _unit(engine, asks[0][0])} if asks else {}
    for row, _ in legs:
        last = con.execute("SELECT stamp,ask FROM ps_last WHERE strategy=?", (row["id"],)).fetchone()
        if row["id"] != own and last and last[1] and now_ms - last[0] <= engine._ledger.freshness:
            answer[row["id"]] = _unit(engine, Fraction(last[1]))
    return answer


def _promised(engine, con, name, now_ms):
    """[(strategies, what they may still spend)] of the other dutches that are buying: two sets must not count on the same money."""
    from .strategy_paper import _decimal
    found = []
    for other, sets in con.execute("SELECT d.id,d.sets FROM ps_dutches d JOIN ps_groups g ON g.id=d.id WHERE d.stage='OPENING' AND d.deadline>?"
                                   " AND g.state='RUNNING' AND d.id!=? ORDER BY d.id", (now_ms, name)).fetchall():
        _, spec, *_, legs = _read(engine, con, other)
        left = _decimal(spec["dutch"]["max_total"]) * sets - sum((Fraction(row["basis"]) for row, _ in legs), _ZERO)
        found.append(({row["id"] for row, _ in legs}, max(_ZERO, left)))
    return found


def _room(engine, con, name, spec, legs, now_ms):
    """The most this dutch may still spend, for its budget, those it shares, the account and the cash."""
    from .strategy_paper import _decimal
    basis, realized, _ = engine._group_account(con, name)
    ids, room = {row["id"] for row, _ in legs}, [engine._allowance(spec, realized) - basis]
    promised = _promised(engine, con, name, now_ms)
    room += [engine._allowance(shared, lost) - cost - sum((left for others, left in promised if others & names), _ZERO)
             for _, shared, names, cost, lost in engine._pools(con) if names & ids]
    taken = sum((left for _, left in promised), _ZERO)
    limits, cash = engine._limits(con), engine._ledger._wallet(con)[0] - taken
    room.append(cash - _decimal(limits.get("min_cash") or "0"))
    if engine._together:
        room.append(engine._together.left() - taken)
    if limits.get("max_open_cost"):
        room.append(_decimal(limits["max_open_cost"]) - taken - sum((Fraction(cost) for cost, in con.execute("SELECT basis FROM ps_strategies")), _ZERO))
    return min(room)


def _entered(con, row, deadline):
    """Whether this leg has already bought something in the purchase that ends at ``deadline``."""
    return con.execute("SELECT 1 FROM ps_events WHERE strategy=? AND kind='DUTCH' AND json_extract(detail,'$.entry')=?",
                       (row["id"], deadline)).fetchone() is not None


def _refused(engine, con, name, rows, now_ms, deadline=None):
    """Why the account does not allow a purchase of each of these: all of them, because one alone is not what was asked.

    ``deadline``: that of the purchase under way; a leg that already began in it is not one more entry."""
    new = sum(deadline is None or not _entered(con, row, deadline) for row in rows)
    limits = engine._limits(con)
    if new > limits.get("max_entries_minute", new):
        return "DUTCH_ENTRIES_MINUTE"  # a minute from now it will be the same: somebody has to know
    if reached := engine._too_much(con, None, limits, now_ms, new):
        return "ACCOUNT_" + reached
    if limits.get("max_open_positions") and sum(not Fraction(row["qty"]) for row in rows) + con.execute(
            "SELECT count(*) FROM ps_strategies WHERE qty!='0' AND json_extract(spec,'$.hedge') IS NULL").fetchone()[0] > limits["max_open_positions"]:
        return "ACCOUNT_POSITIONS"
    if limits.get("refuse_opposite"):
        return next(filter(None, (engine._opposite(con, row, name) for row in rows)), None)
    return None


def _sell(engine, con, row, quantity, snapshot, now_ms):
    from .strategy_paper import _digest
    con.execute("SAVEPOINT ps_dutch")
    sold = engine._fill(con, row, "SELL", quantity, snapshot, now_ms, _digest(["ps-dutch-v1", row["id"], snapshot.event_ms]), "DUTCH_SOLD")["status"]
    if sold == "UNFILLED":  # no bid: one receipt per book would say nothing
        con.execute("ROLLBACK TO ps_dutch")
    con.execute("RELEASE ps_dutch")
    return ["DUTCH_SOLD_" + sold]


def step(engine, con, row, spec, snapshot, asks, now_ms, blocked):
    """One leg on its own book. The legs decide together on the last prices of all of them; none fills on the book that decided."""
    from .strategy_paper import _decimal, _digest
    con.execute("UPDATE ps_strategies SET seen=? WHERE id=?", (snapshot.event_ms, row["id"]))
    name, whole, stage, sets, deadline, legs = _read(engine, con, spec["group"])
    terms, held = whole["dutch"], Fraction(row["qty"])
    if stage == "CLOSING":
        return _sell(engine, con, row, held, snapshot, now_ms) if held else ["NO_ACTION"]
    if row["state"] != "RUNNING":
        return ["SUSPENDED"]
    wanted = [(leg, share) for leg, share in legs if share]
    # One leg that cannot be bought is enough to buy none of the others.
    broken = blocked or any(leg["state"] != "RUNNING" or con.execute(
        "SELECT 1 FROM ps_incidents WHERE token=? AND closed IS NULL", (leg["token"],)).fetchone() for leg, _ in wanted)
    if stage == "OPEN":
        return ["NO_ACTION"]
    if stage == "WAITING":
        if broken:
            return ["ENTRY_BLOCKED"]
        cost = _asks(engine, con, wanted, now_ms, row["id"], asks)
        if any(leg["id"] not in cost for leg, _ in wanted):
            return ["DUTCH_PRICES_MISSING"]
        unit = sum((cost[leg["id"]] * share for leg, share in wanted), _ZERO)
        if unit > _decimal(terms["max_total"]):
            return ["DUTCH_TOO_DEAR"]
        if refused := _refused(engine, con, name, [leg for leg, _ in wanted], now_ms):
            return [refused]
        # By the most a set may cost, not by what it costs now: the legs not bought yet can still become that dear.
        sets = max(0, int(min(_decimal(terms["stake"]), _room(engine, con, name, whole, legs, now_ms)) / _decimal(terms["max_total"])))
        if not sets:
            return ["STAKE_TOO_SMALL"]
        con.execute("UPDATE ps_dutches SET sets=?,deadline=? WHERE id=?", (sets, now_ms + terms["complete_within_s"] * 1000, name))
        _stage(engine, con, name, now_ms, "OPENING", "DUTCH_DECIDED", sets=sets, total=str(unit))
        return ["DECIDED"]
    missing = _missing(sets, legs)
    if not any(missing.values()):
        _over(engine, con, name, terms, sets, missing, now_ms)
        return ["DUTCH_COMPLETE"]
    if now_ms >= deadline:
        sell = _over(engine, con, name, terms, sets, missing, now_ms) == "CLOSING"
        return ["DUTCH_INCOMPLETE", *(_sell(engine, con, row, held, snapshot, now_ms) if sell and held else ())]
    mine = missing[row["id"]]
    if mine < 0:
        return _sell(engine, con, row, -mine, snapshot, now_ms)
    if not mine:
        return ["NO_ACTION"]
    if broken:
        return ["ENTRY_BLOCKED"]
    # Its limits hold at every purchase, also when the set has begun: what is incomplete at the end is kept or sold, as was chosen.
    if refused := _refused(engine, con, name, [leg for leg, _ in legs if missing[leg["id"]] > 0], now_ms, deadline):
        return [refused]
    cost = _asks(engine, con, legs, now_ms, row["id"], asks)
    if any(missing[leg["id"]] > 0 and leg["id"] not in cost for leg, _ in legs):
        return ["DUTCH_PRICES_MISSING"]
    # What the others cost or would cost now is taken from the whole: this leg never makes a set dearer than allowed.
    rest = (_decimal(terms["max_total"]) * sets - sum((Fraction(leg["basis"]) + (max(_ZERO, missing[leg["id"]]) * cost[leg["id"]] if leg["id"] != row["id"]
            and missing[leg["id"]] > 0 else 0) for leg, _ in legs), _ZERO)) / mine
    cap = max((price for price, _ in asks if _unit(engine, price) <= rest), default=None)
    if cap is None:
        return ["DUTCH_TOO_DEAR"]
    con.execute("SAVEPOINT ps_dutch")
    bought = engine._fill(con, row, "BUY", mine, snapshot, now_ms, _digest(["ps-dutch-v1", row["id"], snapshot.event_ms]), "DUTCH", cap,
                         {} if _entered(con, row, deadline) else {"entry": deadline})
    over = engine._over_budget(con, row["id"], spec)
    if over or bought["status"] == "UNFILLED":
        con.execute("ROLLBACK TO ps_dutch")
    con.execute("RELEASE ps_dutch")
    if not over and Fraction(bought["quantity"]) == mine and not any(number for leg, number in missing.items() if leg != row["id"]):
        _stage(engine, con, name, now_ms, "OPEN", "DUTCH_COMPLETE", sets=sets)
    return [over or "DUTCH_" + bought["status"]]


def report(con, name):
    stage, sets, deadline = con.execute("SELECT stage,sets,deadline FROM ps_dutches WHERE id=?", (name,)).fetchone()
    return {"stage": stage, "sets": sets, "deadline_ms": deadline if stage == "OPENING" else None}


def scenarios(engine, con, strategy=None, group=None):
    """What is held now, by market or by dutch, and the net result of its cost if each outcome pays 1 and the others nothing.

    The markets of a dutch are looked at together; those of anything else one by one, because nothing says how they are related."""
    if None not in (strategy, group):
        raise _error("ENGINE_RESULTS")
    if group is not None:
        rows = engine._members(con, engine._group(con, group)[0])
    elif strategy is not None:
        row = engine._row(con, strategy)
        rows = [engine._row(con, name) for name in sorted(engine._own(con, row, {}))]
    else:
        rows = [engine._row(con, name) for name, in con.execute("SELECT id FROM ps_strategies ORDER BY id").fetchall()]
    bound = {token: (market, provider, engine._same(json.loads(reference))) for token, market, provider, reference in con.execute(
        "SELECT token,market,provider,reference FROM ps_markets")}
    dutches = {name for name, in con.execute("SELECT id FROM ps_dutches")}
    found = {}
    for row in rows:
        if Fraction(row["qty"]):
            own = json.loads(row["spec"]).get("group")
            key = ("dutch", own) if own in dutches else ("market", *bound.get(row["token"], (None, None, row["token"]))[1:])
            part = found.setdefault(key, {"cost": _ZERO, "held": {}, "strategies": []})
            part["cost"] += Fraction(row["basis"])
            part["held"][row["token"]] = part["held"].get(row["token"], _ZERO) + Fraction(row["qty"])
            part["strategies"].append(row["id"])
    answer = []
    for (kind, *_, name), part in found.items():
        held, cost = part["held"], part["cost"]
        one = len({bound[token][1:] if token in bound else token for token in held}) == 1
        nets = [{"wins": bound[token][0] if token in bound else token, "net": quantity - cost} for token, quantity in sorted(held.items())]
        if not (one and len(held) == 2):  # both outcomes of one market: one of them always pays
            nets.append({"wins": None, "net": -cost})
        answer.append({"dutch": name if kind == "dutch" else None, "strategies": part["strategies"], "cost": str(cost),
                       "scenarios": [row | {"net": str(row["net"])} for row in nets],
                       "worst": str(min(row["net"] for row in nets)), "best": str(max(row["net"] for row in nets))})
    return answer
