"""Versioned offline configuration; never dispatches, schedules or creates orders."""
from contextlib import closing, contextmanager
import json
import re
import sqlite3
import os
from pathlib import Path

MODES = {"manual", "assisted", "experimental"}
PROVIDERS = {"sx_bet": {"toronto"}, "kalshi": {"demo"},
             "polymarket": {"paper"}, "local": {"paper", "offline"}}
# Removed provider: an existing store stays readable, nothing can be written to it.
RETIRED = {("simmer", "sim")}
FIELD_MAXIMUMS = {"price_bps": 10000, "score": 10**7, "elapsed_seconds": 10**7, "indicator_bps": 10000}
_OPS = {"lt", "lte", "eq", "gte", "gt"}
_ACTIONS = {"entry", "exit"}
_TRANSITIONS = {
    "start": ({"draft"}, "selected"),
    "suspend": ({"selected"}, "suspended"),
    "resume": ({"suspended"}, "selected"),
    "archive": ({"draft", "suspended"}, "archived"),
    "remove": ({"draft", "suspended", "archived"}, "removed"),
}


class ConfigError(ValueError):
    """Invalid or conflicting configuration request."""


def identifier(value):
    if type(value) is not str or re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value) is None:
        raise ConfigError("Invalid reference")
    return value


def integer(value, low=0, high=10**12):
    if type(value) is not int or not low <= value <= high:
        raise ConfigError("Invalid integer")
    return value


def shape(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ConfigError("Unexpected configuration fields")


def bounded(value, limit):
    if type(value) is not list or not 1 <= len(value) <= limit:
        raise ConfigError("Invalid list")
    return value


def validate(spec, capabilities):
    shape(spec, ("sport", "competition", "market", "entry", "exit", "actions",
                 "budget_units", "stake_units", "max_positions", "interval_seconds"))
    for name in ("sport", "competition", "market"):
        identifier(spec[name])
    for name in ("entry", "exit"):
        ranges = {}
        for condition in bounded(spec[name], 16):
            shape(condition, ("field", "op", "value"))
            if not isinstance(condition["field"], str) or condition["field"] not in FIELD_MAXIMUMS:
                raise ConfigError("Unsupported condition")
            if not isinstance(condition["op"], str) or condition["op"] not in _OPS:
                raise ConfigError("Unsupported comparison")
            field, op = condition["field"], condition["op"]
            cap = FIELD_MAXIMUMS[field]
            value = integer(condition["value"], high=cap)
            low, high = ranges.get(field, (0, cap))
            if op in {"eq", "gte", "gt"}:
                low = max(low, value + (op == "gt"))
            if op in {"eq", "lte", "lt"}:
                high = min(high, value - (op == "lt"))
            if low > high:
                raise ConfigError("Incompatible conditions")
            ranges[field] = low, high
    seen = set()
    for action in bounded(spec["actions"], 6):
        shape(action, ("kind", "fraction_bps"))
        kind = identifier(action["kind"])
        if kind not in capabilities or kind in seen:
            raise ConfigError("Unsupported or repeated action")
        seen.add(kind)
        integer(action["fraction_bps"], 1, 10000)
    budget = integer(spec["budget_units"], 1)
    integer(spec["stake_units"], 1, budget)
    integer(spec["max_positions"], 1, 10000)
    integer(spec["interval_seconds"], 1, 86400)
    return json.dumps(spec, sort_keys=True, separators=(",", ":"))


class ConfigStore:
    """One trusted operator-owned database per exact synthetic scope."""

    def __init__(self, path, *, provider, environment, account, capabilities, create_if_missing=True):
        for value in (provider, environment, account):
            identifier(value)
        self._retired = (provider, environment) in RETIRED
        if not self._retired and environment not in PROVIDERS.get(provider, ()):
            raise ConfigError("Unsupported offline scope")
        self.capabilities = frozenset(capabilities)
        if not self.capabilities or not self.capabilities <= _ACTIONS:
            raise ConfigError("Invalid capability profile")
        self.path = Path(os.path.abspath(path))
        self.scope = (provider, environment, account)
        self._binding = (json.dumps(self.scope), json.dumps(sorted(self.capabilities)), 1)
        if not create_if_missing or self._retired:
            with self._tx():
                pass
            return
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            with self._tx():
                pass
        except OSError as exc:
            raise ConfigError("Configuration store unavailable") from exc
        else:
            os.close(fd)
            with self._tx(True, initialize=True) as db:
                if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                    raise ConfigError("New configuration store is not empty")
                db.execute("CREATE TABLE binding (id INTEGER PRIMARY KEY CHECK(id=1), scope TEXT NOT NULL, caps TEXT NOT NULL, schema_version INTEGER NOT NULL, watermark INTEGER NOT NULL)")
                db.execute("CREATE TABLE configs (id TEXT PRIMARY KEY, mode TEXT NOT NULL, current INTEGER NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL)")
                db.execute("CREATE TABLE versions (id TEXT NOT NULL, version INTEGER NOT NULL, spec TEXT NOT NULL, PRIMARY KEY(id, version))")
                db.execute("CREATE TABLE audit (seq INTEGER PRIMARY KEY, id TEXT NOT NULL, verb TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL, at INTEGER NOT NULL, origin_id TEXT, origin_version INTEGER)")
                db.execute("CREATE INDEX audit_page ON audit(id,seq)")
                db.execute("INSERT INTO binding VALUES(1,?,?,?,0)", self._binding)

    @contextmanager
    def _tx(self, write=False, *, initialize=False):
        if write and self._retired:
            raise ConfigError("Removed provider: read only")
        uri = self.path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        try:
            with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=.25)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if not initialize:
                    if db.execute("SELECT scope,caps,schema_version FROM binding WHERE id=1").fetchone() != self._binding:
                        raise ConfigError("Configuration store scope mismatch")
                yield db
                db.commit()
        except sqlite3.Error as exc:
            raise ConfigError("Configuration store unavailable") from exc

    def validate(self, spec):
        return json.loads(validate(spec, self.capabilities))

    @staticmethod
    def _get(db, ref, version=None):
        row = db.execute("SELECT mode,current,state,revision FROM configs WHERE id=?", (identifier(ref),)).fetchone()
        if row is None:
            raise ConfigError("Unknown configuration")
        mode, current, state, revision = row
        version = current if version is None else integer(version, 1)
        record = db.execute("SELECT spec FROM versions WHERE id=? AND version=?", (ref, version)).fetchone()
        if record is None:
            raise ConfigError("Unknown version")
        return {"id": ref, "mode": mode, "version": version, "current": current,
                "state": state, "revision": revision, "spec": json.loads(record[0])}

    @staticmethod
    def _audit(db, ref, verb, version, state, at, revision, origin=(None, None)):
        integer(at)
        if at < db.execute("SELECT watermark FROM binding").fetchone()[0]:
            raise ConfigError("Clock moved backwards")
        db.execute("UPDATE binding SET watermark=?", (at,))
        db.execute("INSERT INTO audit(id,verb,version,state,revision,at,origin_id,origin_version) VALUES (?,?,?,?,?,?,?,?)",
                   (ref, verb, version, state, revision, at, *origin))

    def get(self, ref, version=None):
        with self._tx() as db:
            return self._get(db, ref, version)

    def compare(self, ref, left, right):
        with self._tx() as db:
            a = self._get(db, ref, integer(left, 1))["spec"]
            b = self._get(db, ref, integer(right, 1))["spec"]
            return {k: {"before": a[k], "after": b[k]} for k in sorted(a) if a[k] != b[k]}

    def history(self, ref, *, after=0, limit=50):
        integer(after)
        integer(limit, 1, 100)
        with self._tx() as db:
            self._get(db, ref)
            return db.execute("SELECT seq,verb,version,state,revision,at,origin_id,origin_version FROM audit WHERE id=? AND seq>? ORDER BY seq LIMIT ?", (ref,after,limit)).fetchall()

    def create(self, ref, mode, spec, *, at, duplicate_from=None):
        identifier(ref)
        with self._tx(True) as db:
            verb = "create"
            if duplicate_from is not None:
                if type(duplicate_from) not in (tuple,list) or len(duplicate_from) != 2:
                    raise ConfigError("Explicit source version required")
                src = self._get(db, duplicate_from[0], integer(duplicate_from[1], 1))
                if src["state"] == "removed":
                    raise ConfigError("Configuration removed")
                mode, spec, verb = src["mode"], src["spec"], "duplicate"
            if not isinstance(mode, str) or mode not in MODES:
                raise ConfigError("Unknown creation mode")
            data = validate(spec, self.capabilities)
            if db.execute("SELECT 1 FROM configs WHERE id=?", (ref,)).fetchone():
                raise ConfigError("Configuration identifier already used")
            db.execute("INSERT INTO configs VALUES(?,?,1,'draft',1)", (ref, mode))
            db.execute("INSERT INTO versions VALUES(?,1,?)", (ref, data))
            self._audit(db, ref, verb, 1, "draft", at, 1, duplicate_from or (None, None))
            return self._get(db, ref)

    def change(self, ref, verb, *, expected_version, expected_state, expected_revision, at, spec=None):
        with self._tx(True) as db:
            old = self._get(db, ref)
            version, state = old["version"], old["state"]
            if integer(expected_version, 1) != version or expected_state != state or integer(expected_revision, 1) != old["revision"]:
                raise ConfigError("Stale configuration")
            if verb == "edit":
                if state not in {"draft", "suspended"}:
                    raise ConfigError("Configuration is not editable")
                version += 1
                db.execute("INSERT INTO versions VALUES(?,?,?)",
                           (ref, version, validate(spec, self.capabilities)))
            else:
                if spec is not None or not isinstance(verb, str) or verb not in _TRANSITIONS:
                    raise ConfigError("Unknown transition")
                allowed, destination = _TRANSITIONS[verb]
                if state not in allowed or (verb in {"start", "resume"} and old["mode"] == "experimental"):
                    raise ConfigError("Invalid configuration transition")
                state = destination
            db.execute("UPDATE configs SET current=?,state=?,revision=revision+1 WHERE id=?", (version, state, ref))
            self._audit(db, ref, verb, version, state, at, old["revision"] + 1)
            return self._get(db, ref)
