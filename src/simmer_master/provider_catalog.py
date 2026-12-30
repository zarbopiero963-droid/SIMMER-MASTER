"""What the providers publish, kept in one private file: sports, competitions, events, markets with their outcomes and prices.

It stands alone: no PAPER account, ledger, strategy or key is needed or touched, and nothing here starts or changes one.
Prices are those of the last reading, to look at and never to decide with: PAPER only decides on its own live books.
What a provider does not publish stays absent. What a list no longer shows is NOT_OBSERVED, which is not the same as closed.
"""
from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from functools import partial
import errno
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

_FILE, _LOCK, _VERSION = "provider-catalog.db", "provider-catalog.lock.db", 1
KINDS = "SPORT", "LEAGUE", "EVENT", "MARKET"
_PAGES, _MOST_ROWS, _TEXT = 5000, 5000, 512
_LOOKED_AT = 300  # absent markets asked for by name after a complete reading
_KEPT_READINGS = 200  # of each provider
_GONE = 5000  # rows forgotten in one write
_DAY = 86_400_000
_SCHEMA = """
CREATE TABLE items (provider TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, league TEXT, event TEXT, name TEXT, folded TEXT NOT NULL,
 state TEXT, state_ms INTEGER, starts_ms INTEGER, source_ms INTEGER, first_ms INTEGER NOT NULL, last_ms INTEGER NOT NULL, looked_ms INTEGER,
 later INTEGER NOT NULL, final INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY (provider,kind,id)) WITHOUT ROWID;
CREATE INDEX items_league ON items(kind,provider,league);
CREATE INDEX items_event ON items(kind,provider,event);
CREATE INDEX items_start ON items(kind,starts_ms);
CREATE TABLE sports (provider TEXT NOT NULL, league TEXT NOT NULL, folded TEXT NOT NULL, PRIMARY KEY (provider,league,folded)) WITHOUT ROWID;
CREATE TABLE sightings (provider TEXT NOT NULL, scope TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, reading INTEGER NOT NULL, present INTEGER NOT NULL,
 PRIMARY KEY (provider,scope,kind,id)) WITHOUT ROWID;
CREATE INDEX sightings_item ON sightings(provider,kind,id,present);
CREATE TABLE readings (id INTEGER PRIMARY KEY, provider TEXT NOT NULL, scope TEXT NOT NULL, begun_ms INTEGER NOT NULL, ended_ms INTEGER,
 complete INTEGER NOT NULL, code TEXT, again_ms INTEGER, pages INTEGER NOT NULL, seen INTEGER NOT NULL, added INTEGER NOT NULL, absent INTEGER NOT NULL,
 forgotten INTEGER NOT NULL DEFAULT 0);
CREATE INDEX readings_scope ON readings(provider,scope,id);
"""


_READING = "begun_ms", "ended_ms", "code", "again_ms", "pages", "seen", "added", "absent", "forgotten"
_CUT_OFF = "UPDATE readings SET ended_ms=begun_ms, code='INTERRUPTED' WHERE ended_ms IS NULL"
_SHOWN = "EXISTS (SELECT 1 FROM sightings s WHERE (s.provider,s.kind,s.id,s.present)=(i.provider,i.kind,i.id,1))"


class CatalogError(ValueError):
    """Fixed diagnostics only."""


@dataclass(frozen=True)
class Item:
    """One thing as published. ``state`` is the provider's own word; ``final``: the provider says that it is over."""
    kind: str
    id: str
    name: str | None = None
    league: str | None = None
    event: str | None = None
    state: str | None = None
    starts_ms: int | None = None
    source_ms: int | None = None
    final: bool = False
    sports: tuple = ()
    data: dict = field(default_factory=dict)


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
    return text if type(text) is str and plain(text) and _whole(text) else None


def _json(value):
    def other(x):
        if isinstance(x, Decimal):
            return format(x, "f")
        raise TypeError
    return json.dumps(value, default=other, separators=(",", ":"), sort_keys=True)


def private_folder(folder):
    """An existing folder; where the system has permissions, only its owner may open it."""
    folder = Path(folder)
    try:
        found = os.lstat(folder)
    except OSError:
        raise CatalogError("FOLDER_UNAVAILABLE") from None
    if not stat.S_ISDIR(found.st_mode) or os.name == "posix" and (found.st_mode & 0o077 or found.st_uid != os.geteuid()):
        raise CatalogError("FOLDER_NOT_PRIVATE")
    return folder


def _ours(folder, name):
    """The path of a file of the catalogue. A link in its place could lead to somebody else's database."""
    path = private_folder(folder) / name
    if os.path.lexists(path) and not stat.S_ISREG(os.lstat(path).st_mode):
        raise CatalogError("FILE_NOT_REGULAR")
    return path


@contextmanager
def single_writer(folder):
    """True for one program at a time. SQLite holds the lock, on every system, and the system drops it with the process."""
    path = _ours(folder, _LOCK)
    try:
        opened = sqlite3.connect(path, timeout=1, isolation_level=None)  # a client can be looking at it: see running()
    except sqlite3.Error as exc:
        raise CatalogError(_told(exc, "LOCK_UNREADABLE")) from None
    with closing(opened) as con:
        try:
            con.execute("BEGIN EXCLUSIVE")
        except sqlite3.DatabaseError as exc:
            if _primary(exc) != sqlite3.SQLITE_BUSY:
                raise CatalogError(_told(exc, "LOCK_UNREADABLE")) from None
            yield False
            return
        yield True


def running(folder):
    """Whether the program is at work, None when it cannot be told. Only a read: clients do not see each other, and nothing is written."""
    path = _ours(folder, _LOCK)
    if not path.exists():
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as con:
            con.execute("SELECT 1 FROM sqlite_master").fetchone()
    except sqlite3.Error as exc:
        return True if _primary(exc) == sqlite3.SQLITE_BUSY else None
    return False


def _primary(exc):
    return getattr(exc, "sqlite_errorcode", 0) & 0xFF


def _told(exc, otherwise):
    """The disk can refuse for a while, and then the file is as good as before: that is not a file that cannot be read."""
    code = getattr(exc, "sqlite_errorcode", 0)
    if code in (sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR_WRITE, sqlite3.SQLITE_IOERR_SHMSIZE):
        return "DISK_FULL"
    return {sqlite3.SQLITE_IOERR: "DISK_ERROR", sqlite3.SQLITE_BUSY: "FILE_BUSY", sqlite3.SQLITE_CANTOPEN: "FILE_NOT_OPENED"}.get(_primary(exc), otherwise)


class Catalog:
    """The file. ``write``: by the one program that keeps it; everybody else only reads."""

    def __init__(self, folder, *, write=False):
        self.path = _ours(folder, _FILE)
        self._write = write
        self._under_way = None, None, None  # provider, list and number of the reading of this program
        if write:
            if not self.path.exists():
                try:
                    os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
                except OSError as exc:
                    raise CatalogError("DISK_FULL" if exc.errno == errno.ENOSPC else "FILE_NOT_OPENED") from None
            with self._open() as con:
                con.execute("PRAGMA journal_mode=WAL")
                if not (version := con.execute("PRAGMA user_version").fetchone()[0]) and not con.execute("SELECT 1 FROM sqlite_master").fetchone():
                    con.execute("BEGIN IMMEDIATE")
                    for statement in _SCHEMA.split(";\n"):
                        if statement.strip():
                            con.execute(statement)
                    con.execute(f"PRAGMA user_version={version or _VERSION}")
                    con.execute("COMMIT")
                con.execute(_CUT_OFF)
        if not self.path.exists():
            raise CatalogError("NEVER_READ")

    @contextmanager
    def _open(self):
        try:
            with closing(sqlite3.connect(self.path if self._write else self.path.resolve().as_uri() + "?mode=ro", uri=not self._write, timeout=5,
                                         isolation_level=None)) as con:
                con.row_factory = sqlite3.Row
                if con.execute("PRAGMA user_version").fetchone()[0] not in ((0, _VERSION) if self._write else (_VERSION,)):
                    raise CatalogError("CATALOG_OF_ANOTHER_VERSION")
                yield con
        except sqlite3.Error as exc:
            raise CatalogError(_told(exc, "CATALOG_UNREADABLE")) from None

    @contextmanager
    def _changing(self):
        with self._open() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.execute("COMMIT")
            except BaseException:
                if con.in_transaction:  # with the disk full SQLite has already done it
                    con.execute("ROLLBACK")
                raise

    def size(self):
        """What is in use. The file never gets shorter: the room of what was forgotten is there to be used again."""
        with self._open() as con:
            pages, free, each = (con.execute("PRAGMA " + name).fetchone()[0] for name in ("page_count", "freelist_count", "page_size"))
            return (pages - free) * each

    def _pending(self):
        """What is written beside the file until no client is reading: it goes away by itself, and nothing forgotten makes it smaller."""
        try:
            return os.path.getsize(str(self.path) + "-wal")
        except FileNotFoundError:
            return 0

    def make_room(self, most, *, now_ms, keep_days):
        """Whether less than ``most`` is in use, once the oldest things are forgotten, before their time if need be.

        First those that no list shows. Then those that the reading under way has not met yet: if they are still listed it writes them again,
        and if it kept them it could never get to its end, which alone can say what is gone. And what nobody has met for ``keep_days``."""
        if self._pending() >= most:
            return False
        while (used := self.size()) >= most:
            with self._open() as con:
                known = con.execute("SELECT count(*) FROM items").fetchone()[0]
                rows = con.execute(f"SELECT i.provider,i.kind,i.id,{_SHOWN} FROM items i WHERE i.last_ms<? OR NOT EXISTS (SELECT 1 FROM sightings s INDEXED BY sightings_item"
                                   " WHERE (s.provider,s.kind,s.id,s.present)=(i.provider,i.kind,i.id,1) AND NOT ((s.provider,s.scope) IS (?,?) AND s.reading!=?))"
                                   f" ORDER BY {_SHOWN},i.last_ms,i.kind!='MARKET' LIMIT ?", (now_ms - keep_days * _DAY, *self._under_way, known * (used - most * 9 // 10) // used + 1)).fetchall()
            if not rows:
                return False
            for start in range(0, len(rows), _GONE):
                with self._changing() as con:
                    self._forget(con, part := rows[start:start + _GONE])
                    for provider in {row[0] for row in part if row[3]}:  # told where its own readings are, whoever needed the room
                        con.execute("UPDATE readings SET forgotten=forgotten+? WHERE id=(SELECT max(id) FROM readings WHERE provider=?)",
                                    (sum(row[3] for row in part if row[0] == provider), provider))
        return True

    @staticmethod
    def _forget(con, rows):
        for row in rows:
            for table in ("items", "sightings"):
                con.execute(f"DELETE FROM {table} WHERE (provider,kind,id)=(?,?,?)", tuple(row)[:3])
            if row[1] == "LEAGUE":
                con.execute("DELETE FROM sports WHERE provider=? AND league=?", (row[0], row[2]))

    # Writing --------------------------------------------------------------

    def begin(self, provider, scope, *, now_ms):
        with self._changing() as con:
            con.execute(_CUT_OFF + " AND provider=? AND scope=?", (provider, scope))  # one whose end could not be written
            reading = con.execute("INSERT INTO readings (provider,scope,begun_ms,complete,pages,seen,added,absent) VALUES (?,?,?,0,0,0,0,0)",
                                  (provider, scope, now_ms)).lastrowid
        self._under_way = provider, scope, reading
        return reading

    def page(self, reading, items, *, now_ms, once=("MARKET",)):
        """One page, whole or not at all. Returns how many of the kinds ``once`` were already in this reading, in this page too: a list that moved
        while it was read, or that is not a good one."""
        rows = list(items)
        if len(rows) > _MOST_ROWS:
            raise CatalogError("INVALID_PAGE")
        with self._changing() as con:
            provider, scope = con.execute("SELECT provider,scope FROM readings WHERE id=? AND ended_ms IS NULL", (reading,)).fetchone()
            later = con.execute("SELECT 1 FROM readings WHERE provider=? AND scope=? AND complete=1 LIMIT 1", (provider, scope)).fetchone() is not None
            again = added = seen = 0
            for item in rows:
                added += self._put(con, provider, item, now_ms, later)
                old = con.execute("SELECT reading FROM sightings WHERE (provider,scope,kind,id)=(?,?,?,?)", (provider, scope, item.kind, item.id)).fetchone()
                twice = old is not None and old[0] == reading
                again += twice and item.kind in once
                seen += not twice
                con.execute("INSERT OR REPLACE INTO sightings VALUES (?,?,?,?,?,1)", (provider, scope, item.kind, item.id, reading))
            con.execute("UPDATE readings SET pages=pages+1,seen=seen+?,added=added+? WHERE id=?", (seen, added, reading))
            return again

    @staticmethod
    def _put(con, provider, item, now_ms, later):
        if (item.kind not in KINDS or type(item.id) is not str or not 0 < len(item.id) <= _TEXT or not _whole(item.id)
                or any(value is not None and type(value) is not int for value in (item.starts_ms, item.source_ms))):
            raise CatalogError("INVALID_PAGE")
        key = provider, item.kind, item.id
        old = con.execute("SELECT state,state_ms,source_ms,first_ms,later,looked_ms FROM items WHERE (provider,kind,id)=(?,?,?)", key).fetchone()
        if old is not None and None not in (old["source_ms"], item.source_ms) and item.source_ms < old["source_ms"] <= now_ms + _DAY:
            con.execute("UPDATE items SET last_ms=? WHERE (provider,kind,id)=(?,?,?)", (now_ms, *key))
            return 0  # an older copy of the provider: what is here is newer, unless its date is one that has not come yet
        name = _name(item.name)
        con.execute("INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            *key, item.league, item.event, name, plain(name), item.state, now_ms if old is None or old["state"] != item.state else old["state_ms"],
            item.starts_ms, item.source_ms, now_ms if old is None else old["first_ms"], now_ms, old and old["looked_ms"],
            later if old is None else old["later"], item.final, _json(item.data)))
        if item.kind == "LEAGUE":
            con.execute("DELETE FROM sports WHERE provider=? AND league=?", (provider, item.id))
            con.executemany("INSERT INTO sports VALUES (?,?,?)", {(provider, item.id, plain(sport)) for sport in item.sports if _name(sport)})
        return old is None

    def end(self, reading, *, now_ms, code=None, keep_days=30):
        """Only a complete reading can say that something is no longer in the list."""
        self._under_way = None, None, None  # even if its end cannot be written
        with self._changing() as con:
            provider, scope = con.execute("SELECT provider,scope FROM readings WHERE id=? AND ended_ms IS NULL", (reading,)).fetchone()
            absent = 0
            if code is None:
                absent = con.execute("UPDATE sightings SET present=0 WHERE provider=? AND scope=? AND present=1 AND reading!=?",
                                     (provider, scope, reading)).rowcount
            con.execute("UPDATE readings SET ended_ms=?,complete=?,code=?,absent=? WHERE id=?", (now_ms, code is None, code, absent, reading))
            con.execute("DELETE FROM readings WHERE provider=? AND id<=? AND id NOT IN (SELECT max(id) FROM readings WHERE complete=1 GROUP BY provider,scope)"
                        " AND id NOT IN (SELECT id FROM readings WHERE provider=? ORDER BY id DESC LIMIT ?)", (provider, reading, provider, _KEPT_READINGS))
            if not (code or "").startswith(("MEMORY_", "DISK_")):  # without room for work, that of forgetting waits as well
                self._forget(con, con.execute(f"SELECT i.provider,i.kind,i.id FROM items i WHERE i.provider=? AND i.last_ms<? AND NOT {_SHOWN}",
                                              (provider, now_ms - keep_days * _DAY)).fetchall())
            return absent

    def again(self, provider, scope, at_ms, code=None):
        """When to ask next after the last reading, for a program that starts again meanwhile; and why so soon, if the list itself was complete."""
        with self._changing() as con:
            con.execute("UPDATE readings SET again_ms=?,code=coalesce(code,?) WHERE id=(SELECT max(id) FROM readings WHERE provider=? AND scope=?)",
                        (at_ms, code, provider, scope))

    def unexplained(self, provider, limit):
        """Markets that no list shows and that nobody said are over: those never asked for by name first."""
        with self._open() as con:
            return [row[0] for row in con.execute(
                f"SELECT i.id FROM items i WHERE i.provider=? AND i.kind='MARKET' AND NOT i.final AND NOT {_SHOWN} ORDER BY i.looked_ms IS NOT NULL,i.looked_ms,i.id LIMIT ?", (provider, limit))]

    def places(self, provider, names):
        """{market: (competition, start)}, which a market asked for by name does not tell again."""
        with self._open() as con:
            return {row[0]: (row[1], row[2]) for row in con.execute(
                "SELECT id,league,starts_ms FROM items WHERE provider=? AND kind='MARKET' AND id IN (SELECT value FROM json_each(?))", (provider, _json(names)))}

    def explain(self, provider, asked, items, *, now_ms):
        """What the provider says of markets asked for by name. One it does not return stays as it was."""
        with self._changing() as con:
            for item in items:
                if item.id not in asked or item.kind != "MARKET":
                    raise CatalogError("INVALID_PAGE")
                self._put(con, provider, item, now_ms, True)
            con.executemany("UPDATE items SET looked_ms=? WHERE provider=? AND kind='MARKET' AND id=?", [(now_ms, provider, name) for name in asked])

    # Reading --------------------------------------------------------------

    def status(self):
        """For every provider how its last readings went, and how much there is."""
        with self._open() as con:
            answer = {}
            for provider, scope in con.execute("SELECT DISTINCT provider,scope FROM readings ORDER BY provider,scope").fetchall():
                last = con.execute("SELECT * FROM readings WHERE provider=? AND scope=? ORDER BY id DESC LIMIT 1", (provider, scope)).fetchone()
                good = con.execute("SELECT * FROM readings WHERE provider=? AND scope=? AND complete=1 ORDER BY id DESC LIMIT 1", (provider, scope)).fetchone()
                view = answer.setdefault(provider, {"provider": provider, "lists": [], "held": {}})
                view["lists"].append({
                    "scope": scope, "last": {name: last[name] for name in _READING} | {"complete": bool(last["complete"])}, "complete_ms": good and good["ended_ms"]})
            for provider, kind, held, shown in con.execute(
                    f"SELECT i.provider,i.kind,count(*),sum({_SHOWN}) FROM items i GROUP BY i.provider,i.kind").fetchall():
                if provider in answer:
                    answer[provider]["held"][kind] = {"known": held, "observed": shown}
            return list(answer.values())

    def readings(self, *, provider, limit=50):
        """The last readings of a provider, the newest first: when, whether complete, what they found new or no longer there."""
        if type(provider) is not str or not _whole(provider) or type(limit) is not int or not 1 <= limit <= _KEPT_READINGS:
            raise CatalogError("INVALID_REQUEST")
        with self._open() as con:
            return {"readings": [{name: row[name] for name in ("scope", *_READING)} | {"complete": bool(row["complete"])}
                                 for row in con.execute("SELECT * FROM readings WHERE provider=? ORDER BY id DESC LIMIT ?", (provider, limit))]}

    def search(self, kind, *, provider=None, sport=None, league=None, event=None, text=None, state=None, from_ms=None, to_ms=None,
               new_since_ms=None, observed=True, limit=50, cursor=None):
        """A page of things of one kind, by start and then by identity. ``new_since_ms``: seen first since then, and not in the first reading of all."""
        texts = {"provider": provider, "sport": sport, "league": league, "event": event, "text": text, "state": state}
        times = {"from_ms": from_ms, "to_ms": to_ms, "new_since_ms": new_since_ms}
        if (type(kind) is not str or kind not in KINDS or any(value is not None and (type(value) is not str or not plain(value) or len(value) > _TEXT or not _whole(value)) for value in texts.values())
                or any(value is not None and (type(value) is not int or not 0 <= value < 2**53) for value in times.values())
                or type(observed) not in (bool, type(None)) or type(limit) is not int or not 1 <= limit <= 200):
            raise CatalogError("INVALID_REQUEST")
        digest = hashlib.sha256(_json([kind, texts, times, observed]).encode()).hexdigest()[:16]
        where, values = ["i.kind=?"], [kind]
        for name in ("provider", "league", "event", "state"):
            if texts[name] is not None:
                where.append("i.id=?" if name == kind.lower() else f"i.{name}=?")
                values.append(texts[name])
        if sport is not None:
            where.append("i.folded=?" if kind == "SPORT" else "(i.provider," + ("i.id" if kind == "LEAGUE" else "i.league") + ") IN (SELECT provider,league FROM sports WHERE folded=?)")
            values.append(plain(sport))
        if text is not None:
            where.append("instr(i.folded,?)")
            values.append(plain(text))
        for name, test in (("from_ms", "i.starts_ms>=?"), ("to_ms", "i.starts_ms<?"), ("new_since_ms", "i.later AND i.first_ms>=?")):
            if times[name] is not None:
                where.append(test)
                values.append(times[name])
        if observed is not None:
            where.append(_SHOWN if observed else "NOT " + _SHOWN)
        if cursor is not None:
            where.append("(coalesce(i.starts_ms,9007199254740992),i.provider,i.id)>(?,?,?)")
            values += _place(cursor, digest)
        with self._open() as con:
            rows = con.execute(f"SELECT i.*,{_SHOWN} AS seen FROM items i WHERE {' AND '.join(where)}"
                               " ORDER BY coalesce(i.starts_ms,9007199254740992),i.provider,i.id LIMIT ?", (*values, limit + 1)).fetchall()
            more, rows = len(rows) > limit, rows[:limit]
            return {"items": [self._view(con, row) for row in rows], "next": _mark(rows[-1], digest) if more else None}

    @staticmethod
    def _view(con, row):
        def name(kind, code):
            found = code and con.execute("SELECT name FROM items WHERE (provider,kind,id)=(?,?,?)", (row["provider"], kind, code)).fetchone()
            return found[0] if found else None
        view = {"provider": row["provider"], "kind": row["kind"], "id": row["id"], "name": row["name"], "state": row["state"],
                "observed": "OBSERVED" if row["seen"] else "NOT_OBSERVED", "over": bool(row["final"]),
                **{key: row[key] for key in ("starts_ms", "source_ms", "first_ms", "last_ms", "state_ms")}, **json.loads(row["data"])}
        if row["kind"] in ("EVENT", "MARKET"):
            view |= {"league": row["league"], "league_name": name("LEAGUE", row["league"])}
        if row["kind"] == "MARKET":
            view |= {"event": row["event"], "event_name": name("EVENT", row["event"])}
        return view


def _mark(row, digest):
    return urlsafe_b64encode(_json([digest, 9007199254740992 if row["starts_ms"] is None else row["starts_ms"], row["provider"], row["id"]]).encode()).decode()


def _place(cursor, digest):
    try:
        found, start, provider, name = json.loads(urlsafe_b64decode(cursor.encode("ascii")))
        if found != digest or type(start) is not int or not -2**63 <= start <= 2**53 or any(type(text) is not str or not _whole(text) for text in (provider, name)):
            raise ValueError
    except (AttributeError, ValueError, TypeError, RecursionError):
        raise CatalogError("INVALID_CURSOR") from None
    return start, provider, name


# Providers ---------------------------------------------------------------

def _ms(text):
    return None if text is None else int(datetime.fromisoformat(text).timestamp() * 1000)


def _walk(read, name, **asked):
    """The data of every page. The list ends where the provider names no other page: one already read, coming back, is not its end."""
    cursor, seen = None, set()
    while True:
        page = read(**asked, **({} if cursor is None else {name: cursor}))
        yield page.data
        cursor = page.cursor
        if cursor is None:
            return
        if cursor in seen:
            raise CatalogError("PAGES_REPEATED")  # nothing is concluded about what was not seen
        seen.add(cursor)


class Kalshi:
    """The series of the category Sports, and their open events with the markets. A series is often one competition and one type of market."""
    scope = "category=Sports;status=open"
    batch = 50
    once = "EVENT", "MARKET"
    _FIELDS = ("event_ticker", "market_type", "yes_sub_title", "no_sub_title", "yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars", "last_price_dollars",
               "yes_bid_size_fp", "yes_ask_size_fp", "volume_fp", "volume_24h_fp", "open_interest_fp", "open_time", "close_time", "expected_expiration_time", "result")

    def __init__(self, rest):
        self.rest, self.limit = rest, 100

    def pages(self):
        series = {}
        for row in self.rest.read("GetSeriesList", category="Sports").data["series"]:
            if "Sports" in row.get("categories", ("Sports",)):
                series[row["ticker"]] = row
        if not series:
            raise CatalogError("LIST_EMPTY")
        rows = [Item("SPORT", plain(tag), tag) for tag in {plain(tag): tag for row in series.values() for tag in row.get("tags") or () if _name(tag)}.values()]
        rows += [Item("LEAGUE", ticker, row.get("title"), source_ms=_ms(row.get("last_updated_ts")), sports=tuple(row.get("tags") or ()),
                      data={"sports": row.get("tags"), "category": row.get("category")}) for ticker, row in series.items()]
        for start in range(0, len(rows), _MOST_ROWS):
            yield rows[start:start + _MOST_ROWS]
        found = False
        try:
            for data in _walk(partial(self.rest.read, "GetEvents"), "cursor", status="open", limit=self.limit, with_nested_markets=True, with_milestones=True):
                rows = [item for row in data["events"] if row["series_ticker"] in series for item in self._event(row, data.get("milestones", ()))]
                found = found or bool(rows)
                for start in range(0, len(rows) or 1, _MOST_ROWS):
                    yield rows[start:start + _MOST_ROWS]
        except ValueError as exc:
            if getattr(exc, "detail", None) == "RESPONSE_TOO_LARGE":
                self.limit = max(self.limit // 5, 1)  # from the first page, at the next reading: a cursor belongs to its limit
            raise
        if not found:
            raise CatalogError("LIST_EMPTY")  # with so many competitions, more likely a fault than the end of them all

    def _event(self, row, milestones):
        known = [stone for stone in milestones if row["event_ticker"] in stone.get("primary_event_tickers", ())]
        starts, kinds = {stone.get("start_date") for stone in known}, {stone.get("type") for stone in known}
        begins = _ms(*starts) if len(starts) == 1 and kinds != {None} else None
        kind, league = next(iter(kinds)) if len(kinds) == 1 else None, row["series_ticker"]
        yield Item("EVENT", row["event_ticker"], row.get("title"), league, starts_ms=begins, source_ms=_ms(row.get("last_updated_ts")),
                   data={"sub_title": row.get("sub_title"), "type": kind, "category": row.get("category")})
        for market in row.get("markets", ()):
            yield self._market(market, league, begins)

    def _market(self, row, league, begins):
        yes, no = ({"name": row.get(side + "_sub_title"), "side": side, "token": f"kalshi.{side}.{row['ticker']}", "bid": row.get(side + "_bid_dollars"),
                    "ask": row.get(side + "_ask_dollars")} for side in ("yes", "no"))
        return Item("MARKET", row["ticker"], row.get("title"), league, row["event_ticker"], row["status"], begins, _ms(row.get("updated_time")),
                    row["status"] == "finalized", data={"outcomes": [yes, no], "prices": "PUBLISHED_WITH_THE_LIST", "native": {key: row[key] for key in self._FIELDS if key in row}})

    def look(self, names, known):
        rows = self.rest.read("GetMarkets", tickers=",".join(names)).data["markets"]
        return [self._market(row, *known[row["ticker"]]) for row in rows if row["ticker"] in known]


class SXBet:
    """The competitions with open events, and the active markets. Prices need a read key and are not here."""
    scope = "markets=active"
    batch = 30
    once = "MARKET",  # the event of several markets is in several pages
    _FIELDS = ("type", "line", "group1", "group2", "mainLine", "liveEnabled", "hasVolume", "isQuarterLineMarket", "outcomeVoidName", "outcome", "teamOneScore",
               "teamTwoScore", "reportedDate")

    def __init__(self, rest):
        self.rest = rest

    def pages(self):
        sports = {row["sportId"]: row.get("label") for row in self.rest.read("getSports").data}
        yield [Item("SPORT", plain(name), name, data={"code": code}) for code, name in {code: name for code, name in sports.items() if _name(name)}.items()]
        rows = self.rest.read("getActiveLeagues").data
        if not rows:
            raise CatalogError("LIST_EMPTY")
        leagues = {str(row["leagueId"]) for row in rows}
        yield [Item("LEAGUE", str(row["leagueId"]), row.get("label"), sports=(sports.get(row.get("sportId")),) if _name(sports.get(row.get("sportId"))) else (),
                    data={"sports": [sports[row["sportId"]]] if _name(sports.get(row.get("sportId"))) else None}) for row in rows]
        found = False
        for data in _walk(partial(self.rest.read, "getActiveMarkets"), "paginationKey", pageSize=100):
            found = found or bool(data["markets"])
            yield self._rows(data["markets"], leagues)
        if not found:
            raise CatalogError("LIST_EMPTY")  # competitions with open events and no market at all

    def _rows(self, rows, leagues=frozenset()):
        items, markets = {}, []  # a market told twice stays twice: whoever writes the page must see it
        for row in rows:
            league, event, sport = str(row["leagueId"]) if "leagueId" in row else None, row.get("sportXeventId", row.get("sportXEventId")), row.get("sportLabel")
            if leagues and league is not None and league not in leagues:  # listed with a market only
                items["LEAGUE", league] = Item("LEAGUE", league, row.get("leagueLabel"), sports=(sport,) if _name(sport) else (), data={"sports": [sport] if _name(sport) else None})
            start = row.get("gameTime")
            start = int(start) * 1000 if type(start) in (int, Decimal) and start > 0 else None
            teams = [row.get("teamOneName"), row.get("teamTwoName")]
            if event:
                items["EVENT", event] = Item("EVENT", event, " - ".join(teams) if all(map(_name, teams)) else None, league, starts_ms=start, data={"teams": teams})
            markets.append(Item(
                "MARKET", row["marketHash"].lower(), " / ".join(name for name in (row.get("outcomeOneName"), row.get("outcomeTwoName")) if _name(name)), league, event,
                row.get("status"), start, None, row.get("outcome") is not None,
                data={"outcomes": [{"name": row.get(key), "bid": None, "ask": None} for key in ("outcomeOneName", "outcomeTwoName")], "prices": "NEED_A_READ_KEY",
                      "native": {key: row[key] for key in self._FIELDS if key in row}}))
        return [*items.values(), *markets]

    def look(self, names, known):
        return [item for item in self._rows(self.rest.read("findMarkets", marketHashes=names).data) if item.kind == "MARKET" and item.id in names]


ADAPTERS = {"KALSHI": Kalshi, "SX_BET": SXBet, "SX_BET_TORONTO": SXBet}
UNSUPPORTED = {"POLYMARKET": "LIST_NOT_SUPPORTED"}


def read_all(catalog, provider, adapter, *, clock, pause=lambda: False, room=lambda: None, keep_days=30):
    """One reading of everything. ``pause`` waits between two requests, and ends it when true; ``room`` says why there is no more of it:
    then nothing is asked, and nothing written.

    Returns its code, None when complete and nothing else was left for later: the list can be whole and those it no longer shows not looked at. An error of the provider is noted and raised again for whoever decides when to try again."""
    reading, moved, code = catalog.begin(provider, adapter.scope, now_ms=clock()), 0, None
    try:
        pages, count = iter(adapter.pages()), 0
        # Before a request, because an answer takes room as well, and again before it is written.
        while (code := room()) is None and (items := next(pages, None)) is not None and (code := room()) is None:
            count += 1
            moved += catalog.page(reading, items, now_ms=clock(), once=adapter.once)
            if count >= _PAGES:
                code = "PAGE_BUDGET"
            elif pause():
                code = "STOPPED"
            if code is not None:
                break
    except Exception as exc:
        catalog.end(reading, now_ms=clock(), code=getattr(exc, "code", None) or (str(exc) if isinstance(exc, CatalogError) else "INVALID_RESPONSE"), keep_days=keep_days)
        raise
    if code is None and moved:
        code = "LIST_CHANGED_WHILE_READ"  # something may have moved out of a page not yet read as well
    catalog.end(reading, now_ms=clock(), code=code, keep_days=keep_days)
    if code in (None, "LIST_CHANGED_WHILE_READ"):
        names = catalog.unexplained(provider, _LOOKED_AT)
        for start in range(0, len(names), adapter.batch):
            asked = names[start:start + adapter.batch]
            if (short := room()) is not None:
                return short
            told = adapter.look(asked, catalog.places(provider, asked))
            if (short := room()) is not None:
                return short
            clear = [item for item in told if all(other == item for other in told if other.id == item.id)]  # told in two ways, a market stays as it was
            catalog.explain(provider, asked, clear, now_ms=clock())
            if pause():
                break
    return code
