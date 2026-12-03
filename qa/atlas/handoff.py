"""PR02 Atlas local handoff plane. This module never executes or fetches a candidate."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

MAX_AGE = 300
MAX_TTL = 3600
LEASE_SECONDS = 180
MAX_MESSAGE = 16384
SUITES = {"pr02-health-stdio": frozenset({"mcp-health"})}
SHA = re.compile(r"[0-9a-f]{40}\Z")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
NONCE = re.compile(r"[A-Za-z0-9_-]{24,96}\Z")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
VERSION = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,79}\Z")
ROLE = {"snapshot": "github-source", "request": "requester", "evidence": "runner"}

class Denied(ValueError):
    """Invalid or stale handoff. Messages are deliberately free of untrusted values."""


def fail(reason):
    raise Denied(reason)


def parse(raw):
    if len(raw) > MAX_MESSAGE:
        fail("message size")
    def unique(items):
        result = {}
        for k, v in items:
            if k in result:
                fail("duplicate field")
            result[k] = v
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: fail("non-finite JSON"),
                          parse_float=lambda _: fail("fractional JSON"))
    except (ValueError, RecursionError, UnicodeError) as exc:
        raise Denied("invalid JSON") from exc


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def exact(obj, *fields):
    if type(obj) is not dict or set(obj) != set(fields):
        fail("fields")


def matched(regex, value):
    if type(value) is not str or not regex.fullmatch(value):
        fail("value")


def integer(value, low=0, high=2**53 - 1):
    if type(value) is not int or not low <= value <= high:
        fail("integer")


def authentication(envelope, keys, now):
    exact(envelope, "version", "kind", "role", "issued_at", "body", "mac")
    if type(envelope["kind"]) is not str or type(envelope["role"]) is not str:
        fail("identity")
    if envelope["version"] != "atlas-pr02-v1" or ROLE.get(envelope["kind"]) != envelope["role"]:
        fail("identity")
    role = envelope["role"]
    integer(envelope["issued_at"])
    if not now - MAX_AGE <= envelope["issued_at"] <= now:
        fail("freshness")
    matched(DIGEST, envelope["mac"])
    key = keys.get(role)
    if type(key) is not bytes or len(key) < 32 or len(set(keys.values())) != len(keys):
        fail("producer configuration")
    payload = {k: v for k, v in envelope.items() if k != "mac"}
    expected = "sha256:" + hmac.new(key, canonical(payload), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, envelope["mac"]):
        fail("signature")
    return envelope["kind"], envelope["body"]


class Queue:
    def __init__(self, path: Path, repository: str, pull_request: int, installation: int, base_ref: str,
                 clock=time.time):
        matched(REPO, repository)
        integer(pull_request, 1)
        integer(installation, 1)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", base_ref):
            fail("base ref")
        self.scope = (repository, pull_request, installation, base_ref)
        self.clock = clock
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = FULL;
        CREATE TABLE IF NOT EXISTS scope (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS current (
          id INTEGER PRIMARY KEY CHECK(id=1), sequence INTEGER NOT NULL, observed INTEGER NOT NULL,
          head TEXT NOT NULL, base TEXT NOT NULL, digest TEXT NOT NULL, merge_sha TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
          nonce TEXT PRIMARY KEY, track TEXT UNIQUE NOT NULL, suite TEXT NOT NULL,
          head TEXT NOT NULL, base TEXT NOT NULL, digest TEXT NOT NULL, merge_sha TEXT NOT NULL,
          expires INTEGER NOT NULL, state TEXT NOT NULL, lease TEXT, deadline INTEGER,
          evidence TEXT, claimed_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS request_nonces (nonce TEXT PRIMARY KEY, track TEXT NOT NULL);
        """)
        with self.transaction():
            data = canonical(self.scope).decode()
            self.db.execute("INSERT OR IGNORE INTO scope VALUES (1,?)", (data,))
            if self.db.execute("SELECT value FROM scope").fetchone()[0] != data:
                fail("database scope")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def now(self):
        return int(self.clock())

    def fields(self, body, *extra):
        exact(body, "repository", "pull_request", "installation", "base_ref", "head_sha",
              "base_sha", "artifact_digest", "merge_sha", *extra)
        integer(body["pull_request"], 1)
        integer(body["installation"], 1)
        if tuple(body[k] for k in ("repository", "pull_request", "installation", "base_ref")) != self.scope:
            fail("scope")
        for key in ("head_sha", "base_sha", "merge_sha"):
            matched(SHA, body[key])
        matched(DIGEST, body["artifact_digest"])
        return tuple(body[k] for k in ("head_sha", "base_sha", "artifact_digest", "merge_sha"))

    def current(self):
        return self.db.execute("SELECT * FROM current WHERE id=1").fetchone()

    @staticmethod
    def target(row):
        return tuple(row[k] for k in ("head", "base", "digest", "merge_sha"))

    def require_current(self, target, now):
        row = self.current()
        if not row or self.target(row) != target or not now - MAX_AGE <= row["observed"] <= now:
            fail("current target not verified")
        return row

    def ingest(self, envelope, keys):
        with self.transaction():
            now = self.now()
            kind, body = authentication(envelope, keys, now)
            if kind == "snapshot":
                return self.snapshot(body, now)
            if kind == "request":
                return self.enqueue(body, now)
            return self.finish(body, now)

    def snapshot(self, body, now):
        target = self.fields(body, "head_repository", "sequence", "observed_at")
        if body["head_repository"] != self.scope[0]:
            fail("fork")
        sequence, observed = body["sequence"], body["observed_at"]
        integer(sequence, 1)
        integer(observed, now - MAX_AGE, now)
        prior = self.current()
        if prior and sequence <= prior["sequence"]:
            if sequence == prior["sequence"] and observed == prior["observed"] and target == self.target(prior):
                return "DUPLICATE"
            fail("snapshot rollback")
        if prior and observed < prior["observed"]:
            fail("snapshot rollback")
        self.db.execute("INSERT OR REPLACE INTO current VALUES (1,?,?,?,?,?,?)", (sequence, observed, *target))
        self.db.execute("""UPDATE jobs SET state='ATLAS_STALE', lease=NULL WHERE
            (head,base,digest,merge_sha) != (?,?,?,?) AND state!='ATLAS_STALE'""", target)
        return "OBSERVED"

    def enqueue(self, body, now):
        target = self.fields(body, "suite", "nonce", "expires")
        suite, nonce, expires = body["suite"], body["nonce"], body["expires"]
        if type(suite) is not str or suite not in SUITES:
            fail("suite")
        matched(NONCE, nonce)
        integer(expires, now+1, now+MAX_TTL)
        self.require_current(target, now)
        track = hashlib.sha256(canonical([*self.scope, *target, suite])).hexdigest()
        prior = self.db.execute("SELECT track FROM request_nonces WHERE nonce=?", (nonce,)).fetchone()
        if prior and prior[0] != track:
            fail("nonce reuse")
        self.db.execute("INSERT OR IGNORE INTO request_nonces VALUES (?,?)", (nonce, track))
        if self.db.execute("SELECT 1 FROM jobs WHERE track=?", (track,)).fetchone():
            return "DUPLICATE"
        self.db.execute("""INSERT INTO jobs(nonce,track,suite,head,base,digest,merge_sha,expires,state)
                      VALUES (?,?,?,?,?,?,?,?,'READY_FOR_ATLAS')""", (nonce, track, suite, *target, expires))
        return "READY_FOR_ATLAS"

    def recover(self, now):
        self.db.execute("""UPDATE jobs SET state='ATLAS_BLOCKED',lease=NULL
            WHERE (state='ATLAS_TESTING' AND (deadline<=? OR expires<=?))
               OR (state='READY_FOR_ATLAS' AND expires<=?)""", (now, now, now))

    def claim(self):
        now = self.now()
        with self.transaction():
            self.recover(now)
            if self.db.execute("SELECT 1 FROM jobs WHERE state='ATLAS_TESTING'").fetchone():
                return None
            row = self.db.execute("SELECT * FROM jobs WHERE state='READY_FOR_ATLAS' ORDER BY rowid LIMIT 1").fetchone()
            if not row:
                return None
            target = self.target(row)
            self.require_current(target, now)
            lease, deadline = secrets.token_urlsafe(32), min(now+LEASE_SECONDS, row["expires"])
            self.db.execute("UPDATE jobs SET state='ATLAS_TESTING', lease=?, deadline=?, claimed_at=? WHERE nonce=?",
                            (lease, deadline, now, row["nonce"]))
            return dict(zip(("repository", "pull_request", "installation", "base_ref", "head_sha",
                             "base_sha", "artifact_digest", "merge_sha", "suite", "nonce", "lease", "deadline"),
                            (*self.scope, *target, row["suite"], row["nonce"], lease, deadline)))

    def finish(self, body, now):
        target = self.fields(body, "suite", "nonce", "lease", "protocol", "client", "client_version",
                             "started_at", "finished_at", "cases")
        for key in ("nonce", "lease"):
            matched(NONCE, body[key])
        matched(VERSION, body["client_version"])
        if body["protocol"] != "2025-11-25" or body["client"] != "OpenClaw":
            fail("client")
        self.require_current(target, now)
        job = self.db.execute("SELECT * FROM jobs WHERE nonce=?", (body["nonce"],)).fetchone()
        if not job or job["state"] != "ATLAS_TESTING" or not hmac.compare_digest(job["lease"], body["lease"]):
            fail("claim")
        if now >= job["deadline"] or self.target(job) != target or job["suite"] != body["suite"]:
            fail("claim target")
        earliest = job["claimed_at"]
        integer(body["started_at"], max(0,earliest), now)
        integer(body["finished_at"], body["started_at"], now)
        cases = body["cases"]
        if type(cases) is not list or not 1 <= len(cases) <= len(SUITES[job["suite"]]):
            fail("cases")
        observed = set()
        outcomes = set()
        for case in cases:
            exact(case, "case_id", "outcome", "discovery_digest", "transcript_digest", "http_status",
                  "duration_ms", "tool", "transport", "source", "mcp")
            if case["case_id"] != "mcp-health" or case["case_id"] in observed:
                fail("case id")
            if case["outcome"] not in ("PASS", "FAIL", "BLOCKED"):
                fail("outcome")
            if case["tool"] != "sm_get_health" or case["transport"] != "stdio":
                fail("invocation")
            matched(DIGEST, case["discovery_digest"])
            matched(DIGEST, case["transcript_digest"])
            integer(case["duration_ms"], 0, LEASE_SECONDS*1000)
            if case["http_status"] is not None:
                integer(case["http_status"], 100, 599)
            if case["source"] not in ("simmer_rest", "local_fixture", "unavailable"):
                fail("case source")
            transcript = case["mcp"]
            exact(transcript, "discovered_tool", "arguments", "request_id", "response_id", "is_error", "up")
            if transcript["discovered_tool"] != "sm_get_health" or transcript["arguments"] != {}:
                fail("transcript scope")
            integer(transcript["request_id"], 1)
            integer(transcript["response_id"], 1)
            if transcript["response_id"] != transcript["request_id"]:
                fail("transcript id")
            if type(transcript["is_error"]) is not bool or type(transcript["up"]) is not bool:
                fail("transcript value")
            hashed = "sha256:" + hashlib.sha256(canonical(transcript)).hexdigest()
            if not hmac.compare_digest(case["transcript_digest"], hashed):
                fail("transcript digest")
            if case["outcome"] == "PASS" and not (
                case["source"] == "simmer_rest" and case["http_status"] == 200 and
                not transcript["is_error"] and transcript["up"]
            ):
                fail("no authentic result")
            observed.add(case["case_id"])
            outcomes.add(case["outcome"])
        if observed != SUITES[job["suite"]]:
            fail("incomplete suite")
        state = "ATLAS_FAIL" if "FAIL" in outcomes else "ATLAS_BLOCKED" if "BLOCKED" in outcomes else "ATLAS_PASS"
        stored = {k:v for k,v in body.items() if k != "lease"}
        self.db.execute("UPDATE jobs SET state=?, lease=NULL, evidence=? WHERE nonce=?",
                        (state, canonical(stored).decode(), job["nonce"]))
        return state

    def state(self):
        now = self.now()
        with self.transaction():
            self.recover(now)
            curr = self.current()
            fresh = bool(curr and now - MAX_AGE <= curr["observed"] <= now)
            return [{"nonce": r["nonce"], "state": r["state"], "head_sha": r["head"],
                     "current_atlas_pass": bool(fresh and r["state"]=="ATLAS_PASS"
                         and r["expires"]>now and self.target(r)==self.target(curr))}
                    for r in self.db.execute("SELECT * FROM jobs ORDER BY rowid")]
