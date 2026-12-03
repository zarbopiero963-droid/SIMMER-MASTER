"""Offline-only PR05 durability experiment; no transport, MCP tool or dispatcher."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

TOKEN = re.compile(r"fixture-[a-z0-9][a-z0-9-]{0,62}\Z")
DECIMAL = re.compile(r"(?:[1-9][0-9]{0,8}(?:\.[0-9]{1,6})?|0\.[0-9]{1,6})\Z")
ACTIONS = ("buy", "sell")
FIELDS = frozenset({"tenant", "account", "target", "action", "side", "currency", "quantity"})
CHECKPOINTS = ("intent-persisted", "uncertainty-persisted", "receipt-persisted")


class Denied(ValueError):
    """Fixed-message safety rejection."""


def token(value):
    if type(value) is not str or not TOKEN.fullmatch(value):
        raise Denied("fixture reference required")
    return value


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def validate_intent(model):
    if type(model) is not dict or set(model) != FIELDS:
        raise Denied("closed fixture intent")
    for field in ("tenant", "account", "target"):
        token(model[field])
    if model["currency"] != "SIM" or model["action"] not in ACTIONS or model["side"] not in ("yes", "no"):
        raise Denied("invalid fixture intent")
    qty = model["quantity"]
    if type(qty) is not str or not DECIMAL.fullmatch(qty) or not any(c in "123456789" for c in qty):
        raise Denied("positive bounded decimal required")
    normalized = qty.rstrip("0").rstrip(".") if "." in qty else qty
    return dict(model, quantity=normalized)


class Journal:
    def __init__(self, directory):
        # The CLI consumes only a precreated, private fixture directory
        # under the host's configured temporary root.
        path = Path(directory).absolute()
        if path.is_symlink() or path.parent.resolve() != Path(tempfile.gettempdir()).resolve():
            raise Denied("private temporary fixture directory required")
        p = path.stat()
        if (not path.name.startswith("simmer-pr05-fixture-") or not path.is_dir()
                or p.st_uid != os.getuid() or p.st_mode & 0o077):
            raise Denied("private temporary fixture directory required")
        db = path/"journal.sqlite3"
        for name in (db, path/"journal.sqlite3-wal", path/"journal.sqlite3-shm", path/"journal.sqlite3-journal"):
            if name.is_symlink() or name.exists() and (not name.is_file() or name.stat().st_nlink != 1):
                raise Denied("invalid fixture journal file")
        self.conn = sqlite3.connect(db, timeout=5)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS intents(
            tenant TEXT NOT NULL, account TEXT NOT NULL, request_key TEXT NOT NULL,
            digest TEXT NOT NULL, canonical_intent TEXT NOT NULL,
            PRIMARY KEY(tenant,account,request_key));
        CREATE TABLE IF NOT EXISTS checkpoints(
            tenant TEXT NOT NULL, account TEXT NOT NULL, request_key TEXT NOT NULL,
            step INTEGER NOT NULL CHECK(step BETWEEN 0 AND 2),
            evidence TEXT NOT NULL,
            PRIMARY KEY(tenant,account,request_key,step),
            FOREIGN KEY(tenant,account,request_key) REFERENCES intents(tenant,account,request_key));
        """)
        self.conn.execute("PRAGMA foreign_keys=ON")

    def close(self):
        self.conn.close()

    def prepare(self, request_key, model):
        model = validate_intent(model)
        ident = (model["tenant"], model["account"], token(request_key))
        raw = canonical(model)
        hash_value = "sha256:"+hashlib.sha256(raw).hexdigest()
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            row = self.conn.execute(
                "SELECT digest FROM intents WHERE tenant=? AND account=? AND request_key=?", ident).fetchone()
            if row:
                if row["digest"] != hash_value:
                    raise Denied("idempotency key names a different intent")
            else:
                self.conn.execute("INSERT INTO intents VALUES(?,?,?,?,?)", (*ident,hash_value,raw.decode()))
                self.conn.execute("INSERT INTO checkpoints VALUES(?,?,?,?,?)", (*ident,0,hash_value))
        return self.inspect(*ident)

    def advance_fixture_checkpoint(self, tenant, account, request_key, step, evidence):
        ident = tuple(map(token,(tenant,account,request_key)))
        if step not in (1,2):
            raise Denied("invalid checkpoint")
        token(evidence)
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            rows = self.conn.execute(
                "SELECT step,evidence FROM checkpoints WHERE tenant=? AND account=? AND request_key=? ORDER BY step",
                ident).fetchall()
            self.assert_chain(rows)
            if not rows or step > len(rows):
                raise Denied("missing prior checkpoint")
            if step == len(rows):
                self.conn.execute("INSERT INTO checkpoints VALUES(?,?,?,?,?)", (*ident,step,evidence))
            elif rows[step]["evidence"] != evidence:
                raise Denied("checkpoint evidence conflict")
        return self.inspect(*ident)

    @staticmethod
    def assert_chain(rows):
        if [row["step"] for row in rows] != list(range(len(rows))):
            raise Denied("invalid checkpoint chain")

    def inspect(self, tenant, account, request_key):
        ident = tuple(map(token,(tenant,account,request_key)))
        rows = self.conn.execute(
            "SELECT step,evidence FROM checkpoints WHERE tenant=? AND account=? AND request_key=? ORDER BY step",
            ident).fetchall()
        self.assert_chain(rows)
        if not rows:
            return {"status": "NOT_FOUND", "fixture_only": True, "dispatch": "NOT_AVAILABLE"}
        step = rows[-1]["step"]
        return {"status": ("INTENT_ONLY_OFFLINE", "RECONCILE_READ_ONLY_NO_RETRY",
                           "RETURN_STORED_FIXTURE_RECEIPT")[step],
                "digest": rows[0]["evidence"], "history": list(CHECKPOINTS[:step+1]),
                "receipt": rows[-1]["evidence"] if step == 2 else None,
                "fixture_only": True, "dispatch": "NOT_AVAILABLE"}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("fixture_directory",type=Path)
    cli.add_argument("operation", choices=("crash", "inspect"))
    cli.add_argument("--at", choices=CHECKPOINTS)
    args = cli.parse_args()
    ident = ("fixture-tenant", "fixture-account", "fixture-request-1")
    os.umask(0o077)
    try:
        log=Journal(args.fixture_directory)
        if args.operation == "inspect":
            if args.at is not None:
                raise Denied("inspect has no checkpoint option")
            try:
                print(json.dumps(log.inspect(*ident), sort_keys=True))
            finally:
                log.close()
            return 0
        if args.at is None or log.inspect(*ident)["status"] != "NOT_FOUND":
            raise Denied("crash fixture must start in empty journal")
        log.prepare(ident[-1], dict(tenant=ident[0], account=ident[1],target="fixture-market",
                                   action="buy",side="yes",currency="SIM",quantity="1.25"))
        if args.at == CHECKPOINTS[0]:
            os._exit(83)
        log.advance_fixture_checkpoint(*ident, step=1,evidence="fixture-uncertainty-1")
        if args.at == CHECKPOINTS[1]:
            os._exit(83)
        log.advance_fixture_checkpoint(*ident,step=2,evidence="fixture-receipt-1")
        os._exit(83)
    except (OSError, sqlite3.Error, Denied):
        print(json.dumps({"status":"FIXTURE_REJECTED","fixture_only":True}))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
