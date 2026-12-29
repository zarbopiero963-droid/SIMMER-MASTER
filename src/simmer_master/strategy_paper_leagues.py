"""The competitions each provider publishes for a sport, for an operator to choose from by name.

The PAPER program reads the lists; this module keeps them in one private file and finds in them what was asked for.
A name that is missing, unknown or shared is told, never guessed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_FILE, _MOST = "paper-leagues.json", 8 * 1024 * 1024
_SHOWN = 20  # names offered in place of one that is not found
WITHOUT_LIST = {"POLYMARKET": "LIST_NOT_SUPPORTED", "SX_BET": "NO_PAPER_FEED"}


class LeagueError(ValueError):
    """Fixed diagnostics only."""


def plain(text):
    return " ".join((text or "").split()).casefold()


def kalshi(rest):
    """A series is one competition and one type of market; its tags are the sports."""
    rows = [{"code": row["ticker"], "name": row.get("title") or None, "sports": row.get("tags") or []}
            for row in rest.read("GetSeriesList", category="Sports").data["series"] if "Sports" in row.get("categories", ("Sports",))]
    if not rows:
        raise LeagueError("LIST_EMPTY")
    return sorted(rows, key=lambda row: row["code"])


READERS = {"KALSHI": kalshi}


def load(root):
    """{provider: {"at_ms", "tried_ms", "code", "rows"}}; a file that cannot be used is no list."""
    try:
        with open(Path(root) / _FILE, "rb") as stream:
            raw = stream.read(_MOST + 1)
        value = json.loads(raw) if len(raw) <= _MOST else None
        for entry in value.values():
            if type(entry["at_ms"]) not in (int, type(None)) or type(entry["tried_ms"]) is not int:
                return {}
            for row in entry["rows"]:
                if type(row["code"]) is not str or type(row["name"]) not in (str, type(None)) or any(type(x) is not str for x in row["sports"]):
                    return {}
        return value
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save(root, provider, *, now_ms, rows=None, code=None):
    """After a failed read the last good list stays, with its own time."""
    lists = load(root)
    before = lists.get(provider, {"at_ms": None, "rows": []})
    lists[provider] = {"tried_ms": now_ms, "code": code, "at_ms": before["at_ms"] if rows is None else now_ms,
                       "rows": before["rows"] if rows is None else rows}
    scratch = Path(root) / (_FILE + ".tmp")
    fd = os.open(scratch, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(lists, stream)
    os.replace(scratch, Path(root) / _FILE)


def _of(rows, sport):
    return [row for row in rows if plain(sport) in map(plain, row["sports"])]


def show(root, sport=None):
    """For every provider its sports, or the competitions of one sport, and whether PAPER can use them."""
    lists, answer = load(root), []
    for provider in sorted({*READERS, *WITHOUT_LIST}):
        if provider in WITHOUT_LIST:
            answer.append({"provider": provider, "available": False, "code": WITHOUT_LIST[provider]})
            continue
        entry = lists.get(provider) or {"at_ms": None, "code": "NOT_READ_YET", "rows": []}
        view = {"provider": provider, "available": entry["at_ms"] is not None, "code": entry["code"], "at_ms": entry["at_ms"]}
        if sport is None:
            names = {}
            for row in entry["rows"]:
                for name in {plain(name): name for name in row["sports"]}.values():
                    names.setdefault(plain(name), [name, 0])[1] += 1
            view["sports"] = [{"sport": name, "leagues": count} for _, (name, count) in sorted(names.items())]
            view["without_sport"] = sum(not row["sports"] for row in entry["rows"])
        else:
            view["leagues"] = [{"code": row["code"], "name": row["name"]} for row in _of(entry["rows"], sport)]
        answer.append(view)
    return answer


def choose(root, provider, sport, wanted):
    """(codes, problems) for names or codes of one sport. Any problem means that nothing should be applied."""
    if (type(sport) is not str or not plain(sport) or type(wanted) is not list or not 1 <= len(wanted) <= 100
            or any(type(text) is not str or not plain(text) for text in wanted)):
        raise LeagueError("INVALID_REQUEST")
    entry = load(root).get(provider)
    if provider not in READERS or entry is None or entry["at_ms"] is None:
        raise LeagueError("LEAGUES_UNAVAILABLE")
    rows, codes, problems = _of(entry["rows"], sport), [], []
    if not rows:
        raise LeagueError("SPORT_UNKNOWN")
    for text in dict.fromkeys(wanted):
        same = [row for row in rows if row["code"] == text] or [row for row in rows if plain(row["name"]) == plain(text)]
        if len(same) == 1:
            codes.append(same[0]["code"])
            continue
        near = same or [row for row in rows if plain(text) in plain(row["name"])]
        problems.append({"asked": text, "code": "LEAGUE_AMBIGUOUS" if same else "LEAGUE_UNKNOWN", "found": len(near),
                         "candidates": [{"code": row["code"], "name": row["name"]} for row in near[:_SHOWN]]})
    return list(dict.fromkeys(codes)), problems
