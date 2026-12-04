"""Isolated scheduler and journal for deterministic offline replay."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from importlib.resources import files
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from time import time

from ..replay.backtest import replay
from ..replay.tapes import load, parse
from ..rest_reads import ProviderError

IDENT = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")
DB = "offline-replay.sqlite3"
MAX_RECORDS = 50_000
TOOL = "sm_automation_status"


FIXTURES = frozenset({"pr14-synthetic-v1", "pr17-synthetic-v2"})


@dataclass(frozen=True)
class Job:
    interval: int
    dataset_ref: str


def load_replay_fixture(ref):
    if ref == "pr14-synthetic-v1":
        return load(ref)
    if ref == "pr17-synthetic-v2":
        return parse(files("simmer_master.ops").joinpath("synthetic-v2.json").read_bytes())
    raise ValueError("Invalid built-in fixture")


def scalar(value, regex):
    if type(value) is not str or not regex.fullmatch(value):
        raise ValueError("Invalid local identifier or digest")
    return value


def private(path):
    path = Path(path).absolute()
    meta = path.lstat()
    # Windows ownership/ACLs must be provisioned by the operator.
    if (path.is_symlink() or getattr(path, "is_junction", lambda: False)()
            or not stat.S_ISDIR(meta.st_mode) or (os.name != "nt" and meta.st_mode & 0o077)):
        raise ValueError("Use a private state directory")
    return path


def file(path):
    meta = path.lstat()
    if (path.is_symlink() or not stat.S_ISREG(meta.st_mode)
            or (os.name != "nt" and meta.st_mode & 0o077)):
        raise ValueError("Use a private regular state file")


def unique(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("Duplicate manifest key")
        record[key] = value
    return record


def manifest(path):
    with Path(path).open("rb") as f:
        raw = f.read(16385)
    if len(raw) > 16384:
        raise ValueError("Manifest is too large")
    obj = json.loads(raw, object_pairs_hook=unique)
    if (type(obj) is not dict or set(obj) != {"version", "mode", "jobs"}
            or type(obj["version"]) is not int or obj["version"] != 1
            or obj["mode"] != "offline_replay"
            or type(obj["jobs"]) is not list or not 1 <= len(obj["jobs"]) <= 8):
        raise ValueError("Only bounded offline replay manifests are accepted")
    jobs = {}
    for row in obj["jobs"]:
        if type(row) is not dict or set(row) != {"job_id", "interval_sec", "dataset_ref"}:
            raise ValueError("Invalid replay job")
        job = scalar(row["job_id"], IDENT)
        interval = row["interval_sec"]
        if (job in jobs or type(interval) is not int or not 60 <= interval <= 86400
                or type(row["dataset_ref"]) is not str or row["dataset_ref"] not in FIXTURES):
            raise ValueError("Invalid interval, dataset or duplicate job ID")
        jobs[job] = Job(interval,row["dataset_ref"])
    return hashlib.sha256(raw).hexdigest(), jobs


class ReplayWorker:
    def __init__(self, path, *, create=False, recover=False):
        self.root = private(path)
        self.path = self.root / DB
        if create:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with self.connect(write=True, check=False) as db:
                db.executescript("""
                    BEGIN IMMEDIATE;
                    PRAGMA user_version=1;
                    CREATE TABLE state(id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER NOT NULL,
                        plan TEXT, build TEXT, heartbeat INTEGER NOT NULL, watermark INTEGER NOT NULL);
                    INSERT INTO state VALUES(1,1,NULL,NULL,0,0);
                    CREATE TABLE schedule(job TEXT NOT NULL, slot INTEGER NOT NULL, digest TEXT NOT NULL,
                        PRIMARY KEY(job,slot)) WITHOUT ROWID;
                    COMMIT;
                """)
        with self.connect(write=recover) as db:
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Local replay integrity check failed")

    @contextmanager
    def connect(self, *, write=False, check=True):
        file(self.path)
        for suffix in ("-journal", "-wal", "-shm"):
            other = self.root / (DB + suffix)
            if other.exists() or other.is_symlink():
                file(other)
        with closing(sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                                    uri=True, timeout=3)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if write:
                db.execute("PRAGMA synchronous=FULL")
            if check and db.execute("PRAGMA user_version").fetchone() != (1,):
                raise ValueError("Unsupported replay journal schema")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db

    def pause(self):
        with self.connect(write=True) as db:
            db.execute("UPDATE state SET paused=1 WHERE id=1")

    def resume(self, plan, build):
        scalar(plan, SHA)
        scalar(build, SHA)
        with self.connect(write=True) as db:
            paused, prior, origin = db.execute("SELECT paused,plan,build FROM state").fetchone()
            if not paused or (prior not in (None,plan)) or (origin not in (None,build)):
                raise ValueError("Journal must be paused and pinned to this manifest and release")
            db.execute("UPDATE state SET paused=0,plan=?,build=?,heartbeat=0", (plan,build))

    def step(self, plan, jobs, build, now=None):
        now = int(time()) if now is None else now
        if type(now) is not int or not 1 <= now <= 4_102_444_800:
            raise ValueError("Invalid UTC clock")
        with self.connect(write=True) as db:
            paused, saved, origin, _, watermark = db.execute("SELECT paused,plan,build,heartbeat,watermark FROM state").fetchone()
            if (saved, origin) != (plan, build):
                raise ValueError("Manifest or release pin disagrees with durable state")
            if now < watermark:
                db.execute("UPDATE state SET paused=1,heartbeat=? WHERE id=1", (now,))
                return "clock-paused"
            count = 0
            if not paused:
                pending = [(job, now - now % spec.interval, spec.dataset_ref) for job,spec in sorted(jobs.items())
                           if db.execute("SELECT 1 FROM schedule WHERE job=? AND slot=?",
                                         (job,now-now%spec.interval)).fetchone() is None]
                if db.execute("SELECT count(*) FROM schedule").fetchone()[0] + len(pending) > MAX_RECORDS:
                    db.execute("UPDATE state SET paused=1,heartbeat=? WHERE id=1", (now,))
                    return "capacity-paused"
                if pending:
                    observed = {ref:scalar(replay(load_replay_fixture(ref))["report_sha256"], SHA)
                                for ref in sorted({item[2] for item in pending})}
                    db.executemany("INSERT INTO schedule VALUES(?,?,?)",
                                   [(job,slot,observed[ref]) for job,slot,ref in pending])
                    count = len(pending)
            db.execute("UPDATE state SET heartbeat=?,watermark=? WHERE id=1", (now, watermark if paused else now))
            return "paused" if paused else "progress" if count else "idle"

    def status(self, *, job_id=None):
        if job_id is not None and (type(job_id) is not str or not IDENT.fullmatch(job_id)):
            raise ProviderError("VALIDATION_ERROR", "Invalid local job ID")
        try:
            with self.connect() as db:
                db.execute("BEGIN")
                paused, heartbeat = db.execute("SELECT paused,heartbeat FROM state").fetchone()
                query = "SELECT count(*),max(slot) FROM schedule"
                total, slot = db.execute(query if job_id is None else query + " WHERE job=?",
                                         () if job_id is None else (job_id,)).fetchone()
        except (ValueError, sqlite3.Error, OSError) as exc:
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Offline replay state unavailable") from exc
        if job_id is not None and not total:
            raise ProviderError("SCOPE_DENIED", "Job is not in the local receipt view")
        return {"paused": bool(paused), "heartbeat": heartbeat, "total": total, "last_slot": slot}

    def projection(self, *, job_id=None):
        value = self.status(job_id=job_id)
        now = time()
        kind = {"paused":"boolean","heartbeat":"integer","total":"integer",
                "last_slot":"null" if value["last_slot"] is None else "integer"}
        fields = [{"field_id":k,"kind":kind[k],"value":v,
                   "unit":"unix_second_utc" if k in {"heartbeat","last_slot"} and v else None}
                  for k,v in value.items()]
        fields.append({"field_id":"fresh","kind":"boolean",
                       "value":0 <= now-value["heartbeat"] <= 30, "unit":None})
        return {"schema_id":"offline_replay_status_v1",
                "records":[{"record_id":"local_replay","fields":fields}],
                "result":None,"page":{"mode":"none","limit":1,"offset":None,
                "next_cursor":None,"total":1,"truncated":False},"status":"available"}
