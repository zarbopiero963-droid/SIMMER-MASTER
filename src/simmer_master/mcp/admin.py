"""Private operator authorization ledger; never a provider or LIVE authority."""
from contextlib import contextmanager, closing, ExitStack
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
RECOVERY_TOOL = "sm_operation_status"
SUPPORTED_TOOLS = frozenset({"sm_admin_dashboard", "sm_admin_ledger_export", "sm_sdk_adapter_status"}) | OPERATIONAL_TOOLS | {RECOVERY_TOOL}
SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
 id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
 payload TEXT NOT NULL, deadline INTEGER NOT NULL, used INTEGER
);
CREATE TABLE IF NOT EXISTS grants (
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, expires INTEGER NOT NULL, revoked INTEGER
);
CREATE TABLE IF NOT EXISTS pending_revokes (
 grant_id TEXT PRIMARY KEY, proposal TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revoke_approvals (
 proposal TEXT PRIMARY KEY, scope TEXT NOT NULL, peers TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempt_refs (
 audit_seq INTEGER PRIMARY KEY, operation TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claimed_attempts (audit_seq INTEGER PRIMARY KEY);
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
                    or (scope["tool"] == RECOVERY_TOOL and (scope["mode"], scope["venue"]) != ("READ_ONLY", "sim"))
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
            db.execute("BEGIN")
            row = db.execute("SELECT actor,action,payload,deadline,used FROM proposals WHERE id=?",
                             (identifier(request_id),)).fetchone()
            pending = db.execute("SELECT 1 FROM pending_revokes WHERE proposal=?", (request_id,)).fetchone()
            now = self._now()
            if not row or row[4] is not None or (row[3] <= now and not pending):
                raise AdminDenied("Confirmation missing, expired or already used")
            payload = json.loads(row[2])
            if row[1] == "issue":
                details = {"scope": json.loads(payload[0]), "expires": payload[1]}
            else:
                details = {"grant_id": payload, "state": "MISSING", "affected_grants": []}
                grant = db.execute("SELECT scope,expires,revoked FROM grants WHERE id=?", (payload,)).fetchone()
                if grant is not None:
                    canonical, expires, revoked = grant
                    scope = json.loads(canonical)
                    # Use one read snapshot for the target, sibling and pending state.
                    selector, arg = ("scope", canonical) if scope["tool"] in OPERATIONAL_TOOLS else ("id", payload)
                    peers = db.execute(
                        f"SELECT id,expires,EXISTS(SELECT 1 FROM pending_revokes WHERE grant_id=grants.id) "
                        f"FROM grants WHERE {selector}=? AND revoked IS NULL ORDER BY id", (arg,)).fetchall()
                    scope_pending = any(waiting for _, _, waiting in peers)
                    ambiguous = sum(expiry > now for _, expiry, _ in peers) > 1

                    def status(expiry):
                        if scope_pending:
                            return "PENDING"
                        if expiry <= now:
                            return "EXPIRED"
                        return "AMBIGUOUS" if ambiguous else "ACTIVE"

                    row_pending = any(waiting for peer_id, _, waiting in peers if peer_id == payload)
                    row_state = ("REVOKED" if revoked is not None else "PENDING" if row_pending
                                 else "EXPIRED" if expires <= now else "ACTIVE")
                    details.update(scope=scope, expires=expires, row_state=row_state,
                                   state="REVOKED" if revoked is not None else status(expires))
                    if revoked is None:
                        if len(peers) > 1 and scope["tool"] in OPERATIONAL_TOOLS:
                            details["admission_note"] = (
                                "Eligibility is not admission; an equivalent in-flight attempt can block admission."
                            )
                        details["affected_grants"] = [
                            {"grant_id": peer_id, "expires": expiry, "state": status(expiry)}
                            for peer_id, expiry, _ in peers
                        ]
        return {"requested_by": row[0], "action": row[1], **details}

    @contextmanager
    def _effect_lock(self, grant_id):
        # Linux VPS only. A nonblocking loss denies; it never waits on the event loop.
        try:
            import fcntl
        except ImportError as exc:
            raise AdminDenied("Operational lock unsupported") from exc
        path = self.path.with_name(self.path.name + "." + identifier(grant_id) + ".lock")
        fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                    or st.st_mode & 0o077 or st.st_nlink != 1):
                raise AdminDenied("Invalid operational lock")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True
        finally:
            os.close(fd)

    def confirm(self, principal, request_id, *, displayed_peers=None):
        self._require(principal, {"owner"})
        with self._transaction() as db:
            now = self._now()
            row = db.execute("SELECT action,payload,deadline,used FROM proposals WHERE id=?",
                             (identifier(request_id),)).fetchone()
            pending = db.execute("SELECT grant_id FROM pending_revokes WHERE proposal=?", (request_id,)).fetchone()
            if not row or row[3] is not None or (row[2] <= now and not pending):
                raise AdminDenied("Confirmation missing, expired or already used")
            action, payload = row[0], json.loads(row[1])
            if action == "issue":
                scope, expires = payload
                if expires <= now:
                    raise AdminDenied("Grant would already be expired")
                if json.loads(scope)["tool"] in OPERATIONAL_TOOLS:
                    existing = db.execute(
                        "SELECT id,expires,EXISTS(SELECT 1 FROM pending_revokes WHERE grant_id=grants.id) "
                        "FROM grants WHERE scope=? AND revoked IS NULL", (scope,)).fetchall()
                    for prior_id, prior_expiry, prior_pending in existing:
                        if prior_expiry > now or prior_pending:
                            raise AdminDenied("An operational grant already exists or is pending revocation")
                        with self._effect_lock(prior_id) as drained:
                            if not drained:
                                raise AdminDenied("An expired grant still has an in-flight attempt")
                grant_id = request_id
                db.execute("INSERT INTO grants VALUES (?,?,?,NULL)", (grant_id, scope, expires))
            elif action == "revoke":
                grant_id = payload
                bound = db.execute("SELECT scope FROM grants WHERE id=? AND revoked IS NULL", (grant_id,)).fetchone()
                if bound is None:
                    raise AdminDenied("Grant missing or already revoked")
                peers = ([row[0] for row in db.execute(
                    "SELECT id FROM grants WHERE scope=? AND revoked IS NULL ORDER BY id", (bound[0],))]
                    if json.loads(bound[0])["tool"] in OPERATIONAL_TOOLS else [grant_id])
                existing = db.execute(
                    "SELECT proposal FROM pending_revokes WHERE grant_id=?", (grant_id,)
                ).fetchone()
                if existing and existing[0] != request_id:
                    raise AdminDenied("Use the existing pending confirmation")
                if existing is None and any(db.execute(
                        "SELECT 1 FROM pending_revokes WHERE grant_id=?", (peer,)
                ).fetchone() for peer in peers):
                    raise AdminDenied("Use the existing pending confirmation for this scope")
                approval = db.execute(
                    "SELECT scope,peers FROM revoke_approvals WHERE proposal=?", (request_id,)
                ).fetchone()
                snapshot = (bound[0], json.dumps(peers))
                if approval is None:
                    # First acceptance (also for legacy pending without an approval snapshot).
                    if type(displayed_peers) is not tuple or displayed_peers != tuple(peers):
                        raise AdminDenied("Revocation impact changed or not displayed; review a fresh preview")
                    db.execute("INSERT INTO revoke_approvals VALUES (?,?,?)", (request_id, *snapshot))
                elif approval != snapshot:
                    raise AdminDenied("Accepted pending revocation does not match the current scope")
                if db.execute("INSERT OR IGNORE INTO pending_revokes VALUES (?,?)", (grant_id, request_id)).rowcount:
                    self._audit(db, principal, "revoke_pending", grant_id)
                with ExitStack() as fence:
                    for peer in peers:
                        if not fence.enter_context(self._effect_lock(peer)):
                            return {"state": "PENDING", "grant_id": grant_id}
                    now = self._now()
                    for peer in peers:
                        db.execute("UPDATE grants SET revoked=? WHERE id=?", (now, peer))
                        db.execute("DELETE FROM pending_revokes WHERE grant_id=?", (peer,))
                        if peer != grant_id:
                            self._audit(db, principal, "revoke_equivalent", peer)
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
        if scope["tool"] in OPERATIONAL_TOOLS:
            with closing(sqlite3.connect(self.path, timeout=5)) as db:
                return self._operational_grant(db, canonical) is not None
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return db.execute(
                "SELECT 1 FROM grants WHERE scope=? AND expires>? AND revoked IS NULL AND id NOT IN (SELECT grant_id FROM pending_revokes) LIMIT 1",
                (canonical, self._now())).fetchone() is not None

    def _operational_grant(self, db, canonical):
        rows = db.execute(
            "SELECT id,expires,EXISTS(SELECT 1 FROM pending_revokes WHERE grant_id=grants.id) "
            "FROM grants WHERE scope=? AND revoked IS NULL", (canonical,)).fetchall()
        now = self._now()
        active = [grant for grant, expiry, _ in rows if expiry > now]
        if len(active) != 1 or any(pending for _, _, pending in rows):
            return None
        return active[0]

    def pin(self, principal, scope):
        self._require(principal, {"operator"})
        canonical = exact_scope(scope)
        if scope["client"] != principal.client:
            raise AdminDenied("Client does not own scope")
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            grant = self._operational_grant(db, canonical)
        if grant is None:
            raise AdminDenied("Grant unavailable")
        return grant

    @contextmanager
    def admit(self, principal, scope, grant_id, effect, *, operation=None):
        self._require(principal, {"operator"})
        canonical = exact_scope(scope)
        if scope["client"] != principal.client:
            raise AdminDenied("Client does not own scope")
        with self._effect_lock(grant_id) as locked:
            if not locked:
                raise AdminDenied("Grant already in flight or pending revocation")
            with self._transaction() as db:
                if self._operational_grant(db, canonical) != grant_id:
                    raise AdminDenied("Grant unavailable at admission")
                # A database written by the previous version may still have
                # an expired equivalent grant with an admitted attempt.
                for (prior_id,) in db.execute(
                    "SELECT id FROM grants WHERE scope=? AND revoked IS NULL AND id<>?",
                    (canonical, grant_id),
                ).fetchall():
                    with self._effect_lock(prior_id) as drained:
                        if not drained:
                            raise AdminDenied("Equivalent grant still has an in-flight attempt")
                seq = db.execute("INSERT INTO audit (at,actor,action,object_id) VALUES (?,?,?,?)",
                                 (self._now(), principal.client, "admit", grant_id)).lastrowid
                if operation is not None:
                    db.execute("INSERT INTO attempt_refs VALUES (?,?)", (seq, identifier(operation)))
            # The Journal may fail or lose the claim race. Only its normal
            # return allows a second durable marker, before entering HTTP.
            effect()
            if operation is not None:
                with self._transaction() as db:
                    db.execute("INSERT INTO claimed_attempts VALUES (?)", (seq,))
            yield

    def audit(self, principal):
        self._require(principal, {"owner", "auditor"})
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return [{"sequence": seq, "at": at, "client": actor, "action": action, "id": object_id,
                     **({"operation": op, "claim_recorded": claim is not None} if op is not None else {})}
                    for seq, at, actor, action, object_id, op, claim in db.execute(
                        "SELECT seq,at,actor,action,object_id,operation,claimed_attempts.audit_seq FROM audit "
                        "LEFT JOIN attempt_refs ON seq=attempt_refs.audit_seq LEFT JOIN claimed_attempts ON seq=claimed_attempts.audit_seq ORDER BY seq DESC LIMIT 100")]

    def recovery_allowed(self, principal, scope, operation):
        self._require(principal, {"operator"})
        read_scope = exact_scope(dict(scope, mode="READ_ONLY", tool=RECOVERY_TOOL))
        if scope["client"] != principal.client:
            return False
        write_scopes = tuple(exact_scope(dict(scope, tool=t)) for t in sorted(OPERATIONAL_TOOLS))
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            return db.execute(
                "SELECT 1 FROM attempt_refs JOIN claimed_attempts USING (audit_seq) JOIN audit ON attempt_refs.audit_seq=seq JOIN grants ON grants.id=object_id "
                "WHERE operation=? AND scope IN (?,?) AND actor=? AND EXISTS ("
                "SELECT 1 FROM grants r WHERE r.scope=? AND r.expires>? AND r.revoked IS NULL "
                "AND r.id NOT IN (SELECT grant_id FROM pending_revokes)) LIMIT 1",
                (identifier(operation), *write_scopes, principal.client, read_scope, self._now())).fetchone() is not None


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
        if account != agent:
            raise AdminDenied("Local SIM account namespace must match the verified agent pin")
        self.store, self.principal = store, principal
        self.scope = dict(account=account, agent=agent, strategy=strategy, venue="sim",
                          mode="SIM", client=principal.client)
        exact_scope(dict(self.scope, tool="sm_sim_order"))

    def pin(self, tool):
        if tool not in OPERATIONAL_TOOLS:
            raise AdminDenied("Tool not governed in this profile")
        scope = dict(self.scope, tool=tool)
        grant_id = self.store.pin(self.principal, scope)
        def authorize(effect, operation=None):
            return self.store.admit(self.principal, scope, grant_id, effect, operation=operation)
        return authorize

    def recovery_allowed(self, operation):
        return self.store.recovery_allowed(self.principal, self.scope, operation)

    def allows(self, tool):
        try:
            if tool == RECOVERY_TOOL:
                return self.store.authorized(self.principal, dict(self.scope, mode="READ_ONLY", tool=tool))
            self.pin(tool)
            return True
        except (AdminDenied, OSError, sqlite3.Error):
            return False
