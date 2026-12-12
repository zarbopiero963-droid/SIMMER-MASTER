"""Durable review inbox. No wallet mutation, scheduler callback or retry path."""
from contextlib import contextmanager
import re
import sqlite3

from simmer_master.storage.journal import private_dir, verify_files
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError
from .receipts import classify_receipt, position_ref, SettlementReceipt, RECEIPT

DB = "settlement-review.sqlite3"
STATES = ("RESOLVED", "VOID", "AMBIGUOUS")
SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE tenant(
  ref TEXT PRIMARY KEY NOT NULL,
  ledger TEXT NOT NULL UNIQUE
);
CREATE TABLE receipt(
  tenant TEXT NOT NULL REFERENCES tenant(ref),
  position TEXT NOT NULL,
  agent TEXT NOT NULL,
  seq INTEGER NOT NULL CHECK(seq IN (1,2)),
  receipt TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('RESOLVED','VOID','AMBIGUOUS')),
  digest TEXT NOT NULL,
  PRIMARY KEY(tenant,position,seq),
  UNIQUE(tenant,receipt)
);
PRAGMA user_version=1;
COMMIT;
"""


class SettlementReviewLog:
    def __init__(self, directory, profile, *, create=False):
        if type(profile) is not ManagedSIMProfile or type(create) is not bool:
            raise WalletProfileError("Trusted managed SIM profile required")
        self.profile = profile
        self.root = private_dir(directory)
        self.path = self.root / DB
        verify_files(self.root, DB)
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self._connect() as conn:
                conn.executescript(SCHEMA)
                conn.execute("PRAGMA journal_mode=WAL")
        with self._connect(read_only=True) as conn:
            if (conn.execute("PRAGMA user_version").fetchone() != (1,) or
                    conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or
                    conn.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise WalletProfileError("Invalid local settlement store")

    @contextmanager
    def _connect(self, *, read_only=False):
        verify_files(self.root, DB)
        mode = "ro" if read_only else "rw"
        try:
            conn = sqlite3.connect(self.path.as_uri() + f"?mode={mode}", uri=True, timeout=3)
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
            raise WalletProfileError("Local settlement store refused the operation") from None

    def _tenant(self, conn):
        p = self.profile
        row = conn.execute("SELECT ledger FROM tenant WHERE ref=?", (p.tenant_ref,)).fetchone()
        if row is not None and row != (p.ledger_ref,):
            raise WalletProfileError("Local settlement ledger conflict")
        return row is not None

    def _rows(self, conn, agent, position):
        rows = conn.execute("""SELECT agent,seq,receipt,state,digest FROM receipt
                               WHERE tenant=? AND position=? ORDER BY seq LIMIT 3""",
                            (self.profile.tenant_ref, position)).fetchall()
        if (len(rows)>2 or any(owner!=agent or seq!=i+1 or type(receipt) is not str or not RECEIPT.fullmatch(receipt)
                               or state not in STATES or type(digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", digest)
                               for i,(owner,seq,receipt,state,digest) in enumerate(rows))
                or (len(rows)==2 and (rows[0][3]!="AMBIGUOUS" or rows[1][3]=="AMBIGUOUS"))):
            raise WalletProfileError("Local settlement history invalid or out of scope")
        return tuple(SettlementReceipt(position,receipt,state,digest) for _,_,receipt,state,digest in rows)

    def history(self, agent, position):
        self.profile.require_agent(agent)
        position_ref(position)
        with self._connect(read_only=True) as conn:
            conn.execute("BEGIN")
            if not self._tenant(conn):
                return ()
            return self._rows(conn, agent, position)

    def record_fixture(self, agent, evidence, *, pending_sha256=None):
        """Advance an ambiguous observation only with its exact scoped anchor."""
        if pending_sha256 is not None and (type(pending_sha256) is not str
                or not re.fullmatch(r"[a-f0-9]{64}", pending_sha256)):
            raise WalletProfileError("Invalid local settlement anchor")
        receipt = classify_receipt(self.profile, agent, evidence)
        p = self.profile
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not self._tenant(conn):
                conn.execute("INSERT INTO tenant VALUES(?,?)", (p.tenant_ref, p.ledger_ref))
            rows = self._rows(conn, agent, receipt.position_ref)
            pending = rows[0] if rows and rows[0].state == "AMBIGUOUS" else None
            if pending_sha256 is not None and (
                    pending is None or pending.evidence_sha256 != pending_sha256
                    or receipt.state == "AMBIGUOUS"):
                raise WalletProfileError("Local settlement anchor not in scope")
            if receipt in rows:
                # A reread never rewrites existing history, even after restart.
                return rows[-1]
            if rows and (rows[-1].state != "AMBIGUOUS" or receipt.state == "AMBIGUOUS"):
                raise WalletProfileError("Local settlement conflict or attempted repeat")
            if pending is not None and pending_sha256 is None:
                raise WalletProfileError("Paired local settlement requires the pending anchor")
            conn.execute("INSERT INTO receipt VALUES(?,?,?,?,?,?,?)",
                         (p.tenant_ref, receipt.position_ref, agent, len(rows)+1,
                          receipt.receipt_ref, receipt.state, receipt.evidence_sha256))
            return receipt
