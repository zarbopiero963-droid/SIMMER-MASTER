"""The competitions each provider publishes for a sport, for an operator to choose from by name.

The PAPER program reads the lists; this module keeps them in one private file and finds in them what was asked for.
A name that is missing, unknown or shared is told, never guessed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_FILE, _MOST = "paper-leagues.json", 8 * 1024 * 1024  # for the lists; what became of the last reads has its own room
_NOTES = 64 * 1024
_SHOWN = 20  # names offered in place of one that is not found
WITHOUT_LIST = {"POLYMARKET": "LIST_NOT_SUPPORTED"}
ONLY_SHOWN = {"SX_BET"}  # PAPER has no feed of its prices: its competitions can be seen, not used


class LeagueError(ValueError):
    """Fixed diagnostics only."""


def plain(text):
    return " ".join((text or "").split()).casefold()


def _whole(text):
    """Half a character cannot be sent to a client: its server would stop."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def _name(text):
    return text if text and plain(text) and _whole(text) else None


def sx_bet(rest, leave=lambda: False):
    """The competitions with open events; the sport is the one whose number they carry. `leave` ends it between two reads."""
    sports = {row["sportId"]: _name(row.get("label")) for row in rest.read("getSports").data}
    if leave():
        raise LeagueError("STOPPED")
    rows = [{"code": str(row["leagueId"]), "name": _name(row.get("label")), "sports": [sports[row["sportId"]]] if sports.get(row.get("sportId")) else []}
            for row in rest.read("getActiveLeagues").data]
    if not rows:
        raise LeagueError("LIST_EMPTY")
    return sorted(rows, key=lambda row: int(row["code"]))


def kalshi(rest, leave=None):
    """A series is often one competition and one type of market; its tags are the sports. A text that cannot be read is left out."""
    rows = [{"code": row["ticker"], "name": _name(row.get("title")),
             "sports": list(filter(_name, row.get("tags") or []))}
            for row in rest.read("GetSeriesList", category="Sports").data["series"] if "Sports" in row.get("categories", ("Sports",))]
    if not rows:
        raise LeagueError("LIST_EMPTY")
    return sorted(rows, key=lambda row: row["code"])


READERS = {"KALSHI": kalshi, "SX_BET": sx_bet}


def load(root):
    """{provider: {"at_ms", "tried_ms", "code", "rows"}}; a file or an entry that cannot be used is no list."""
    try:
        return {provider: entry for provider, entry in _load(root).items() if _usable(entry)}
    except OSError:
        return {}


def _usable(entry):
    try:
        return (type(entry["at_ms"]) in (int, type(None)) and type(entry["tried_ms"]) is int and type(entry["code"]) in (str, type(None))
                and _whole(entry["code"] or "") and type(entry["rows"]) is list and all(
                    type(row["code"]) is str and type(row["name"]) in (str, type(None)) and type(row["sports"]) is list
                    and all(type(x) is str for x in row["sports"]) and all(map(_whole, (row["code"], row["name"] or "", *row["sports"])))
                    for row in entry["rows"]))
    except (KeyError, TypeError):
        return False


def _load(root):
    """Every entry as it is, also one of another program that this one cannot use."""
    try:
        with open(Path(root) / _FILE, "rb") as stream:
            raw = stream.read(_MOST + _NOTES + 1)
    except FileNotFoundError:
        return {}
    try:
        value = json.loads(raw) if len(raw) <= _MOST + _NOTES else None
        return value if type(value) is dict else {}
    except (ValueError, RecursionError):
        return {}


def save(root, provider, *, now_ms, rows=None, code=None):
    """After a failed read the last good list stays, with its own time. A file that cannot be read now is not replaced: it may hold good ones.

    The entry of another provider stays as it is, also when this program cannot use it."""
    lists = _load(root)
    before = lists.get(provider)
    if not _usable(before):
        before = {"at_ms": None, "rows": []}
    lists[provider] = {"tried_ms": now_ms, "code": code, "at_ms": before["at_ms"] if rows is None else now_ms,
                       "rows": before["rows"] if rows is None else rows}
    text = json.dumps(lists)
    if rows is not None and sum(len(json.dumps(entry["rows"] if _usable(entry) else entry)) for entry in lists.values() if not _usable(entry) or entry["rows"]) > _MOST:  # the good lists already there stay, of this provider and of the others
        return save(root, provider, now_ms=now_ms, code="LIST_TOO_LARGE")
    scratch = Path(root) / (_FILE + ".tmp")
    fd = os.open(scratch, os.O_CREAT | os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        os.replace(scratch, Path(root) / _FILE)
    except OSError:
        scratch.unlink(missing_ok=True)  # on a full disk the ledgers need the room
        raise


def _of(rows, sport):
    return [row for row in rows if plain(sport) in map(plain, row["sports"])]


def show(root, sport=None):
    """For every provider its sports, or the competitions of one sport, and whether PAPER can use them."""
    lists, answer = load(root), []
    for provider in sorted({*READERS, *WITHOUT_LIST}):
        if provider in WITHOUT_LIST:
            answer.append({"provider": provider, "available": False, "usable_in_paper": True, "code": WITHOUT_LIST[provider]})
            continue
        entry = lists.get(provider) or {"at_ms": None, "code": "NOT_READ_YET", "rows": []}
        view = {"provider": provider, "available": entry["at_ms"] is not None, "usable_in_paper": provider not in ONLY_SHOWN, "code": entry["code"], "at_ms": entry["at_ms"]}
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
    """(rows, problems, entry) for names or codes of one sport. Any problem means that nothing should be applied.

    A text that is the code of one row and the name of another is as unclear as a name of two rows."""
    if (type(sport) is not str or not plain(sport) or type(wanted) is not list or not 1 <= len(wanted) <= 100
            or any(type(text) is not str or not plain(text) or not _whole(text) for text in wanted)):
        raise LeagueError("INVALID_REQUEST")
    entry = load(root).get(provider)
    if provider not in READERS or provider in ONLY_SHOWN or entry is None or entry["at_ms"] is None:
        raise LeagueError("LEAGUES_UNAVAILABLE")
    rows, chosen, problems = _of(entry["rows"], sport), {}, []
    if not rows:
        raise LeagueError("SPORT_UNKNOWN")
    for text in dict.fromkeys(wanted):
        same = [row for row in rows if row["code"] == text or plain(row["name"]) == plain(text)]
        if len(same) == 1:
            chosen[same[0]["code"]] = {"code": same[0]["code"], "name": same[0]["name"]}
            continue
        near = same or [row for row in rows if plain(text) in plain(row["name"])]
        problems.append({"asked": text, "code": "LEAGUE_AMBIGUOUS" if same else "LEAGUE_UNKNOWN", "found": len(near),
                         "candidates": [{"code": row["code"], "name": row["name"]} for row in near[:_SHOWN]]})
    return list(chosen.values()), problems, entry
