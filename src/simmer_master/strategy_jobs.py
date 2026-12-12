"""One local SIM accounting ledger for a shared wallet, with no executable orders."""
from contextlib import closing
import hashlib
import json
import re
import sqlite3

from .risk.policy import ReserveBook,RiskRefusal,cents,identifier
from .wallet.registry import ManagedWalletRegistry

_DIGEST=re.compile(r"[a-f0-9]{64}")


def digest(value):
    if type(value) is not str or not _DIGEST.fullmatch(value):
        raise RiskRefusal("Invalid normalized intent digest")
    return value


class StrategyJobs:
    """Trusted, offline operator boundary; not an account credential or API adapter.

    Inputs are SIM fixtures, record only fully attributed settlements here.
    Spent amounts stay allocated even after settlement (no authorized funding
    or rolling capital refresh in this tranche). Holds never imply a fill.
    """
    def __init__(self, book: ReserveBook, *, wallet_rpm, agent_rpm, strategy_rpm, managed_registry=None):
        from .risk.postgres_book import PostgresReserveBook
        if type(book) not in (ReserveBook,PostgresReserveBook) or any(type(n) is not int for n in (wallet_rpm,agent_rpm,strategy_rpm)) or not 1<=strategy_rpm<=agent_rpm<=wallet_rpm<=600:
            raise RiskRefusal("Invalid or unbounded allocation limits")
        if managed_registry is not None and type(managed_registry) is not ManagedWalletRegistry:
            raise RiskRefusal("Explicit managed-wallet registry required")
        self.__book=book
        self.__registry=managed_registry
        self.__scope=None
        if managed_registry is not None:
            p=managed_registry.profile
            if wallet_rpm > p.offline_wallet_rpm_ceiling:
                raise RiskRefusal("Local quota exceeds the planned profile ceiling")
            self.__scope=(p.tenant_ref, p.ledger_ref, p.plan_target,
                          hashlib.sha256(json.dumps(sorted(p.agents), separators=(",",":")).encode()).hexdigest())
        with book._write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS job_policy(id INTEGER PRIMARY KEY CHECK(id=1), wallet_rpm INTEGER NOT NULL, agent_rpm INTEGER NOT NULL,strategy_rpm INTEGER NOT NULL,watermark BIGINT NOT NULL DEFAULT 0)")
            db.execute("CREATE TABLE IF NOT EXISTS actor_flags(agent TEXT PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))")
            db.execute("CREATE TABLE IF NOT EXISTS strategy_jobs(intent TEXT PRIMARY KEY, agent TEXT NOT NULL,strategy TEXT NOT NULL,submit_sec BIGINT NOT NULL,body TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS job_time ON strategy_jobs(submit_sec,agent,strategy)")
            db.execute("CREATE TABLE IF NOT EXISTS sim_settlements(intent TEXT PRIMARY KEY, receipt TEXT UNIQUE NOT NULL, returned BIGINT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS managed_book(id INTEGER PRIMARY KEY CHECK(id=1), tenant TEXT NOT NULL, ledger TEXT NOT NULL, plan TEXT NOT NULL, roster_hash TEXT NOT NULL)")
            prior=db.execute("SELECT tenant,ledger,plan,roster_hash FROM managed_book WHERE id=1").fetchone()
            if self.__scope is not None and prior is None:
                if any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in ("holds","strategy_jobs","sim_settlements","actor_flags")):
                    raise RiskRefusal("Existing unscoped history cannot be adopted as managed accounting")
                db.execute("INSERT INTO managed_book VALUES(1,?,?,?,?)",self.__scope)
            self._managed_guard(db)
            db.execute("INSERT INTO job_policy(id,wallet_rpm,agent_rpm,strategy_rpm) VALUES(1,?,?,?) ON CONFLICT(id) DO NOTHING",
                       (wallet_rpm,agent_rpm,strategy_rpm))
            if db.execute("SELECT wallet_rpm,agent_rpm,strategy_rpm FROM job_policy").fetchone()!=(wallet_rpm,agent_rpm,strategy_rpm):
                raise RiskRefusal("Existing quota policy mismatch")

    def _managed_guard(self, db, agent=None):
        bound=db.execute("SELECT tenant,ledger,plan,roster_hash FROM managed_book WHERE id=1").fetchone()
        if bound != self.__scope:
            raise RiskRefusal("Managed accounting scope mismatch")
        if bound is None:
            return
        profile=self.__registry.profile
        if any(a not in profile.agents for (a,) in db.execute(
                "SELECT agent FROM budgets UNION SELECT agent FROM holds UNION SELECT agent FROM actor_flags UNION SELECT agent FROM strategy_jobs").fetchall()):
            raise RiskRefusal("Unattributed agent outside the managed ledger roster")
        if agent is not None and agent not in {row.agent_ref for row in self.__registry.list_local()}:
            raise RiskRefusal("Agent is not bound to this local shared ledger")

    def enable_actor(self, agent, enabled):
        agent=identifier(agent)
        if type(enabled) is not bool:
            raise RiskRefusal("Invalid actor flag")
        with self.__book._write() as db:
            self._managed_guard(db, agent)
            if self.__book._cap(db,agent) is None:
                raise RiskRefusal("Actor budget was not configured")
            db.execute("INSERT INTO actor_flags VALUES(?,?) ON CONFLICT(agent) DO UPDATE SET enabled=excluded.enabled",
                       (agent,int(enabled)))

    @staticmethod
    def _intent(agent,strategy,request):
        return "job_"+hashlib.sha256(json.dumps([agent,strategy,request],separators=(",",":")).encode()).hexdigest()

    def schedule(self, *, principal, strategy, request, venue, amount, body_digest, epoch):
        if venue!="sim" or type(epoch) is not int or not 1<=epoch<=4_102_444_800:
            raise RiskRefusal("SIM mode and bounded UTC epoch required")
        agent,strategy,request=map(identifier,(principal,strategy,request))
        amount,body_digest=cents(amount),digest(body_digest)
        op=self._intent(agent,strategy,request)
        book=self.__book
        with book._write() as db:
            self._managed_guard(db, agent)
            prior=db.execute("SELECT body FROM strategy_jobs WHERE intent=?",(op,)).fetchone()
            if prior:
                if prior!=(body_digest,) or db.execute("SELECT 1 FROM holds WHERE intent=?",(op,)).fetchone() is None:
                    raise RiskRefusal("Intent conflict")
                return op,book._reserve_in(db,op,agent,strategy,amount)
            if db.execute("SELECT enabled FROM actor_flags WHERE agent=?",(agent,)).fetchone()!=(1,):
                raise RiskRefusal("Local actor disabled or unknown")
            wr, ar, sr, watermark=db.execute("SELECT wallet_rpm,agent_rpm,strategy_rpm,watermark FROM job_policy").fetchone()
            if db.execute("SELECT count(*) FROM strategy_jobs").fetchone()[0]>=100_000:
                raise RiskRefusal("Local journal full")
            if db.execute("SELECT 1 FROM holds WHERE intent=?",(op,)).fetchone():
                raise RiskRefusal("Unattributed intent; halt and reconcile")
            if epoch<watermark:
                raise RiskRefusal("Clock moved backwards")
            counts=db.execute("""SELECT count(*), coalesce(sum(CASE WHEN agent=? THEN 1 ELSE 0 END),0),
              coalesce(sum(CASE WHEN agent=? AND strategy=? THEN 1 ELSE 0 END),0)
              FROM strategy_jobs WHERE submit_sec>?""",(agent,agent,strategy,epoch-60)).fetchone()
            if any(observed>=allowed for observed,allowed in zip(counts,(wr,ar,sr))):
                raise RiskRefusal("Local rolling SIM quota reached")
            book._reserve_in(db,op,agent,strategy,amount)
            db.execute("INSERT INTO strategy_jobs VALUES(?,?,?,?,?)",(op,agent,strategy,epoch,body_digest))
            db.execute("UPDATE job_policy SET watermark=?",(epoch,))
            return op,"held"

    def record_fixture_settlement(self, *, principal, strategy, request, receipt_digest, returned):
        """Reconcile a full simulated close. Not a real receipt or balance refresh."""
        agent,strategy,request=map(identifier,(principal,strategy,request))
        op=self._intent(agent,strategy,request)
        receipt=digest(receipt_digest)
        if type(returned) is not int or not 0<=returned<=10**12:
            raise RiskRefusal("Invalid receipt amount")
        with self.__book._write() as db:
            self._managed_guard(db, agent)
            if db.execute("""SELECT holds.state FROM holds JOIN strategy_jobs USING(intent)
                            WHERE holds.intent=? AND holds.agent=? AND holds.strategy=?""",
                          (op,agent,strategy)).fetchone()!=("debited",):
                raise RiskRefusal("Debit not independently marked in this SIM scope")
            prior=db.execute("SELECT receipt,returned FROM sim_settlements WHERE intent=?",(op,)).fetchone()
            if prior:
                if prior!=(receipt,returned):
                    raise RiskRefusal("Conflicting settlement")
                return False
            if db.execute("SELECT 1 FROM sim_settlements WHERE receipt=?",(receipt,)).fetchone():
                raise RiskRefusal("Receipt already attributed")
            db.execute("INSERT INTO sim_settlements VALUES(?,?,?)",(op,receipt,returned))
            return True

    def reconcile_fixture(self, *, observed_cash):
        """Read back attributed fixture cash; disagreement or ambiguity stops allocation."""
        if type(observed_cash) is not int or not 0<=observed_cash<=10**15:
            raise RiskRefusal("Invalid observed SIM balance")
        with self.__book._write() as db:
            self._managed_guard(db)
            starting,=db.execute("SELECT cap FROM config").fetchone()
            debited,ambiguous=db.execute("""SELECT coalesce(sum(CASE WHEN state='debited' THEN amount ELSE 0 END),0),
                coalesce(sum(CASE WHEN state='ambiguous' THEN 1 ELSE 0 END),0) FROM holds""").fetchone()
            foreign,=db.execute("SELECT count(*) FROM holds LEFT JOIN strategy_jobs USING(intent) WHERE strategy_jobs.intent IS NULL").fetchone()
            credited,=db.execute("SELECT coalesce(sum(returned),0) FROM sim_settlements").fetchone()
            expected=starting-debited+credited
            matched=observed_cash==expected and not ambiguous and not foreign
            if not matched:
                db.execute("UPDATE config SET halt=1")
            return dict(matched=bool(matched),expected_cash=expected,ambiguous=ambiguous,
                        unattributed=foreign,provenance="local_fixture")

    def owner_report(self):
        with self.__book._write() as db:
            self._managed_guard(db)
            return _accounting_projection(db, scope=self.__scope, managed_table=True)

    def agent_report(self, *, tenant_ref, principal):
        """Trusted local principal only; no global balances or other agents."""
        agent=identifier(principal)
        if self.__scope is None or tenant_ref != self.__scope[0]:
            raise RiskRefusal("Managed accounting scope mismatch")
        with self.__book._write() as db:
            self._managed_guard(db, agent)
            _,_,_,rows=_accounting_projection(db, agent=agent, scope=self.__scope, managed_table=True)
        return _local_report(rows)

    def strategy_report(self, *, tenant_ref, principal, allowed_strategies):
        """Read only explicitly granted fixture partitions for a trusted local caller.

        The operator resolves the principal and immutable strategy allowlist
        server-side; this method must not receive untrusted grant claims.
        An unknown partition rejects the whole report, without fallback.
        """
        agent = identifier(principal)
        if self.__scope is None or tenant_ref != self.__scope[0]:
            raise RiskRefusal("Managed accounting scope mismatch")
        if type(allowed_strategies) is not frozenset or not 1 <= len(allowed_strategies) < 200:
            raise RiskRefusal("Explicit bounded strategy allowlist required")
        strategies = tuple(sorted(identifier(value) for value in allowed_strategies))
        with self.__book._write() as db:
            self._managed_guard(db, agent)
            rows = _select_accounting_rows(db, agent=agent, strategies=strategies)
            if len(rows) != len(strategies) or {row[1] for row in rows} != set(strategies):
                raise RiskRefusal("Unknown strategy partition in local grant")
        # Authorization depends on exact membership, not database collation.
        return _local_report(sorted(rows, key=lambda row: row[1]))


def _local_report(rows):
    return {
        "provenance": "local_fixture",
        "entitlement": "UNVERIFIED",
        "separate_wallet": False,
        "scopes": [
            dict(strategy_ref=strategy or None, budget_cents=budget, reserved_cents=reserved,
                 open_cost_basis_cents=open_cost, realized_pnl_cents=pnl)
            for _, strategy, budget, reserved, open_cost, pnl in rows
        ],
    }


def accounting_rows(path, *, agent=None, scope=None):
    """Existing SQLite file, read-only snapshot, at most 200 namespaces."""
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        with db:
            db.execute("BEGIN")
            managed_table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_book'").fetchone()
            return _accounting_projection(db, agent=agent, scope=scope, managed_table=bool(managed_table))


def _accounting_projection(db, *, agent=None, scope=None, managed_table=True):
    """Reuse the accounting projection within the caller's consistent transaction."""
    cfg=db.execute("SELECT cap,halt FROM config").fetchone()
    if cfg is None or db.execute("SELECT id FROM job_policy").fetchone()!=(1,):
        raise RiskRefusal("No initialized fixture ledger")
    bound=db.execute("SELECT tenant,ledger,plan,roster_hash FROM managed_book WHERE id=1").fetchone() if managed_table else None
    if bound != scope:
        raise RiskRefusal("Managed accounting scope mismatch")
    rows = _select_accounting_rows(db, agent=agent, parent=True) + _select_accounting_rows(db, agent=agent)
    used,=db.execute("SELECT coalesce(sum(amount),0) FROM holds WHERE state<>'rejected'").fetchone()
    if len(rows)>=200:
        raise RiskRefusal("Fixture reporting scope too large")
    unknown,=db.execute("SELECT count(*) FROM holds LEFT JOIN strategy_jobs USING(intent) WHERE strategy_jobs.intent IS NULL").fetchone()
    return cfg,used,unknown,rows


def _select_accounting_rows(db, *, agent=None, parent=False, strategies=None):
    if strategies is not None and (agent is None or parent or not strategies):
        raise RiskRefusal("Strategy projection requires a scoped agent")
    selector = "b.agent=h.agent" if parent else "b.agent=h.agent AND b.strategy=h.strategy"
    condition = "b.strategy=''" if parent else "b.strategy<>''"
    clause, args = ("", ()) if agent is None else ("AND b.agent=?", (agent,))
    if strategies is not None:
        placeholders = ",".join("?" for _ in strategies)
        clause += f" AND b.strategy IN ({placeholders})"
        args += strategies
    return db.execute(f"""SELECT b.agent,b.strategy,b.cap,
        coalesce(sum(CASE WHEN h.state IN ('held','ambiguous') THEN h.amount ELSE 0 END),0),
        coalesce(sum(CASE WHEN h.state='debited' AND s.returned IS NULL THEN h.amount ELSE 0 END),0),
        coalesce(sum(CASE WHEN s.returned IS NOT NULL THEN s.returned-h.amount ELSE 0 END),0)
        FROM budgets b LEFT JOIN holds h ON {selector}
        LEFT JOIN sim_settlements s ON s.intent=h.intent
        WHERE {condition} {clause}
        GROUP BY b.agent,b.strategy,b.cap ORDER BY b.agent,b.strategy LIMIT 200""",
                      args).fetchall()
