"""Durable local bindings for a single shared managed SIM ledger per tenant.

Only construct from trusted operator configuration. Not reachable from the
MCP gateway. A binding is not a provider registration or a funds reservation.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import sqlite3

from simmer_master.storage.journal import private_dir, verify_files
from .profiles import ManagedSIMProfile, WalletProfileError, local_ref

_DB = "managed-wallet-registry.sqlite3"
_SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE tenant(
  ref TEXT PRIMARY KEY NOT NULL,
  ledger TEXT NOT NULL UNIQUE,
  plan TEXT NOT NULL CHECK(plan IN ('free','pro','elite'))
);
CREATE TABLE binding(
  tenant TEXT NOT NULL REFERENCES tenant(ref),
  agent TEXT NOT NULL,
  request TEXT NOT NULL,
  PRIMARY KEY(tenant,agent), UNIQUE(tenant,request)
);
PRAGMA user_version=1;
COMMIT;
"""


@dataclass(frozen=True)
class LocalBinding:
    agent_ref: str
    ledger_ref: str


class ManagedWalletRegistry:
    def __init__(self, directory, profile, *, create=False):
        if type(profile) is not ManagedSIMProfile or type(create) is not bool:
            raise WalletProfileError("Trusted managed SIM profile required")
        self._profile = profile
        self._root = private_dir(directory)
        self._db = self._root / _DB
        verify_files(self._root, _DB)
        if create:
            self._db.touch(mode=0o600, exist_ok=False)
            with self._connect() as conn:
                conn.executescript(_SCHEMA)
                conn.execute("PRAGMA journal_mode=WAL")
        with self._connect(read_only=True) as conn:
            if (conn.execute("PRAGMA user_version").fetchone() != (1,) or
                    conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or
                    conn.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise WalletProfileError("Invalid local wallet registry")

    @property
    def profile(self):
        return self._profile

    @contextmanager
    def _connect(self, *, read_only=False):
        verify_files(self._root, _DB)
        mode = "ro" if read_only else "rw"
        try:
            conn = sqlite3.connect(f"{self._db.as_uri()}?mode={mode}", uri=True, timeout=3)
            try:
                conn.execute("PRAGMA trusted_schema=OFF")
                conn.execute("PRAGMA foreign_keys=ON")
                if not read_only:
                    conn.execute("PRAGMA synchronous=FULL")
                with conn:
                    yield conn
            finally:
                conn.close()
        except sqlite3.Error:
            raise WalletProfileError("Local wallet registry unavailable or conflicting") from None

    def _check_tenant(self, conn):
        p = self._profile
        row = conn.execute("SELECT ledger,plan FROM tenant WHERE ref=?", (p.tenant_ref,)).fetchone()
        if row is not None and row != (p.ledger_ref, p.plan_target):
            raise WalletProfileError("Configured profile conflicts with existing tenant")
        return row is not None

    def _roster(self, conn):
        p = self._profile
        rows = conn.execute("SELECT agent FROM binding WHERE tenant=? ORDER BY agent LIMIT 21",
                            (p.tenant_ref,)).fetchall()
        if len(rows) > 20 or any(agent not in p.agents for (agent,) in rows):
            raise WalletProfileError("Stored bindings do not match the authorized roster")
        return rows

    def bind(self, agent_ref, *, request_ref):
        p = self._profile
        p.require_agent(agent_ref)
        local_ref("request_ref", request_ref)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not self._check_tenant(conn):
                conn.execute("INSERT INTO tenant VALUES(?,?,?)",
                             (p.tenant_ref, p.ledger_ref, p.plan_target))
            self._roster(conn)
            row = conn.execute("SELECT request FROM binding WHERE tenant=? AND agent=?",
                               (p.tenant_ref, agent_ref)).fetchone()
            if row is not None and row != (request_ref,):
                raise WalletProfileError("Binding requires its original request reference")
            if row is None:
                conn.execute("INSERT INTO binding VALUES(?,?,?)",
                             (p.tenant_ref, agent_ref, request_ref))
        return LocalBinding(agent_ref, p.ledger_ref)

    def list_local(self):
        p = self._profile
        with self._connect(read_only=True) as conn:
            conn.execute("BEGIN")
            if not self._check_tenant(conn):
                return ()
            return tuple(LocalBinding(agent, p.ledger_ref) for (agent,) in self._roster(conn))
