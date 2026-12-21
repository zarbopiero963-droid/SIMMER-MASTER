"""102-B: persistent, read-only reconciliation of one SIM order attempt.

The reconciler turns an INVIATO or ESITO INCERTO attempt into CONFERMATO only
when all of the following hold. Otherwise the attempt stays unresolved, with a
fixed reason code, and nothing is ever sent again:

- the journal holds a provider trade reference bound exclusively to the
  attempt (an accepted receipt, or the reference seen in an unaccepted
  response);
- the complete history of the market, read from the provider, contains
  exactly one row with that reference, with the intent's market, side and
  action and an explicit quantity and cost;
- a private accounting observation taken before the claim and one taken at
  reconciliation time bracket that row, and the complete history of the
  bracketing window shows no other trade of the agent;
- balance and position deltas match the row exactly (SIM charges no fee, as
  documented by the provider), with at least one position observed directly.

The reconciler only reads (GET) and writes local evidence plus the journal
verdict. It never retries, compensates or authorizes another write. A fixture
lane produces fixture evidence only; it is never provider certification.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
import hashlib
import hmac
import json
import os
import re
import stat

from .execution.sim_lifecycle import FillBinding, FillObservation, ReconciledFill, reconcile_fill
from .execution.sim_order import Order
from .mcp.registry import canonical
from .portfolio import PortfolioReads, _timestamp_utc_key, safe_position_ref
from .rest_reads import ProviderError, SimmerRestReads
from .storage.journal import Journal, JournalDenied, OP, SimReferenceChanged

# SIM venue fee basis: "$SIM uses an LMSR with no orderbook spread, instant
# fills, no fees" (docs_acquired/Trading_Venues.md). The balance delta must
# then equal the trade cost exactly; any difference leaves the order unresolved.
SIM_FEE = "0"
SIM_FEE_SOURCE = "docs_acquired/Trading_Venues.md: $SIM ... no fees"

STATES = ("RIFIUTATO", "INVIATO", "ESITO_INCERTO", "CONFERMATO")
_MAX_PAGES = 50
_PAGE = 200


@dataclass(frozen=True)
class SimReconciliation:
    operation: str
    state: str                 # One of STATES.
    journal_status: str        # PREPARED / AMBIGUOUS / CONFIRMED / REJECTED.
    reference: str | None      # ACKNOWLEDGED / UNCERTAIN / CONFLICTED / None.
    reason: str                # Fixed code; "CONFIRMED" or "RECORDED" when resolved.
    lane: str                  # "fixture" or "provider" read lane.
    evidence_digest: str | None = None
    fill: ReconciledFill | None = None
    observation: FillObservation | None = None
    record: dict | None = None
    retry_permitted: bool = False  # Never true: no outcome authorizes a resend.


def _decimal_text(value):
    """Exact decimal text of a terminating non-negative fraction, else None."""
    if type(value) is not Fraction or value < 0:
        return None
    d = value.denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    if d != 1:
        return None
    with localcontext() as ctx:
        ctx.prec = 200
        text = format(Decimal(value.numerator) / Decimal(value.denominator), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if Fraction(Decimal(text)) == 0 else text


def _utc_second(value, *, up=False):
    value = value.astimezone(timezone.utc)
    floor = value.replace(microsecond=0)
    if up and floor != value:
        floor += timedelta(seconds=1)
    return floor.strftime("%Y-%m-%dT%H:%M:%SZ")


def _key(stamp):
    """Local datetime -> comparable provider key (instant, nanoseconds)."""
    stamp = stamp.astimezone(timezone.utc)
    return stamp.replace(microsecond=0), stamp.microsecond * 1000


def _write_record(directory, name, raw):
    """Immutable private record: create once, or verify identical bytes."""
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("A private SIM reconciliation directory is required")
        try:
            out = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        except FileExistsError:
            existing = _read_record(directory, name)
            if existing != raw:
                raise ValueError("SIM reconciliation record conflict") from None
            return
        with os.fdopen(out, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_record(directory, name):
    fd = os.open(os.path.join(directory, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or not 1 <= info.st_size <= 65536):
            raise ValueError("Invalid private SIM reconciliation record")
        return stream.read(65537)


class _Unresolved(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class SimReconciler:
    """Read-only reconciliation bound to one agent journal and one read lane."""

    def __init__(self, *, journal, evidence, portfolio):
        from .mcp_stdio import EvidenceStore  # Late import: mcp_stdio is the composition root.
        if (type(journal) is not Journal or type(evidence) is not EvidenceStore
                or type(portfolio) is not PortfolioReads or type(portfolio.client) is not SimmerRestReads):
            raise ValueError("Exact journal, evidence store and SIM portfolio reads are required")
        pin = portfolio.client._sim_pin
        if type(pin) is not str or journal.scope != hashlib.sha256(
                ("sim/local/v1:" + pin).encode("ascii")).hexdigest():
            raise ValueError("SIM reads and journal scopes differ")
        self.journal, self.evidence, self.portfolio, self.pin = journal, evidence, portfolio, pin
        self.fixture = portfolio.client.fixture_mode is True
        self.lane = "fixture" if self.fixture else "provider"

    # -- before the claim ---------------------------------------------------
    def before_claim(self, operation, intent):
        """Hook for SimOrders._call(before_claim=...): durable pre-claim accounting."""
        _, evidence_ref = self.evidence.capture_sim_accounting(
            phase="before", operation=operation, intent=intent,
            journal=self.journal, portfolio=self.portfolio)
        self.journal.record_sim_accounting_before(
            operation, hashlib.sha256(intent.wire()).hexdigest(), evidence_ref)

    # -- reconciliation -----------------------------------------------------
    def reconcile(self, operation, intent):
        if (type(operation) is not str or OP.fullmatch(operation) is None
                or type(intent) is not Order or intent.dry_run is not False):
            raise ValueError("An exact SIM operation and executed intent are required")
        intent_sha = hashlib.sha256(intent.wire()).hexdigest()
        inputs = self.journal.sim_reconciliation_inputs(operation, intent_sha)
        (_, status), kind = inputs["checkpoint"], inputs["reference"][0]

        def result(state, reason, **extra):
            return SimReconciliation(operation, state, status, kind, reason, self.lane, **extra)

        if status == "PREPARED":
            return result("RIFIUTATO", "NOT_DISPATCHED")
        if status in ("CONFIRMED", "REJECTED"):
            return self._recorded(operation, status, kind, inputs["evidence"])
        unresolved = "INVIATO" if kind == "ACKNOWLEDGED" else "ESITO_INCERTO"
        try:
            fill, observation, record = self._evaluate(operation, intent, intent_sha, inputs)
        except _Unresolved as exc:
            return result(unresolved, exc.reason)
        raw = (canonical(record) + "\n").encode("ascii")
        _write_record(self.evidence.path, f"sim-reconcile-{operation}-{fill.digest}.json", raw)
        try:
            # N-R1: exclusivity is re-checked in the commit transaction.
            self.journal.confirm_sim_reconciliation(operation, intent_sha, inputs["reference"], fill.digest)
        except SimReferenceChanged:
            now = self.journal.sim_reconciliation_inputs(operation, intent_sha)
            if now["checkpoint"][1] in ("CONFIRMED", "REJECTED"):
                return self._recorded(operation, now["checkpoint"][1], now["reference"][0], now["evidence"])
            # The state follows the current durable reference, never the stale
            # one evaluated before the conflict (a CONFLICTED reference is
            # ESITO INCERTO, as on any later reading of the same state).
            now_kind = now["reference"][0]
            return SimReconciliation(operation, "INVIATO" if now_kind == "ACKNOWLEDGED" else "ESITO_INCERTO",
                                     now["checkpoint"][1], now_kind, "REFERENCE_CONFLICT", self.lane)
        except JournalDenied:
            now = self.journal.sim_reconciliation_inputs(operation, intent_sha)
            now_status, now_kind = now["checkpoint"][1], now["reference"][0]
            if now_status == "AMBIGUOUS":
                # A denied local commit (e.g. inspection-only journal) does
                # not mean the already dispatched attempt was refused.
                state = "INVIATO" if now_kind == "ACKNOWLEDGED" else "ESITO_INCERTO"
                reason = "REFERENCE_CONFLICT" if now_kind == "CONFLICTED" else "JOURNAL_DENIED"
                return SimReconciliation(operation, state, now_status, now_kind, reason, self.lane)
            return self._recorded(operation, now_status, now_kind, now["evidence"])
        return SimReconciliation(operation, "CONFERMATO", "CONFIRMED", kind, "CONFIRMED", self.lane,
                                 fill.digest, fill, observation, record)

    def _recorded(self, operation, status, kind, digest):
        record = None
        try:
            raw = _read_record(self.evidence.path, f"sim-reconcile-{operation}-{digest}.json")
            data = json.loads(raw)
            if (canonical(data) + "\n").encode("ascii") == raw and data.get("fill_digest") == digest:
                record = data
        except (OSError, ValueError):
            record = None
        if status == "CONFIRMED" and kind == "CONFLICTED":
            # N-R1: a conflict recorded after the confirmation. The append-only
            # journal keeps CONFIRMED; the reported outcome is contested and
            # uncertain. Nothing is revoked, retried or rewritten.
            return SimReconciliation(operation, "ESITO_INCERTO", status, kind, "CONFIRMATION_CONTESTED",
                                     self.lane, digest, record=record)
        state = "CONFERMATO" if status == "CONFIRMED" else "RIFIUTATO"
        reason = "RECORDED" if record is not None or status != "CONFIRMED" else "RECORDED_WITHOUT_LOCAL_RECORD"
        return SimReconciliation(operation, state, status, kind, reason, self.lane, digest, record=record)

    def _scan(self, **filters):
        rows, cursor = [], None
        for _ in range(_MAX_PAGES):
            page = self.portfolio.trades(venue="sim", page_size=_PAGE, cursor=cursor, **filters)
            for record in page["records"]:
                rows.append((record["record_id"], {f["field_id"]: f["value"] for f in record["fields"]}))
            cursor = page["page"]["next_cursor"]
            if cursor is None:
                # Also covers an "unverified" page: more rows announced, none given.
                if page["page"]["truncated"]:
                    raise _Unresolved("HISTORY_INCOMPLETE")
                return rows
        raise _Unresolved("HISTORY_INCOMPLETE")

    def _evaluate(self, operation, intent, intent_sha, inputs):
        kind, digest = inputs["reference"]
        if kind is None:
            raise _Unresolved("NO_UNIQUE_PROVIDER_REFERENCE")
        if kind == "CONFLICTED":
            raise _Unresolved("REFERENCE_CONFLICT")
        if inputs["before_ref"] is None:
            raise _Unresolved("ACCOUNTING_BEFORE_MISSING")
        from .settlement_sim import decode_sim_accounting_receipt, observe_sim_accounting
        position_ref = safe_position_ref(self.pin, intent.market, intent.side)
        try:
            before = decode_sim_accounting_receipt(self.evidence.read_sim_accounting(
                phase="before", operation=operation, intent=intent, journal=self.journal,
                fixture=self.fixture, receipt_ref=inputs["before_ref"]), expected_position=position_ref)
        except (OSError, ValueError):
            raise _Unresolved("ACCOUNTING_BEFORE_INVALID") from None
        if before.fixture is not self.fixture:
            raise _Unresolved("LANE_MISMATCH")
        try:
            after = observe_sim_accounting(self.portfolio, intent=intent, journal=self.journal)
            if after.fixture is not self.fixture:
                raise _Unresolved("LANE_MISMATCH")
            if not before.position_read_utc < after.started_utc:
                raise _Unresolved("ACCOUNTING_OUT_OF_ORDER")
            since, until = _utc_second(before.started_utc), _utc_second(after.position_read_utc, up=True)
            if until == since or after.position_read_utc - before.started_utc > timedelta(hours=23):
                raise _Unresolved("OBSERVATION_WINDOW_UNSUPPORTED")
            market_rows = self._scan(market_id=intent.market)
            window_rows = self._scan(since=since, until=until)
        except ProviderError:
            raise _Unresolved("PROVIDER_READ_UNAVAILABLE") from None
        except ValueError:
            raise _Unresolved("PROVIDER_READ_INVALID") from None

        ref = lambda tid: hashlib.sha256(("simmer-sim-trade:" + tid).encode("ascii")).hexdigest()
        matches = [(tid, f) for tid, f in market_rows if hmac.compare_digest(ref(tid), digest)]
        if not matches:
            raise _Unresolved("NOT_OBSERVED_IN_HISTORY")
        if len(matches) > 1:
            raise _Unresolved("HISTORY_AMBIGUOUS")
        trade_id, row = matches[0]
        if (row.get("market_id"), row.get("side"), row.get("action")) != (
                intent.market, intent.side, intent.action):
            raise _Unresolved("HISTORY_CONFLICT")
        if any(row.get(name) is None for name in ("shares", "cost", "created_at")):
            raise _Unresolved("HISTORY_INSUFFICIENT")
        created = _timestamp_utc_key(row["created_at"])
        start, end = _key(before.started_utc), _key(after.position_read_utc)
        if not start <= created <= end:
            raise _Unresolved("OUTSIDE_OBSERVATION_WINDOW")
        if [tid for tid, _ in window_rows] != [trade_id]:
            raise _Unresolved("COMPETING_ACTIVITY" if any(tid != trade_id for tid, _ in window_rows)
                              else "OUTSIDE_OBSERVATION_WINDOW")
        # Position of this agent before the attempt, from the complete ledger
        # of the market. A row of the same side created after the bracket
        # start is either competing activity or later than the observation.
        derived = Fraction(0)
        for tid, f in market_rows:
            if tid == trade_id or f.get("side") != intent.side:
                continue
            if f.get("created_at") is None or f.get("shares") is None:
                raise _Unresolved("HISTORY_INSUFFICIENT")
            if _timestamp_utc_key(f["created_at"]) >= start:
                if _timestamp_utc_key(f["created_at"]) <= end:
                    raise _Unresolved("COMPETING_ACTIVITY")
                continue
            sign = 1 if f.get("action") == "buy" else -1 if f.get("action") == "sell" else None
            if sign is None:
                raise _Unresolved("HISTORY_INSUFFICIENT")
            derived += sign * Fraction(Decimal(f["shares"]))
        shares = Fraction(Decimal(row["shares"]))
        derived_after = derived + shares if intent.action == "buy" else derived - shares
        if derived < 0 or derived_after < 0:
            raise _Unresolved("POSITION_MISMATCH")
        observed = [(x.snapshot.holding, d) for x, d in ((before, derived), (after, derived_after))]
        if all(h is None for h, _ in observed):
            raise _Unresolved("POSITION_UNOBSERVED")
        if any(h is not None and h.value != d for h, d in observed):
            raise _Unresolved("POSITION_MISMATCH")
        if before.snapshot.balance is None or after.snapshot.balance is None:
            raise _Unresolved("BALANCE_UNOBSERVED")
        texts = [_decimal_text(v) for v in (derived, derived_after, before.snapshot.balance.value,
                                            after.snapshot.balance.value)]
        if any(t is None for t in texts):
            raise _Unresolved("ACCOUNTING_NOT_DECIMAL")
        requested = Decimal(intent.quantity)
        complete = (Decimal(row["cost"]) == requested if intent.action == "buy"
                    else Decimal(row["shares"]) == requested)
        ledger = {"market_rows": len(market_rows), "window_rows": len(window_rows),
                  "window": [since, until], "row": {"id_sha256": ref(trade_id), **{
                      k: row[k] for k in ("market_id", "side", "action", "shares", "cost", "created_at")}}}
        ledger_sha = hashlib.sha256(canonical(ledger).encode("ascii")).hexdigest()
        binding = FillBinding(self.pin, operation, intent_sha, trade_id)
        observation = FillObservation(
            binding, "sim", intent.market, intent.side, intent.action, row["shares"], row["cost"],
            SIM_FEE, texts[0], texts[1], texts[2], texts[3], ledger_sha,
            "filled" if complete else "partial", ledger_occurrences=1)
        try:
            fill = reconcile_fill(intent, binding, observation)
        except ProviderError:
            raise _Unresolved("ACCOUNTING_MISMATCH") from None
        shares_dec = Decimal(row["shares"])
        record = {
            "schema": "sim-reconciliation-v1", "lane": self.lane,
            "evidence_class": "local_sim_reconciliation_" + ("fixture" if self.fixture else "provider_read"),
            "build_sha": self.evidence.sha, "operation": operation, "intent_sha256": intent_sha,
            "journal_scope_sha256": self.journal.scope, "reference": kind, "receipt_digest": digest,
            "before_ref": inputs["before_ref"],
            "after_bounds_utc": [t.isoformat() for t in (after.started_utc, after.balance_read_utc,
                                                         after.position_read_utc)],
            "after_balance": texts[3],
            "after_holding": None if after.snapshot.holding is None else _decimal_text(after.snapshot.holding.value),
            "ledger": ledger, "ledger_sha256": ledger_sha,
            "position_before": texts[0], "position_after": texts[1],
            "position_basis": ["snapshot" if h is not None else "complete_ledger" for h, _ in observed],
            "fee_sim": SIM_FEE, "fee_source": SIM_FEE_SOURCE,
            "execution_status": observation.execution_status, "complete_request": fill.complete_request,
            "derived_avg_price": {"label": "DERIVED", "value": format(Decimal(row["cost"]) / shares_dec, "f")}
            if shares_dec > 0 else None,
            "fill_digest": fill.digest, "retry_permitted": False,
        }
        return fill, observation, record
