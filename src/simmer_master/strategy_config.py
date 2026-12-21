"""Versioned offline configuration; never dispatches, schedules or creates orders."""
from contextlib import closing, contextmanager
import json
import re
import sqlite3

MODES = {"manual", "assisted", "experimental"}
PROVIDERS = {"simmer": {"sim"}, "sx_bet": {"toronto"}, "kalshi": {"demo"},
             "polymarket": {"paper"}, "local": {"paper", "offline"}}
_FIELDS = {"price_bps", "score", "elapsed_seconds", "indicator_bps"}
_OPS = {"lt", "lte", "eq", "gte", "gt"}
_ACTIONS = {"entry", "exit", "dutching", "stop_loss", "take_profit", "cashout"}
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
        for condition in bounded(spec[name], 16):
            shape(condition, ("field", "op", "value"))
            if not isinstance(condition["field"], str) or condition["field"] not in _FIELDS:
                raise ConfigError("Unsupported condition")
            if not isinstance(condition["op"], str) or condition["op"] not in _OPS:
                raise ConfigError("Unsupported comparison")
            integer(condition["value"], high=10000 if condition["field"].endswith("_bps") else 10**7)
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

    def __init__(self, path, *, provider, environment, account, capabilities):
        for value in (provider, environment, account):
            identifier(value)
        if environment not in PROVIDERS.get(provider, ()):
            raise ConfigError("Unsupported offline scope")
        self.capabilities = frozenset(capabilities)
        if not self.capabilities or not self.capabilities <= _ACTIONS:
            raise ConfigError("Invalid capability profile")
        self.path = path
        self.scope = (provider, environment, account)
        with self._tx(True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1), scope TEXT NOT NULL, caps TEXT NOT NULL, watermark INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS configs (id TEXT PRIMARY KEY, mode TEXT NOT NULL, current INTEGER NOT NULL, state TEXT NOT NULL, revision INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS versions (id TEXT NOT NULL, version INTEGER NOT NULL, spec TEXT NOT NULL, PRIMARY KEY(id, version))")
            db.execute("CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY, id TEXT NOT NULL, verb TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL, at INTEGER NOT NULL)")
            bound = (json.dumps(self.scope), json.dumps(sorted(self.capabilities)))
            db.execute("INSERT OR IGNORE INTO binding VALUES(1,?,?,0)", bound)
            if db.execute("SELECT scope,caps FROM binding").fetchone() != bound:
                raise ConfigError("Configuration store scope mismatch")

    @contextmanager
    def _tx(self, write=False):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()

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
    def _audit(db, ref, verb, version, state, at):
        integer(at)
        if at < db.execute("SELECT watermark FROM binding").fetchone()[0]:
            raise ConfigError("Clock moved backwards")
        db.execute("UPDATE binding SET watermark=?", (at,))
        db.execute("INSERT INTO audit(id,verb,version,state,at) VALUES (?,?,?,?,?)",
                   (ref, verb, version, state, at))

    def get(self, ref, version=None):
        with self._tx() as db:
            return self._get(db, ref, version)

    def compare(self, ref, left, right):
        with self._tx() as db:
            a = self._get(db, ref, integer(left, 1))["spec"]
            b = self._get(db, ref, integer(right, 1))["spec"]
            return {k: {"before": a[k], "after": b[k]} for k in sorted(a) if a[k] != b[k]}

    def history(self, ref):
        with self._tx() as db:
            self._get(db, ref)
            return db.execute("SELECT seq,verb,version,state,at FROM audit WHERE id=? ORDER BY seq", (ref,)).fetchall()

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
            self._audit(db, ref, verb, 1, "draft", at)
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
            self._audit(db, ref, verb, version, state, at)
            return self._get(db, ref)
