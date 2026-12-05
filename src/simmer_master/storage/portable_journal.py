"""Portable, inert journal image. Import never confers write or provider authority."""
from contextlib import closing
from hashlib import sha256
from hmac import compare_digest
from importlib.resources import files
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .checkpoint import publish_verified
from .journal import DB, HEX, RECORD, SCOPE, RESTORED_INSPECTION, Journal, JournalDenied, match, private_dir, verify_state

FORMAT = "simmer-journal-inspection-v1"
MAX_BYTES = 64 * 1024 * 1024
MAX_OPERATIONS = 100_000
STATES = {("PREPARED",), ("PREPARED","AMBIGUOUS"),
          ("PREPARED","AMBIGUOUS","CONFIRMED"), ("PREPARED","AMBIGUOUS","REJECTED")}


def _encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _scope(scope):
    return sha256(("sim/local/v1:" + match(SCOPE,scope)).encode("ascii")).hexdigest()


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise JournalDenied("Repeated portable journal field")
    return result


def _validate(image, scope):
    if (type(image) is not dict or set(image)!={"format","scope","operations","events"}
            or image["format"]!=FORMAT or image["scope"]!=scope):
        raise JournalDenied("Portable journal format or scope mismatch")
    ops, events = image["operations"], image["events"]
    if (type(ops) is not list or type(events) is not list or len(ops)>MAX_OPERATIONS
            or len(events)>3*len(ops)):
        raise JournalDenied("Portable journal capacity exceeded")
    by_op, seen = {}, set()
    for row in ops:
        if type(row) is not list or len(row)!=4:
            raise JournalDenied("Invalid portable operation")
        op, scoped, req, intent = row
        match(RECORD,op)
        match(HEX,req)
        match(HEX,intent)
        if scoped!=scope or op in by_op or req in seen:
            raise JournalDenied("Portable journal identity conflict")
        by_op[op]=(intent,[])
        seen.add(req)
    for row in events:
        if type(row) is not list or len(row)!=4:
            raise JournalDenied("Invalid portable checkpoint")
        op, seq, state, evidence = row
        match(RECORD,op)
        match(HEX,evidence)
        if op not in by_op or type(seq) is not int or type(state) is not str:
            raise JournalDenied("Checkpoint does not belong to an operation")
        intent, ordered = by_op[op]
        if seq != len(ordered) or seq not in {0,1,2} or seq<2 and evidence!=intent:
            raise JournalDenied("Invalid portable checkpoint sequence")
        ordered.append(state)
    for op, (_, chain) in by_op.items():
        if tuple(chain) not in STATES or op.startswith("review_") and len(chain)!=1:
            raise JournalDenied("Invalid portable journal state")
    if ops!=sorted(ops) or events!=sorted(events):
        raise JournalDenied("Noncanonical portable journal ordering")


def capture_sqlite(journal: Journal):
    """Read one consistent DB view. Not a cross-store cutover or writer fence."""
    if type(journal) is not Journal:
        raise JournalDenied("Expected the supported local journal")
    with journal.connect(write=False) as con:
        con.execute("BEGIN")
        verify_state(con)
        ops=[list(x) for x in con.execute("SELECT id,scope,request_hash,intent_hash FROM operations ORDER BY id LIMIT ?",
                                         (MAX_OPERATIONS+1,))]
        if len(ops)>MAX_OPERATIONS:
            raise JournalDenied("Portable journal operation limit exceeded")
        events=[list(x) for x in con.execute("SELECT id,seq,state,evidence_hash FROM operation_events ORDER BY id,seq LIMIT ?",
                                            (3*MAX_OPERATIONS+1,))]
    image={"format":FORMAT,"scope":journal.scope,"operations":ops,"events":events}
    _validate(image,journal.scope)
    raw=_encode(image)
    if len(raw)>MAX_BYTES:
        raise JournalDenied("Portable journal byte limit exceeded")
    return raw,sha256(raw).hexdigest()


def checked_image(raw, checksum, scope):
    """A trusted digest is required; checksum alone proves neither freshness nor custody."""
    match(HEX,checksum)
    digest_scope=_scope(scope)
    if type(raw) is not bytes or len(raw)>MAX_BYTES or not compare_digest(sha256(raw).hexdigest(),checksum):
        raise JournalDenied("Portable journal checksum or size mismatch")
    try:
        image=json.loads(raw.decode("ascii"),object_pairs_hook=_unique_pairs)
        _validate(image,digest_scope)
        if _encode(image)!=raw:
            raise JournalDenied("Noncanonical portable journal bytes")
    except (UnicodeError, RecursionError, ValueError, TypeError) as err:
        if isinstance(err,JournalDenied):
            raise
        raise JournalDenied("Invalid portable journal encoding") from None
    return image


def restore_sqlite_inspection(raw, checksum, directory: Path, scope):
    """Atomically publish a verified inspection-only reconstruction into a fresh dir."""
    image=checked_image(raw,checksum,scope)
    dst=private_dir(directory)
    if any(dst.iterdir()):
        raise JournalDenied("Portable restore requires a fresh empty directory")
    temp=dst/(uuid4().hex+".tmp")
    temp.touch(mode=0o600,exist_ok=False)
    try:
        schema=files("simmer_master.storage").joinpath("migrations/v1.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(temp.as_uri()+"?mode=rw",uri=True)) as con:
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA synchronous=FULL")
            con.executescript(schema)
            with con:
                con.execute("BEGIN IMMEDIATE")
                con.executemany("INSERT INTO operations VALUES(?,?,?,?)",image["operations"])
                con.executemany("INSERT INTO operation_events VALUES(?,?,?,?)",image["events"])
                con.execute(f"PRAGMA application_id={RESTORED_INSPECTION}")
                verify_state(con)
        publish_verified(temp,dst/DB)
        return Journal(dst,scope)
    finally:
        temp.unlink(missing_ok=True)
