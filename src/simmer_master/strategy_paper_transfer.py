"""Settings of PAPER strategies in a file: out of an account, and into the same or another one.

Never what was held, earned, decided or running: whatever comes in is stopped, with accounts at zero. No network or credential.
"""
from __future__ import annotations

import json

from .strategy_config import identifier

FORMAT = "simmer-master-paper-settings"
_TOP = {"format", "version", "mode", "account", "provider", "exported_ms", "markets", "strategies", "groups", "hedges"}
_MOST = 1000  # of each kind


def _error(code):
    from .strategy_paper import EngineError
    return EngineError(code)


def _settings(spec):
    """Only what was chosen: a setting left out and one not set are the same."""
    return {name: value for name, value in spec.items() if value is not None and name != "group"}


def write(engine, con, provider, strategies, groups, now_ms):
    every = strategies is None and groups is None
    if any(names is not None and (type(names) not in (list, tuple) or len(set(map(str, names))) != len(names)) for names in (strategies, groups)):
        raise _error("ENGINE_TRANSFER")
    if every:
        strategies = [name for name, in con.execute("SELECT id FROM ps_strategies WHERE state!='REMOVED' AND json_extract(spec,'$.group') IS NULL"
                                                    " AND json_extract(spec,'$.hedge') IS NULL ORDER BY id")]
        groups = [name for name, in con.execute("SELECT id FROM ps_groups WHERE state!='REMOVED' ORDER BY id")]
    found = {"strategies": [], "groups": [], "hedges": []}
    parents, used = {}, set()
    for name in strategies or ():
        row = engine._row(con, name)
        spec = json.loads(row["spec"])
        if "hedge" in spec or "group" in spec:
            raise _error("ENGINE_HEDGE" if "hedge" in spec else "ENGINE_GROUP")  # they go with their parent, or with their group
        parents[row["id"]] = {"strategy": row["id"]}
        used.add(row["token"])
        found["strategies"].append({"name": row["id"], "token": row["token"], "settings": _settings(spec)})
    for name in groups or ():
        name, spec, _ = engine._group(con, name)
        chosen = con.execute("SELECT spec FROM ps_selections WHERE id=?", (name,)).fetchone()
        markets = []
        for row in engine._members(con, name):
            own = json.loads(row["spec"])
            if "dutch" in spec:
                used.add(row["token"])  # also those finished, so that others can be named in their place
            if "hedge" not in own and row["state"] != "REMOVED" and not engine._ledger._untradeable(con, row["token"]):
                markets.append(own["recipe"]["market"])
                parents[row["id"]] = {"group": name, "market": own["recipe"]["market"]}
                used.add(row["token"])
        found["groups"].append({"name": name, "settings": _settings(spec), "markets": markets, "selection": json.loads(chosen[0]) if chosen else None})
    for name, parent, loss, ratio, spec, token in con.execute(
            "SELECT h.strategy,h.parent,h.loss,h.ratio,s.spec,s.token FROM ps_hedges h JOIN ps_strategies s ON s.id=h.strategy"
            " WHERE s.state!='REMOVED' ORDER BY h.strategy").fetchall():
        if parent in parents:
            spec = json.loads(spec)
            used.add(token)
            gain = spec["hedge"].get("gain")
            found["hedges"].append({"name": name, "parent": parents[parent], "market": spec["recipe"]["market"], "loss": None if gain else loss, "gain": gain, "ratio": ratio,
                                    "budget": spec["budget"], "max_price": spec["max_price"]})
    bound = {market: {"token": token, "reference": json.loads(reference)} for market, token, reference in con.execute(
        "SELECT market,token,reference FROM ps_markets ORDER BY market") if token in used}
    return {"format": FORMAT, "version": 1, "mode": "PAPER", "account": engine._ledger.account, "provider": provider, "exported_ms": now_ms,
            "markets": bound, **found}


def _rows(rows, keys):
    if type(rows) is not list or len(rows) > _MOST or any(type(row) is not dict or set(row) != keys or type(row["name"]) is not str for row in rows):
        raise _error("ENGINE_TRANSFER")
    if len({row["name"] for row in rows}) != len(rows):
        raise _error("ENGINE_TRANSFER")
    return rows


def _map(value):
    if value is None:
        return {}
    if type(value) is not dict or any(type(name) is not str for name in value.values()):
        raise _error("ENGINE_TRANSFER")
    return value


def read(document, provider, names, markets, check, check_selection=None):
    """The file with its own forms checked; what the settings say is checked by whoever creates them.

    ``check``: the provider's own check of (token, reference), as when a market is added by hand."""
    names, markets = _map(names), _map(markets)
    if (type(document) is not dict or set(document) != _TOP or document["format"] != FORMAT or type(document["version"]) is not int
            or document["version"] != 1 or document["mode"] != "PAPER" or type(document["provider"]) is not str or type(document["markets"]) is not dict
            or type(document["account"]) is not str or type(document["exported_ms"]) is not int
            or len(document["markets"]) > _MOST or any(type(row) is not dict or set(row) != {"token", "reference"} for row in document["markets"].values())):
        raise _error("ENGINE_TRANSFER")
    strategies = _rows(document["strategies"], {"name", "token", "settings"})
    groups = _rows(document["groups"], {"name", "settings", "markets", "selection"})
    hedges = document["hedges"]
    if type(hedges) is list:  # a file of before ``gain`` has only losses
        hedges = [{"gain": None, **row} if type(row) is dict else row for row in hedges]
    hedges = _rows(hedges, {"name", "parent", "market", "loss", "gain", "ratio", "budget", "max_price"})
    if (any(type(row["settings"]) is not dict or "group" in row["settings"] or "hedge" in row["settings"] for row in (*strategies, *groups))
            or any(type(row["markets"]) is not list or any(type(name) is not str for name in row["markets"]) for row in groups)
            or any(type(row["parent"]) is not dict or set(row["parent"]) not in ({"strategy"}, {"group", "market"})
                   or type(row["market"]) is not str for row in hedges)):
        raise _error("ENGINE_TRANSFER")
    known = {row["name"] for row in (*strategies, *groups, *hedges)}
    if not set(names) <= known or not set(markets) <= set(document["markets"]) | {_market(row) for row in strategies}:
        raise _error("ENGINE_TRANSFER")  # a name that is not there would be a mistake not seen
    try:
        for name in (*(names.get(name, name) for name in known), *document["markets"], *markets.values()):
            identifier(name)
    except ValueError:
        raise _error("ENGINE_TRANSFER") from None
    if any(row["token"] != document["markets"].get(_market(row), row)["token"] for row in strategies):
        raise _error("ENGINE_TRANSFER")  # one outcome by its name and another by its token
    same = document["provider"] == provider
    bound = {name: row | {"reference": check(row["token"], row["reference"])} for name, row in document["markets"].items()
             if same and name not in markets}
    for row in groups:
        if same and row["selection"] is not None and check_selection is not None:
            check_selection(row["selection"])
    return {"strategies": strategies, "groups": groups, "hedges": hedges, "names": names, "markets": markets, "bound": bound, "same": same,
            "from": {"account": document["account"], "provider": document["provider"]}}


def _market(row):
    recipe = row["settings"].get("recipe")
    return recipe.get("market") if type(recipe) is dict and type(recipe.get("market")) is str else None


def _off(settings):
    """(settings, rules switched off), those that are there."""
    settings = dict(settings)
    off = settings.pop("off", [])
    recipe = settings.get("recipe")
    branches = recipe.get("branches") if type(recipe) is dict else None
    ids = [branch.get("id") for branch in branches if type(branch) is dict] if type(branches) is list else []
    if type(off) is not list or any(type(rule) is not str or rule not in ids for rule in off):
        raise _error("ENGINE_RULE")
    return settings, {"off": sorted(set(off))} if off else {}


def create(engine, con, plan, provider, now_ms):
    """Everything in the transaction of the caller; an error undoes it all."""
    from . import strategy_paper_dutch as dutch
    from .strategy_config import identifier
    from .strategy_paper import _group_specification, _json, _specification
    names, needed, left = plan["names"], set(), []
    source = {"from": plan["from"]}

    def market(name):
        """The name of a market in this account, or None when nobody said which one it is here."""
        if name in plan["markets"]:
            name = plan["markets"][name]
            return name if con.execute("SELECT 1 FROM ps_markets WHERE market=?", (name,)).fetchone() else None
        if name in plan["bound"]:
            engine._bind(con, name, plan["bound"][name]["token"], provider, plan["bound"][name]["reference"], now_ms)
            return name
        return None

    made = {"strategies": [], "groups": [], "hedges": []}
    parents = {}
    for row in plan["strategies"]:
        settings, off = _off(row["settings"])
        old, new = _market(row), names.get(row["name"], row["name"])
        here = market(old)
        if here is None and plan["same"] and old == row["token"] and old not in plan["markets"]:
            here = old  # an outcome that never had a local name
        if here is None:
            needed.add(old)
            continue
        try:
            _, _, spec = _specification(**settings | {"recipe": settings["recipe"] | {"market": here}})
        except (KeyError, TypeError):
            raise _error("ENGINE_TRANSFER") from None
        bound = con.execute("SELECT token FROM ps_markets WHERE market=?", (here,)).fetchone()
        engine._insert(con, new, bound[0] if bound else here, here, _json(json.loads(spec) | off), now_ms, source)
        parents[_json({"strategy": row["name"]})] = new
        made["strategies"].append(new)
    for row in plan["groups"]:
        settings, off = _off(row["settings"])
        new = names.get(row["name"], row["name"])
        if "dutch" in settings:  # all its markets or nothing: without one it would be something else
            terms = settings["dutch"]
            if type(terms) is not dict or type(terms.get("shares")) is not dict or off or row["selection"] is not None:
                raise _error("ENGINE_TRANSFER")
            over = {old for old in terms["shares"] if old not in row["markets"] and old not in plan["markets"]}
            terms = terms | {"shares": {old: number for old, number in terms["shares"].items() if number or old not in over}}  # with no shares it is not needed
            if len(terms["shares"]) < 2 or not over.isdisjoint(terms["shares"]):
                left.append({"group": new, "finished": sorted(over)})  # when it was written they had their result: it could never be whole
                continue
            here = {old: market(old) for old in terms["shares"]}
            if None in here.values():
                needed.update(old for old, found in here.items() if found is None)
                continue
            if len(set(here.values())) != len(here):
                raise _error("ENGINE_DUTCH")
            dutch.create(engine, con, identifier(new), terms | {"shares": {here[old]: number for old, number in terms["shares"].items()}}, now_ms, source, least=0)
            made["groups"].append(new)
            continue
        try:
            spec = _group_specification(**settings) | off
        except (KeyError, TypeError):
            raise _error("ENGINE_TRANSFER") from None
        engine._insert_group(con, new, spec, now_ms, source)
        made["groups"].append(new)
        for old in row["markets"]:
            here = market(old)
            if here is None:
                left.append({"group": new, "market": old})
            else:
                parents[_json({"group": row["name"], "market": old})] = engine._add_market(con, new, here, now_ms)
        if row["selection"] is not None:
            if plan["same"]:
                con.execute("INSERT INTO ps_selections VALUES (?,?)", (new, _json(row["selection"])))
                engine._event(con, None, now_ms, "SELECTION_CHANGED", detail={"group": new, "selection": row["selection"]})
            else:
                left.append({"group": new, "selection": row["selection"]})  # the filters of one provider mean nothing to another
    for row in plan["hedges"]:
        parent, here = parents.get(_json(row["parent"])), market(row["market"])
        if parent is None or here is None:
            left.append({"hedge": row["name"]})
            continue
        token = con.execute("SELECT token FROM ps_markets WHERE market=?", (here,)).fetchone()[0]
        new = names.get(row["name"], row["name"])
        engine._insert_hedge(con, new, parent, token, row["loss"], row["ratio"], row["budget"], row["max_price"], now_ms, row["gain"])
        made["hedges"].append(new)
    if needed:
        return {"imported": False, "markets_needed": sorted(needed, key=str)}
    return {"imported": True, "state": "STOPPED", **made, "left_out": left, "from": plan["from"]}
