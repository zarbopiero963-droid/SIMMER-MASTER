"""Opt-in Linux one-shot SIM history collector. No scheduler or write routes.

Run only after enabling the existing native read and owner-private local archive.
The 3-GET attempted-market accounting is a conservative budget estimate for
identity, exact SIM admission and external history; not a provider quota claim.
"""

from simmer_master.mcp import sdk_compat
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
import time
from uuid import uuid4

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .mcp.registry import canonical
from .sim_catalog_history_store import PRICE_CIVIL, PRICE_OFFSET, _utc

TOOL = "sm_sim_market_observation"
_AUTH_NAMES = ("SIMMER_MASTER_READ_API_KEY", "SIMMER_MASTER_READ_AGENT_ID")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_SHA = re.compile(r"[0-9a-f]{40}\Z")
_REF = re.compile(r"sha256:([0-9a-f]{64})\Z")
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_VETO_IDS = {"import", "importable", "check", "opportunities", "orders", "trade", "order"}
_WINDOW_MS = 60_000
_MAX_WINDOW_ATTEMPTS = 3
_GETS_PER_ATTEMPT = 3
_STATUS = re.compile(r"[A-Z_]{1,50}\Z")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS collector_attempts (
    id TEXT PRIMARY KEY, market TEXT NOT NULL, started_ms INTEGER NOT NULL,
    status TEXT NOT NULL, error TEXT, receipt TEXT, finished_ms INTEGER
);
CREATE INDEX IF NOT EXISTS collector_attempt_time ON collector_attempts(started_ms);
CREATE INDEX IF NOT EXISTS collector_market_time ON collector_attempts(market,started_ms);
CREATE TABLE IF NOT EXISTS collector_checkpoints (
    market TEXT NOT NULL, interval_minutes INTEGER NOT NULL, clock_basis TEXT NOT NULL,
    receipt TEXT NOT NULL, finished_ms INTEGER NOT NULL,
    PRIMARY KEY (market,interval_minutes,clock_basis)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS collector_pause (until_ms INTEGER NOT NULL);
"""


class CollectorError(RuntimeError):
    """Fixed local reason; no raw upstream body, query or secrets."""


def _check(condition, code):
    if not condition:
        raise CollectorError(code)


def _private(path, *, directory=False):
    st = path.lstat()
    _check(st.st_uid == os.geteuid()
           and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
           and stat.S_IMODE(st.st_mode) == (0o700 if directory else 0o600), "PRIVATE_PATH_REQUIRED")


def _open_private(path, *, create=False):
    fd = os.open(path, os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT | os.O_RDWR if create else os.O_RDONLY), 0o600)
    st = os.fstat(fd)
    if st.st_uid != os.geteuid() or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
        os.close(fd)
        raise CollectorError("PRIVATE_PATH_REQUIRED")
    return fd


def _read_private(path, cap):
    with os.fdopen(_open_private(path), "rb") as f:
        blob = f.read(cap + 1)
    _check(len(blob) <= cap, "LOCAL_RESOURCE_LIMIT")
    return blob


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def source_tree_sha256(source):
    """Fingerprint packaged source bytes, normalized relative paths, and sizes."""
    root = Path(source).absolute() / "simmer_master"
    _check(root.is_dir() and not root.is_symlink(), "INVALID_NATIVE_SOURCE_TREE")
    digest = hashlib.sha256()
    remaining = 128 * 1024 * 1024
    for folder, directories, filenames in os.walk(root, followlinks=False):
        for d in directories:
            _check(not (Path(folder) / d).is_symlink(), "INVALID_NATIVE_SOURCE_TREE")
        directories[:] = sorted(d for d in directories if d != "__pycache__")
        for filename in sorted(filenames):
            path = Path(folder) / filename
            _check(not filename.endswith((".pyc", ".pyo")), "INVALID_NATIVE_SOURCE_TREE")
            fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as file:
                st = os.fstat(file.fileno())
                _check(stat.S_ISREG(st.st_mode) and 0 <= st.st_size <= remaining,
                       "INVALID_NATIVE_SOURCE_TREE")
                rel = path.relative_to(root).as_posix().encode("utf-8")
                digest.update(len(rel).to_bytes(4, "big") + rel + st.st_size.to_bytes(8, "big"))
                remaining -= st.st_size
                count = 0
                while chunk := file.read(65536):
                    count += len(chunk)
                    _check(count <= st.st_size, "NATIVE_SOURCE_TREE_CHANGED")
                    digest.update(chunk)
                after = os.fstat(file.fileno())
                _check(count == st.st_size and
                       (after.st_dev,after.st_ino,after.st_mode,after.st_size,after.st_mtime_ns,after.st_ctime_ns) ==
                       (st.st_dev,st.st_ino,st.st_mode,st.st_size,st.st_mtime_ns,st.st_ctime_ns),
                       "NATIVE_SOURCE_TREE_CHANGED")
    return digest.hexdigest()


def _now():
    return time.time_ns() // 1_000_000


def validate_markets(records):
    _check(type(records) is list and 1 <= len(records) <= 256
           and all(_match(_ID, m) and m not in _VETO_IDS for m in records)
           and len(set(records)) == len(records), "EXPLICIT_MARKET_ALLOWLIST_REQUIRED")
    return records


def verify_capture(envelope, *, args, native_build_sha, evidence_dir, history_dir):
    """Authenticate local linkage, not the provider beyond the scoped gateway."""
    ref = envelope.get("evidence_ref")
    _check(_match(_REF, ref) and envelope.get("source") == "project" and envelope.get("provenance") == "derived"
           and envelope.get("status") == "partial" and envelope.get("complete") is False,
           "PROVIDER_HISTORY_NOT_ATTESTED")
    receipt = ref.split(":", 1)[1]
    data = envelope["data"]
    capture = data.get("acquisition", {})
    points = data.get("points")
    market, interval = args["market_id"], args["interval"]
    basis = data.get("timestamp_basis")
    datasets = {"offset_attested": PRICE_OFFSET, "provider_offset_not_attested": PRICE_CIVIL}
    _check(type(basis) is str and basis in datasets and data.get("view") == "external_price_history"
           and data.get("observation_status") == "observed" and data.get("market_id") == market
           and data.get("interval_minutes") == interval and data.get("catalogue_scope") == "explicit_sim_id"
           and data.get("price_origin") == "provider_external_price_history" and type(points) is list
           and type(data.get("provider_points_received")) is int
           and 1 <= len(points) <= 200 and len(points) == data["provider_points_received"]
           and capture.get("source") == "simmer_rest" and capture.get("market_id") == market
           and capture.get("gateway_time_is_provider_time") is False,
           "ARCHIVE_OBSERVATION_NOT_QUALIFIED")
    ev = _read_private(evidence_dir / (receipt + ".json"), 16_384)
    expected = {"build_sha":native_build_sha, "tool":TOOL, "request_id":envelope.get("request_id"),
                "projection_sha256":_digest(canonical(data).encode()), "complete":False,
                "evidence_class":"local_provider_read_observation"}
    _check(_digest(ev) == receipt and json.loads(ev) == expected, "RECEIPT_CONTENT_MISMATCH")
    db_path = history_dir / "sim-catalog-history.sqlite3"
    _private(db_path)
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=5)
    try:
        archived = db.execute("""SELECT b.captured_at,l.seq,l.raw_timestamp,p.payload
            FROM sim_catalog_history_batches b JOIN sim_catalog_history_receipt_points l
                  USING(dataset,origin,market,sample_minutes,receipt)
            JOIN sim_catalog_history_points p USING(dataset,origin,market,sample_minutes,axis,value_sha256)
            WHERE (b.dataset,b.origin,b.market,b.sample_minutes,b.receipt)=(?,?,?,?,?)
            ORDER BY l.seq LIMIT 201""", (datasets[basis],"provider_receipt",market,interval,receipt)).fetchall()
    finally:
        db.close()
    _check(len(archived)==len(points), "ARCHIVE_RECEIPT_LINEAGE_MISSING")
    acquired = _utc(capture["gateway_read_at_utc"])
    for ordinal,(p,(stored_capture,seq,stamp,payload)) in enumerate(zip(points,archived)):
        _check(stored_capture==acquired and seq==ordinal
               and p=={"timestamp":stamp,**json.loads(payload)}, "ARCHIVE_RECEIPT_LINEAGE_MISMATCH")
    return receipt, basis, len(points)


class RunLedger:
    def __init__(self, path):
        self.home = Path(path).absolute()
        _private(self.home,directory=True)
        self.db = None

    @contextmanager
    def acquire(self):
        fd = _open_private(self.home/"collector.lock",create=True)
        try:
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
                return
            file = self.home/"collector.sqlite3"
            os.close(_open_private(file,create=True))
            for suffix in ("-journal","-wal","-shm"):
                try:
                    _private(file.with_name(file.name+suffix))
                except FileNotFoundError:
                    pass
            self.db=sqlite3.connect(file.as_uri()+"?mode=rw",uri=True,timeout=5)
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.executescript(_SCHEMA)
            # Exclusive lock establishes predecessor is no longer active; do
            # not undo its reservation or infer a completed capture.
            with self.db:
                rows = self.db.execute("UPDATE collector_attempts SET status='interrupted' WHERE status='reserved'")
                self.stale_recovered = rows.rowcount
            yield True
        finally:
            if self.db is not None:
                self.db.close()
                self.db=None
            os.close(fd)

    def due_order(self, markets):
        # Durable last-attempt time (including failures/interruption), never
        # current input order, prevents a long allowlist from starving its tail.
        slots = ",".join("?" for _ in markets)
        recent = dict(self.db.execute("SELECT market,max(started_ms) FROM collector_attempts "
                                      f"WHERE market IN ({slots}) GROUP BY market",markets))
        return sorted(markets,key=lambda m:(m in recent,recent.get(m,0),m))

    def reserve(self, market, now, cadence_ms):
        latest,=self.db.execute("SELECT max(started_ms) FROM collector_attempts").fetchone()
        if latest is not None and latest > now:
            return None,"clock_regressed"
        pause,=self.db.execute("SELECT max(until_ms) FROM collector_pause").fetchone()
        if pause is not None and pause > now:
            return None,"cooldown"
        count,=self.db.execute("SELECT count(*) FROM collector_attempts WHERE started_ms > ?",(now-_WINDOW_MS,)).fetchone()
        if count >= _MAX_WINDOW_ATTEMPTS:
            return None,"rolling_budget"
        recent,=self.db.execute("SELECT max(started_ms) FROM collector_attempts WHERE market=?",(market,)).fetchone()
        if recent is not None and recent+cadence_ms>now:
            return None,"not_due"
        attempt=uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO collector_attempts(id,market,started_ms,status) VALUES (?,?,?,'reserved')",
                            (attempt,market,now))
        return attempt,None

    def commit(self, attempt, market, interval, receipt, basis, now):
        with self.db:
            saved=self.db.execute("""UPDATE collector_attempts SET status='archived',receipt=?,finished_ms=?
                WHERE id=? AND market=? AND status='reserved'""",(receipt,now,attempt,market))
            _check(saved.rowcount==1,"ATTEMPT_NOT_RESERVED")
            self.db.execute("""INSERT INTO collector_checkpoints VALUES (?,?,?,?,?)
                ON CONFLICT(market,interval_minutes,clock_basis) DO UPDATE SET
                receipt=excluded.receipt,finished_ms=excluded.finished_ms""",(market,interval,basis,receipt,now))

    def fail(self, attempt, code, now, delay=None):
        with self.db:
            saved=self.db.execute("""UPDATE collector_attempts SET status='failed',error=?,finished_ms=?
                WHERE id=? AND status='reserved'""",(code,now,attempt))
            _check(saved.rowcount==1,"ATTEMPT_NOT_RESERVED")
            if code=="RATE_LIMITED" and type(delay) is int and 0<=delay<=86_400_000:
                self.db.execute("DELETE FROM collector_pause")
                self.db.execute("INSERT INTO collector_pause VALUES (?)",(now+delay,))

    def publish_progress(self, progress):
        raw=(canonical(progress)+"\n").encode()
        tmp=self.home/(uuid4().hex+".tmp")
        fd=os.open(tmp,os.O_NOFOLLOW|os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        try:
            with os.fdopen(fd,"wb") as file:
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp,self.home/"last-progress.json")
            directory_fd=os.open(self.home,os.O_NOFOLLOW|os.O_DIRECTORY|os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            tmp.unlink(missing_ok=True)
        return "sha256:"+_digest(raw)


async def collect(ledger, markets, call, verify, *, cadence_minutes, max_markets, hours, interval, clock=_now):
    validate_markets(markets)
    _check(type(cadence_minutes) is int and 1<=cadence_minutes<=10_080
           and type(max_markets) is int and 1<=max_markets<=_MAX_WINDOW_ATTEMPTS
           and type(hours) is int and 1<=hours<=168 and type(interval) is int and 5<=interval<=1440,
           "INVALID_BOUNDED_COLLECTOR_CONFIG")
    with ledger.acquire() as acquired:
        if not acquired:
            return {"outcome":"another_run_holds_lock","attempted_markets":0,"estimated_max_gets":0}
        progress={"outcome":"not_due","attempted_markets":0,"archived_batches":0,
                  "observed_points":0,"stale_reservations_marked_interrupted":ledger.stale_recovered,
                  "estimated_max_gets":0,"checkpoints":[],"provider_coverage_attested":False,
                  "scheduler_installed":False}
        for market in ledger.due_order(markets):
            if progress["attempted_markets"]>=max_markets:
                break
            attempt,blocked=ledger.reserve(market,clock(),cadence_minutes*60_000)
            if blocked=="not_due":
                continue
            if blocked is not None:
                progress["outcome"]=blocked
                break
            progress["attempted_markets"]+=1
            progress["estimated_max_gets"]+=_GETS_PER_ATTEMPT
            arguments={"venue":"sim","market_id":market,"view":"external_price_history",
                       "hours":hours,"interval":interval}
            delay=None
            try:
                value=await call(arguments)
                if value.get("status")=="error":
                    code=value.get("error",{}).get("code")
                    delay=value.get("error",{}).get("retry_after_ms")
                    raise CollectorError(code if _match(_STATUS,code) else "PROVIDER_READ_FAILED")
                receipt,basis,count=await anyio.to_thread.run_sync(lambda:verify(value,args=arguments))
                ledger.commit(attempt,market,interval,receipt,basis,clock())
            except Exception as err:
                code=str(err) if type(err) is CollectorError and _match(_STATUS,str(err)) else "COLLECTION_NOT_VERIFIED"
                ledger.fail(attempt,code,clock(),delay)
                progress.update(outcome="stopped_without_retry",error=code)
                break
            progress["outcome"]="archived"
            progress["archived_batches"]+=1
            progress["observed_points"]+=count
            progress["checkpoints"].append({"market_id":market,"receipt_sha256":receipt,"timestamp_basis":basis})
        return {**progress,"progress_ref":ledger.publish_progress(progress)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("source","state-dir","history-dir","evidence-dir","markets-file"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--build-sha",required=True)
    parser.add_argument("--gateway-sha256",required=True)
    parser.add_argument("--source-tree-sha256",required=True)
    parser.add_argument("--cadence-minutes",type=int,default=15)
    parser.add_argument("--max-markets",type=int,default=3)
    parser.add_argument("--hours",type=int,default=24)
    parser.add_argument("--interval",type=int,default=15)
    parser.add_argument("--confirm-authorized-sim-read",action="store_true",required=True)
    args=parser.parse_args()
    try:
        _check(sys.platform.startswith("linux") and _match(_SHA,args.build_sha)
               and all(k in os.environ for k in _AUTH_NAMES), "AUTHORIZED_LINUX_READ_ENV_REQUIRED")
        src=args.source.resolve(strict=True)
        _check(_digest((src/"simmer_master/mcp_stdio.py").read_bytes())==args.gateway_sha256,"NATIVE_GATEWAY_DIGEST_MISMATCH")
        _check(source_tree_sha256(src)==args.source_tree_sha256,"NATIVE_SOURCE_TREE_DIGEST_MISMATCH")
        state_dir,history_dir,evidence_dir=(p.absolute() for p in (args.state_dir,args.history_dir,args.evidence_dir))
        for folder in (state_dir,history_dir,evidence_dir):
            _private(folder,directory=True)
        markets=validate_markets(json.loads(_read_private(args.markets_file,65_536)))
        ledger=RunLedger(state_dir)
        async def run():
            # Force an empty private pycache prefix so excluded __pycache__
            # files in the validated source tree cannot become executable input.
            with tempfile.TemporaryDirectory(prefix="empty-pycache-",dir=state_dir) as cache:
                env={"PYTHONPATH":str(src),"PYTHONDONTWRITEBYTECODE":"1","PYTHONPYCACHEPREFIX":str(cache)}
                env.update({k:os.environ[k] for k in _AUTH_NAMES})
                spec=StdioServerParameters(command=sys.executable,cwd=str(src),args=["-P","-m","simmer_master.mcp_stdio",
                    "--build-sha",args.build_sha,"--evidence-dir",str(evidence_dir),
                    "--sim-market-observations","--sim-market-history-dir",str(history_dir)],env=env)
                build_pin=args.build_sha
                with anyio.fail_after(120),open(os.devnull,"w") as quiet:
                    async with stdio_client(spec,errlog=quiet) as streams:
                        async with ClientSession(*streams) as client:
                            await client.initialize()
                            tools={tool.name:tool for tool in (await client.list_tools()).tools}
                            _check(TOOL in tools and tools[TOOL].annotations is not None
                                   and tools[TOOL].annotations.read_only_hint is True
                                   and "sm_sim_order" not in tools,"UNEXPECTED_NATIVE_TOOL_PROFILE")
                            schema=Draft202012Validator(sdk_compat.tool_output_schema(tools[TOOL]))
                            async def call(values):
                                with anyio.fail_after(20):
                                    result=await client.call_tool(TOOL,values)
                                _check(schema.is_valid(sdk_compat.result_structured_content(result)),"NATIVE_RESPONSE_SCHEMA_MISMATCH")
                                return sdk_compat.result_structured_content(result)
                            def verify(value,*,args):
                                return verify_capture(value,args=args,native_build_sha=build_pin,
                                                      evidence_dir=evidence_dir,history_dir=history_dir)
                            return await collect(ledger,markets,call,verify,cadence_minutes=args.cadence_minutes,
                                max_markets=args.max_markets,hours=args.hours,interval=args.interval)
        progress=anyio.run(run)
        print(canonical(progress))
        return 2 if progress["outcome"]=="stopped_without_retry" else 0
    except Exception as err:
        code=str(err) if type(err) is CollectorError and _match(_STATUS,str(err)) else "COLLECTOR_LOCAL_ABORT"
        print(canonical({"outcome":"error","error":code}))
        return 2


if __name__=="__main__":
    sys.exit(main())
