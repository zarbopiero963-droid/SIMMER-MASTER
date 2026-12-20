"""Private operator authorization ledger; never a provider or LIVE authority."""
from contextlib import contextmanager, closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from time import time

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")
DIMENSIONS = ("account", "agent", "strategy", "venue", "mode", "tool", "client")
MODES = frozenset({"SIM", "PAPER", "DEMO", "TORONTO", "OFFLINE", "READ_ONLY", "BACKTEST"})
ROLES = frozenset({"owner", "admin", "auditor", "operator"})
OPERATIONAL_TOOLS = frozenset({"sm_sim_order", "sm_sim_close_position"})
SUPPORTED_TOOLS = frozenset({"sm_admin_dashboard", "sm_admin_ledger_export", "sm_sdk_adapter_status"}) | OPERATIONAL_TOOLS
SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
 id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
 payload TEXT NOT NULL, deadline INTEGER NOT NULL, used INTEGER
);
CREATE TABLE IF NOT EXISTS grants (
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER
);
CREATE TABLE IF NOT EXISTS audit (
 seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, object_id TEXT NOT NULL
);
"""


class AdminDenied(ValueError):
    """The local operator policy denied a capability."""


def identifier(value):
    if type(value) is not str or not NAME.fullmatch(value):
        raise AdminDenied("Invalid opaque identifier")
    return value


@dataclass(frozen=True)
class Principal:
    """Identity injected by a trusted local launcher, never by tool arguments."""
    client: str
    role: str

    def __post_init__(self):
        identifier(self.client)
        if type(self.role) is not str or self.role not in ROLES:
            raise AdminDenied("Unknown role")


def exact_scope(scope):
    if type(scope) is not dict or set(scope) != set(DIMENSIONS):
        raise AdminDenied("Every scope dimension must be explicit")
    if any(type(scope[k]) is not str for k in DIMENSIONS):
        raise AdminDenied("Every dimension must be an identifier")
    if scope["mode"] not in MODES:
        raise AdminDenied("Mode not authorized by this profile")
    return json.dumps({k: identifier(scope[k]) for k in DIMENSIONS}, sort_keys=True)


class AdminStore:
    """Bounded proposals and atomic local approvals, scope checks, and revocations."""
    def __init__(self, path, *, clock=time):
        self.path = Path(path).absolute()
        self.clock = clock
        parent = self.path.parent.stat(follow_symlinks=False)
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o077:
            raise AdminDenied("Use an owner-only database directory")
        fd = os.open(self.path, os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            meta = os.fstat(fd)
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                    or meta.st_mode & 0o077 or meta.st_nlink != 1):
                raise AdminDenied("Use an owner-only regular database")
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _now(self):
        return int(self.clock())

    @staticmethod
    def _require(principal, roles):
        if type(principal) is not Principal or principal.role not in roles:
            raise AdminDenied("Role does not permit this operation")

    def _audit(self, db, principal, action, object_id):
        db.execute("INSERT INTO audit (at,actor,action,object_id) VALUES (?,?,?,?)",
                   (self._now(), principal.client, action, object_id))

    def propose(self, principal, action, *, scope=None, expires=None, grant_id=None):
        self._require(principal, {"owner", "admin"})
        now = self._now()
        if action == "issue" and grant_id is None:
            if type(expires) is not int or not now < expires <= now + 86400:
                raise AdminDenied("An explicit expiry in the next 24 hours is required")
            binding = exact_scope(scope)
            if (scope["tool"] not in SUPPORTED_TOOLS
                    or (scope["tool"] in OPERATIONAL_TOOLS and (scope["mode"], scope["venue"]) != ("SIM", "sim"))
                    or (scope["tool"] == "sm_sdk_adapter_status" and scope["mode"] != "OFFLINE")):
                raise AdminDenied("This tool and mode are not governed by this profile")
            payload = json.dumps([binding, expires])
        elif action == "revoke" and scope is None and expires is None:
            payload = json.dumps(identifier(grant_id))
        else:
            raise AdminDenied("Invalid change")
        request_id = secrets.token_hex(16)
        with self._transaction() as db:
            db.execute("INSERT INTO proposals VALUES (?,?,?,?,?,NULL)",
                       (request_id, principal.client, action, payload, now + 120))
            self._audit(db, principal, "propose_" + action, request_id)
        return request_id

    def confirmation_preview(self, principal, request_id):
        self._require(principal, {"owner"})
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            row = db.execute("SELECT actor,action,payload,deadline,used FROM proposals WHERE id=?",
                             (identifier(request_id),)).fetchone()
        if not row or row[4] is not None or row[3] <= self._now():
            raise AdminDenied("Confirmation missing, expired or already used")
        payload = json.loads(row[2])
        details = ({"scope": json.loads(payload[0]), "expires": payload[1]}
                   if row[1] == "issue" else {"grant_id": payload})
        return {"requested_by": row[0], "action": row[1], **details}

    def confirm(self, principal, request_id):
        self._require(principal, {"owner"})
        now = self._now()
        with self._transaction() as db:
            row = db.execute("SELECT action,payload,deadline,used FROM proposals WHERE id=?",
                             (identifier(request_id),)).fetchone()
            if not row or row[3] is not None or row[2] <= now:
                raise AdminDenied("Confirmation missing, expired or already used")
            action, payload = row[0], json.loads(row[1])
            if action == "issue":
                scope, expires = payload
                if expires <= now:
                    raise AdminDenied("Grant would already be expired")
                grant_id = request_id
                db.execute("INSERT INTO grants VALUES (?,?,?,NULL)", (grant_id, scope, expires))
            elif action == "revoke":
                grant_id = payload
                result = db.execute("UPDATE grants SET revoked=? WHERE id=? AND revoked IS NULL",
                                    (now, grant_id))
                if result.rowcount != 1:
                    raise AdminDenied("Grant missing or already revoked")
            else:
                raise AdminDenied("Unknown pending change")
            db.execute("UPDATE proposals SET used=? WHERE id=?", (now, request_id))
            self._audit(db, principal, action, grant_id)
        return grant_id

    def authorized(self, principal, scope):
        self._require(principal, {"owner", "admin", "auditor", "operator"})
        canonical = exact_scope(scope)
        if scope["client"] != principal.client:
            return False
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return db.execute(
                "SELECT 1 FROM grants WHERE scope=? AND expires>? AND revoked IS NULL LIMIT 1",
                (canonical, self._now())).fetchone() is not None

    def pin(self, principal, scope):
        self._require(principal, {"operator"})
        canonical = exact_scope(scope)
        if scope["client"] != principal.client:
            raise AdminDenied("Client does not own scope")
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            row = db.execute(
                "SELECT id FROM grants WHERE scope=? AND expires>? AND revoked IS NULL ORDER BY rowid DESC LIMIT 1",
                (canonical, self._now())).fetchone()
        if row is None:
            raise AdminDenied("Grant unavailable")
        return row[0]

    def admit(self, principal, scope, grant_id, effect):
        self._require(principal, {"operator"})
        canonical = exact_scope(scope)
        if scope["client"] != principal.client:
            raise AdminDenied("Client does not own scope")
        with self._transaction() as db:
            row = db.execute(
                "SELECT 1 FROM grants WHERE id=? AND scope=? AND expires>? AND revoked IS NULL",
                (grant_id, canonical, self._now())).fetchone()
            if row is None:
                raise AdminDenied("Grant unavailable at admission")
            effect()
            self._audit(db, principal, "admit", grant_id)

    def audit(self, principal):
        self._require(principal, {"owner", "auditor"})
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return [{"sequence": seq, "at": at, "client": actor, "action": action, "id": object_id}
                    for seq, at, actor, action, object_id in db.execute(
                        "SELECT seq,at,actor,action,object_id FROM audit ORDER BY seq DESC LIMIT 100")]


class LegacyDiagnosticsGate:
    """Fixed binding for the existing offline SDK diagnostic, not another transport."""
    tool = "sm_sdk_adapter_status"

    def __init__(self, store, principal, *, account, agent, strategy, venue):
        self._store, self._principal = store, principal
        self._scope = dict(account=account, agent=agent, strategy=strategy, venue=venue,
                           mode="OFFLINE", client=principal.client, tool=self.tool)
        exact_scope(self._scope)

    def allows(self, tool):
        if tool != self.tool:
            return False
        try:
            return self._store.authorized(self._principal, self._scope)
        except (AdminDenied, OSError, sqlite3.Error):
            return False


class OperationalGate:
    """A trusted local launcher binds a single SIM account, agent and strategy."""
    def __init__(self, store, principal, *, account, agent, strategy):
        self.store, self.principal = store, principal
        self.scope = dict(account=account, agent=agent, strategy=strategy, venue="sim",
                          mode="SIM", client=principal.client)
        exact_scope(dict(self.scope, tool="sm_sim_order"))

    def pin(self, tool):
        if tool not in OPERATIONAL_TOOLS:
            raise AdminDenied("Tool not governed in this profile")
        scope = dict(self.scope, tool=tool)
        grant_id = self.store.pin(self.principal, scope)
        def authorize(effect):
            return self.store.admit(self.principal, scope, grant_id, effect)
        return authorize

    def allows(self, tool):
        try:
            self.pin(tool)
            return True
        except (AdminDenied, OSError, sqlite3.Error):
            return False
