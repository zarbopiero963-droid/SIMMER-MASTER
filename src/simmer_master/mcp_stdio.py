"""SIMMER MASTER STDIO gateway; JSON-RPC transport uses the pinned MCP SDK."""
from __future__ import annotations

from simmer_master.mcp import sdk_compat

import argparse
from decimal import Decimal
import hashlib
import hmac
import json
import stat
import sqlite3
import os
import re
from pathlib import Path
from .mcp.request_context import correlation_id

import anyio
from mcp import types

from .mcp.registry import Registry, canonical, pack
from .mcp.resources import register as register_resources
from .mcp.stdio import enabled, serve
from .mcp import sdk_adapter_status
from .adapters.sdk_read import GuardedSdkRouteReads
from .catalog import CATALOG_DISPATCH, CatalogReads
from . import sim_catalog_contract
from .sim_catalog_scope import SimCatalogScope
from .sim_catalog_scan import SimCatalogScan
from .sim_catalog_recovery import SimCatalogRecovery
from .sim_catalog_observations import SimCatalogObservations
from .sim_catalog_history_archive import SimCatalogHistoryArchive
from .sim_catalog_history_store import SimCatalogHistoryStore
from .sim_catalog_venue_book import SimVenueBook
from . import sim_catalog_venue_book_contract as venue_book_contract
from . import sim_catalog_book_archive_contract as local_book_contract
from .sim_catalog_book_archive import SimCatalogBookArchive
from .rest_reads import ProviderError, SimmerRestReads
from .storage.journal import Journal, OP, SCOPE
from .storage.profile import open_profile_journal, select_namespace
from .storage.sim_accounting_receipts import (read_accounting, read_accounting_index,
                                               write_accounting, write_accounting_index)
from .ops.replay_worker import ReplayWorker, TOOL as AUTOMATION_TOOL
from .portfolio import PORTFOLIO_DISPATCH, PortfolioReads, _timestamp_utc_key, safe_position_ref
from .policy import sim_trade_window, validate_sim_trade_market
from .risk.reads import RISK_DISPATCH, RiskReads
from .events.alerts import AlertReads, EVENT_DISPATCH, LOCAL_EVENTS
from .events.feed import EventFeed
from .agents import AgentViews, AGENT_DISPATCH, LOCAL_TOOL as LOCAL_AGENT_TOOL
from .replay.tools import ReplayTools, REPLAY_DISPATCH, LOCAL_REPLAY
from .financial_policy import FinancialBoundaryError, deny_tool, require_sim_process
from .settlement_sim import (SimClose, SimExecutionAmounts, compare_sim_accounting,
                             decode_sim_accounting_receipt, observe_sim_accounting)
from .sim_monetary_units import Amount, Denomination, Unit
from .execution.dutching import ScorePreview
from .execution.orders import FixtureOrders
from .execution.batches import batch_preview
from .markets.correct_score import fixture_book
from .markets.score_provider import ScoreCatalogReads
from .execution.sim_kill_switch import AutomationKillSwitch
from .execution.sim_order import (AmbiguousOrder, Order, ProviderSimPost, SimOrders, SimPost,
                                  _reject_config_number, _unique_config_pairs, parse_sim_operator_config, ref)
from .execution.sim_preview import PreviewRejected, preview_fixture_order

DISPATCH = {
    "sm_get_health": "health",
    "sm_get_version_check": "version_check",
    "sm_agent_status": "agent_identity",
    "sm_briefing": "briefing",
}
ERRORS = {
    "VALIDATION_ERROR": "Arguments do not satisfy the read-only contract.",
    "BLOCKED_AUTHORIZATION": "The SIM read principal is not authorized.",
    "BLOCKED_PLAN": "This operation is not enabled for the verified plan.",
    "BLOCKED_PROVIDER_CONTRACT": "The provider response was not verified.",
    "RATE_LIMITED": "Provider or local read quota is exhausted.",
    "TIMEOUT": "The read timed out.",
    "UPSTREAM_UNAVAILABLE": "The provider is unavailable.",
    "POLICY_DENIED": "This operation is not enabled in the configured read scope.",
    "SCOPE_DENIED": "The requested scope is outside the configured read scope.",
    "AMBIGUOUS_COMMIT": "A SIM write attempt cannot be repeated. Check the local operation status.",
    "IDEMPOTENCY_CONFLICT": "The key is bound to another SIM instruction.",
    "SCHEMA_MISMATCH": "The provider projection did not match the frozen contract.",
}


class EvidenceStore:
    """Resolve receipts on local disk. A receipt is not an independent attestation."""

    def __init__(self, path: Path, sha: str, *, create=True):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("An exact build SHA is required")
        self.path = path
        self.sha = sha
        if create:
            self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.path.is_symlink() or self.path.stat().st_mode & 0o077:
                raise ValueError("Evidence directory must be private")
        else:
            info = self.path.lstat()
            if not (stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
                    and stat.S_IMODE(info.st_mode) == 0o700):
                raise ValueError("Evidence directory must be an existing private owner directory")

    def record(self, name, request_id, data, complete, *, fsync_directory=False):
        # Account values do not leave the current tool response; evidence holds
        # only a projection digest plus read scope, build and correlation ID.
        entry = {
            "build_sha": self.sha, "tool": name, "request_id": request_id,
            "projection_sha256": hashlib.sha256(canonical(data).encode()).hexdigest(),
            "complete": complete, "evidence_class": "local_provider_read_observation",
        }
        as_bytes = (canonical(entry) + "\n").encode()
        digest = hashlib.sha256(as_bytes).hexdigest()
        target, temp = self.path / (digest + ".json"), self.path / (request_id + ".tmp")
        try:
            fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(as_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
            if target.read_bytes() != as_bytes:
                raise OSError("Evidence readback mismatch")
            if fsync_directory:
                directory_fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
        finally:
            temp.unlink(missing_ok=True)
        return "sha256:" + digest


    def _sim_receipt_body(self, operation, intent_sha, receipt_ref, journal):
        if (type(journal) is not Journal or type(operation) is not str or OP.fullmatch(operation) is None
                or type(intent_sha) is not str or re.fullmatch(r"[a-f0-9]{64}", intent_sha) is None
                or type(receipt_ref) is not str or re.fullmatch(r"sha256:[a-f0-9]{64}", receipt_ref) is None
                or not journal.has_sim_attempt(operation, intent_sha)):
            raise ValueError("Invalid SIM acknowledgement binding")
        return {"evidence_class": "local_sim_provider_acknowledgement_unreconciled",
                "build_sha": self.sha, "operation_id": operation, "intent_sha256": intent_sha,
                "provider_receipt_ref": receipt_ref, "journal_scope_sha256": journal.scope}

    def record_sim_acknowledgement(self, *, operation, intent_sha, receipt_ref, journal):
        """Persist a redacted provider response reference, never a fill or a retry permit."""
        entry = self._sim_receipt_body(operation, intent_sha, receipt_ref, journal)
        raw = (canonical(entry) + "\n").encode()
        # Serialize owner-side publication, then atomically rename a single-link
        # file. A process killed after publication cannot leave the receipt
        # unreadable due to a second hard link. No existing receipt is replaced.
        import fcntl
        target = self.path / ("sim-ack-" + operation + ".json")
        temp = self.path / ("." + operation + "-" + os.urandom(8).hex() + ".tmp")
        directory_fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(directory_fd)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise ValueError("Invalid private directory for SIM acknowledgement")
            fcntl.flock(directory_fd, fcntl.LOCK_EX)
            existing = os.path.lexists(target)
            consistent = journal.bind_sim_acknowledgement(operation, intent_sha, receipt_ref[7:])
            if not consistent:
                raise OSError("SIM acknowledgement conflict")
            if not existing:
                fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temp, target)
                finally:
                    temp.unlink(missing_ok=True)
            if self.read_sim_acknowledgement(operation=operation, intent_sha=intent_sha,
                                             journal=journal) != entry:
                raise OSError("SIM acknowledgement conflict")
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return "sha256:" + hashlib.sha256(raw).hexdigest()

    def read_sim_acknowledgement(self, *, operation, intent_sha, journal):
        if type(operation) is not str or OP.fullmatch(operation) is None:
            raise ValueError("Invalid SIM acknowledgement lookup")
        fd = os.open(self.path / ("sim-ack-" + operation + ".json"),
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1 or not 1 <= info.st_size <= 1024):
                raise ValueError("Invalid private SIM acknowledgement file")
            raw = stream.read(1025)
            if len(raw) != info.st_size:
                raise ValueError("SIM acknowledgement size mismatch")
        try:
            data = json.loads(raw)
            expected = self._sim_receipt_body(operation, intent_sha, data.get("provider_receipt_ref"), journal)
            # Later builds may read receipts from earlier builds, while the
            # original build stays in the digest and cannot be overwritten.
            build = data.get("build_sha")
            if type(build) is not str or re.fullmatch(r"[a-f0-9]{40}", build) is None:
                raise ValueError()
            expected["build_sha"] = build
            if data != expected or raw != (canonical(expected) + "\n").encode():
                raise ValueError()
            if not journal.sim_acknowledgement_consistent(operation, expected["provider_receipt_ref"][7:]):
                raise ValueError()
            return expected
        except (ValueError, AttributeError, RecursionError):
            raise ValueError("Invalid SIM acknowledgement evidence") from None


    def capture_sim_accounting(self, *, phase, operation, intent, journal, portfolio):
        """Store a private observation bracketed by journal checks.

        PREPARED means no attempt had been consumed by the final check. The
        after phase requires a durable, scope-bound acknowledgement first.
        Neither the digest nor the journal establishes provider-side causality.
        """
        if (phase not in ("before", "after") or type(intent) is not Order
                or intent.dry_run is not False or type(journal) is not Journal):
            raise ValueError("An exact SIM accounting phase and intent are required")
        digest = hashlib.sha256(intent.wire()).hexdigest()

        def window():
            checkpoint = journal.sim_intent_checkpoint(operation, digest)
            if phase == "before" and checkpoint == (0, "PREPARED"):
                return checkpoint, None
            if phase == "after" and checkpoint == (1, "AMBIGUOUS"):
                return checkpoint, self.read_sim_acknowledgement(
                    operation=operation, intent_sha=digest, journal=journal)
            raise ValueError("SIM accounting observation is outside its journal phase")

        check = window()
        observation = observe_sim_accounting(portfolio, intent=intent, journal=journal)
        if window() != check:
            raise ValueError("SIM accounting phase changed during observation")
        snapshot = observation.snapshot
        entry = {"schema": "sim-accounting-checkpoint-v1", "phase": phase,
                 "journal_checkpoint": check[0], "ack": check[1],
                 "operation": operation, "intent_sha256": digest,
                 "scope_sha256": snapshot.scope_sha256, "position_ref": snapshot.position_ref,
                 "fixture": observation.fixture,
                 "bounds_utc": [time.isoformat() for time in (observation.started_utc,
                     observation.balance_read_utc, observation.position_read_utc)],
                 "balance": None if snapshot.balance is None else snapshot.balance.wire(),
                 "holding": None if snapshot.holding is None else snapshot.holding.wire()}
        entry.update(build_sha=self.sha, evidence_class=self._accounting_class(observation.fixture))
        evidence_ref = write_accounting(self.path, operation, phase, observation.fixture, entry)
        return observation, evidence_ref

    @staticmethod
    def _accounting_class(fixture):
        return "local_sim_accounting_fixture" if fixture else "local_sim_accounting_provider_read"

    def read_sim_accounting(self, *, phase, operation, intent, journal, fixture, receipt_ref):
        """Recover one private observation against its previously saved hash."""
        if (type(intent) is not Order or intent.dry_run is not False
                or type(journal) is not Journal or type(fixture) is not bool):
            raise ValueError("An exact SIM accounting intent and lane are required")
        digest = hashlib.sha256(intent.wire()).hexdigest()
        checkpoint = journal.sim_intent_checkpoint(operation, digest)
        if checkpoint is None:
            raise ValueError("No matching SIM accounting intent")
        receipt = read_accounting(self.path, operation, phase, fixture, receipt_ref)
        expected = {"schema": "sim-accounting-checkpoint-v1", "phase": phase,
                    "operation": operation, "intent_sha256": digest,
                    "scope_sha256": journal.scope, "fixture": fixture,
                    "evidence_class": self._accounting_class(fixture)}
        if phase == "before":
            expected.update(journal_checkpoint=[0, "PREPARED"], ack=None)
        elif checkpoint[0] >= 1:
            expected.update(journal_checkpoint=[1, "AMBIGUOUS"], ack=self.read_sim_acknowledgement(
                operation=operation, intent_sha=digest, journal=journal))
        else:
            raise ValueError("No matching SIM accounting attempt")
        if any(receipt.get(key) != value for key, value in expected.items()):
            raise ValueError("SIM accounting receipt binding mismatch")
        return receipt


    def read_sim_accounting_pair(self, *, operation, intent, journal, pin, fixture,
                                 before_ref, after_ref):
        """Return ordered, typed observations, never a confirmation or retry permit."""
        if (type(journal) is not Journal or type(pin) is not str or SCOPE.fullmatch(pin) is None
                or hashlib.sha256(("sim/local/v1:" + pin).encode("ascii")).hexdigest() != journal.scope
                or type(intent) is not Order or intent.market is None
                or intent.side not in ("yes", "no") or intent.action not in ("buy", "sell")):
            raise ValueError("An exact SIM accounting position and scope are required")
        validate_sim_trade_market(intent.market)
        position = safe_position_ref(pin, intent.market, intent.side)
        records = [self.read_sim_accounting(phase=phase, operation=operation, intent=intent,
                                           journal=journal, fixture=fixture, receipt_ref=ref)
                   for phase, ref in (("before", before_ref), ("after", after_ref))]
        before, after = [decode_sim_accounting_receipt(record, expected_position=position)
                         for record in records]
        if before.position_read_utc >= after.started_utc:
            raise ValueError("SIM accounting observations overlap or are out of order")
        return before, after


    def _sim_accounting_index_binding(self, operation, intent, journal, fixture):
        if (type(intent) is not Order or intent.dry_run is not False
                or type(journal) is not Journal or type(fixture) is not bool):
            raise ValueError("An exact SIM accounting index scope is required")
        digest = hashlib.sha256(intent.wire()).hexdigest()
        ack = self.read_sim_acknowledgement(operation=operation, intent_sha=digest, journal=journal)
        return {"schema": "sim-accounting-index-v1", "operation": operation,
                "intent_sha256": digest, "journal_scope_sha256": journal.scope,
                "fixture": fixture,
                "ack_ref": "sha256:" + hashlib.sha256((canonical(ack) + "\n").encode()).hexdigest()}

    def index_sim_accounting_pair(self, *, operation, intent, journal, pin, fixture,
                                  before_ref, after_ref):
        """Keep two observed receipt digests together, without exposing them via MCP."""
        binding = self._sim_accounting_index_binding(operation, intent, journal, fixture)
        self.read_sim_accounting_pair(operation=operation, intent=intent, journal=journal, pin=pin,
                                      fixture=fixture, before_ref=before_ref, after_ref=after_ref)
        return write_accounting_index(self.path, operation, fixture,
                                      dict(binding, before_ref=before_ref, after_ref=after_ref))

    def reopen_indexed_sim_accounting(self, *, operation, intent, journal, pin, fixture):
        """Read a private index and revalidate both preimages against stored hashes."""
        binding = self._sim_accounting_index_binding(operation, intent, journal, fixture)
        entry = read_accounting_index(self.path, operation, fixture)
        before_ref, after_ref = entry.get("before_ref"), entry.get("after_ref")
        if (entry.get("fixture") is not fixture
                or entry != dict(binding, before_ref=before_ref, after_ref=after_ref)):
            raise ValueError("SIM accounting index binding mismatch")
        return self.read_sim_accounting_pair(operation=operation, intent=intent, journal=journal,
                                             pin=pin, fixture=fixture,
                                             before_ref=before_ref, after_ref=after_ref)


    def observe_sim_trade_reference(self, *, operation, intent, journal, portfolio, since, until):
        """Read one bounded SIM history page for a previously recorded acknowledgement.

        A match is correlation only. This never updates the journal, confirms an
        execution, reconciles accounting, or authorizes another write.
        """
        status, _, _, _, _ = self._sim_trade_reference(operation=operation, intent=intent, journal=journal,
                                                 portfolio=portfolio, since=since, until=until)
        return status

    def _sim_trade_reference(self, *, operation, intent, journal, portfolio, since, until):
        if (type(intent) is not Order or intent.dry_run is not False
                or type(journal) is not Journal or type(portfolio) is not PortfolioReads
                or type(portfolio.client) is not SimmerRestReads):
            raise ValueError("A scoped SIM acknowledgement and portfolio are required")
        pin = portfolio.client._sim_pin
        if type(pin) is not str or journal.scope != hashlib.sha256(
                ("sim/local/v1:" + pin).encode("ascii")).hexdigest():
            raise ValueError("SIM history and journal scopes differ")
        if sim_trade_window(since, until) is None:
            raise ValueError("A bounded SIM history window is required")
        validate_sim_trade_market(intent.market)
        if intent.market is None:
            raise ValueError("A SIM history market is required")
        digest = hashlib.sha256(intent.wire()).hexdigest()
        receipt = self.read_sim_acknowledgement(operation=operation, intent_sha=digest, journal=journal)
        feed = portfolio.trades(venue="sim", page_size=50, since=since, until=until, market_id=intent.market)
        complete = not feed["page"]["truncated"]
        matched, other_position_times = None, []
        for row in feed["records"]:
            observed = ref(("simmer-sim-trade:" + row["record_id"]).encode("ascii"))
            fields = {f["field_id"]: f["value"] for f in row["fields"]}
            if not hmac.compare_digest(observed, receipt["provider_receipt_ref"]):
                if (fields["market_id"], fields["side"]) == (intent.market, intent.side):
                    other_position_times.append(_timestamp_utc_key(fields["created_at"]))
                continue
            if (fields["market_id"], fields["side"], fields["action"]) != (
                    intent.market, intent.side, intent.action):
                raise ValueError("SIM history conflicts with the acknowledged intent")
            shares = fields.get("shares")
            if shares is None:
                matched = "insufficient_history_quantity", None, fields["created_at"]
                continue
            quantity = Decimal(shares)
            if quantity <= 0 or (intent.action == "sell" and quantity > Decimal(intent.quantity)):
                raise ValueError("SIM history quantity conflicts with the acknowledged intent")
            matched = "matching_trade_reference", shares, fields["created_at"]
        if not complete:
            matched = "history_page_incomplete", None, None
        elif matched is None:
            matched = "not_observed_in_window", None, None
        return (*matched, complete, tuple(other_position_times))

    def compare_sim_trade_observations(self, *, operation, intent, journal, portfolio,
                                       fixture, before_ref, after_ref, since, until):
        """Read-only check of correlated SIM position deltas; no fill verdict."""
        pin = self._sim_history_lane_pin(portfolio, fixture)
        before, after = self.read_sim_accounting_pair(operation=operation, intent=intent,
            journal=journal, pin=pin, fixture=fixture, before_ref=before_ref, after_ref=after_ref)
        return self._compare_sim_history(operation, intent, journal, portfolio, fixture,
                                         before, after, since, until)

    def compare_indexed_sim_trade_observations(self, *, operation, intent, journal, portfolio,
                                               fixture, since=None, until=None):
        """Reopen the private index first, then compare with one scoped history page."""
        pin = self._sim_history_lane_pin(portfolio, fixture)
        before, after = self.reopen_indexed_sim_accounting(operation=operation, intent=intent,
            journal=journal, pin=pin, fixture=fixture)
        if since is None and until is None:
            from datetime import timedelta, timezone
            def utc_second(value):
                return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            since = utc_second(before.started_utc)
            until = utc_second(after.position_read_utc + timedelta(seconds=1))
        return self._compare_sim_history(operation, intent, journal, portfolio, fixture,
                                         before, after, since, until)

    @staticmethod
    def _sim_history_lane_pin(portfolio, fixture):
        if (type(portfolio) is not PortfolioReads or type(portfolio.client) is not SimmerRestReads
                or type(fixture) is not bool or fixture != portfolio.client.fixture_mode):
            raise ValueError("A matching SIM accounting and history lane is required")
        return portfolio.client._sim_pin

    def _compare_sim_history(self, operation, intent, journal, portfolio, fixture,
                             before, after, since, until):
        window = sim_trade_window(since, until)
        if window is None or not (
            window[0] <= before.balance_read_utc <= before.position_read_utc
            < after.started_utc <= after.position_read_utc <= window[1]
        ):
            raise ValueError("The SIM history window must cover both position read boundaries")
        status, shares, created, complete, other_times = self._sim_trade_reference(operation=operation, intent=intent,
            journal=journal, portfolio=portfolio, since=since, until=until)
        between = position = position_zero = None
        def key(stamp):
            return stamp.replace(microsecond=0), stamp.microsecond * 1000

        lower, upper = key(before.position_read_utc), key(after.started_utc)
        if created is not None:
            between = lower <= _timestamp_utc_key(created) <= upper
        position_status = "not_comparable"
        if not complete:
            position_status = "history_page_incomplete"
        elif between and any(
            key(before.balance_read_utc) <= other <= key(after.position_read_utc) for other in other_times
        ):
            position_status = "competing_position_trades"
        elif shares is not None and between:
            position_status = "compared"
            position_ref = before.snapshot.position_ref
            quantity = Amount.from_decimal(shares, Denomination(Unit.OUTCOME_SHARES, position_ref))
            # The existing trade-row cost has no qualified gross/net semantics
            # and there is no observed charged fee. Do not derive either.
            movement = SimExecutionAmounts(journal.scope, position_ref, intent.action, quantity, None, None)
            position = compare_sim_accounting(before.snapshot, after.snapshot, movement).position_matches
            if intent.action == "sell" and position is True:
                position_zero = after.snapshot.holding.value == 0
        return {"history_status": status, "timestamp_between_local_reads": between,
                "position_matches": position, "position_comparison_status": position_status,
                "position_zero_observed": position_zero, "balance_matches": None, "fixture": fixture}


def _sim_accounting_warning(comparison):
    reason = comparison["position_comparison_status"]
    if reason == "compared":
        matched = comparison["position_matches"]
        reason = "matched" if matched is True else "mismatch" if matched is False else "not_comparable"
        zero = comparison["position_zero_observed"]
        if zero is True:
            reason += " (explicit zero in post-SELL position snapshot)"
        elif zero is False:
            reason += " (nonzero residual in post-SELL position snapshot)"
    return "SIM ledger position: " + reason


STATUS_TOOL = "sm_operation_status"
SIM_TOOL = "sm_sim_order"
SIM_CLOSE = "sm_sim_close_position"
SCORE_TOOL = "sm_correct_score_catalog"
DUTCH_TOOL = "sm_sim_dutch_order"
ORDER_DISPATCH = {"sm_get_orders_open":"open", "sm_delete_orders_order_id":"cancel_preview",
                  "sm_delete_orders":"review_only", "sm_delete_markets_market_id_orders":"review_only",
                  "sm_sim_batch":"batch_preview"}


def _local_recovery_allowed(check, operation_id):
    from .mcp.admin import AdminDenied
    try:
        return check(operation_id)
    except (AdminDenied, OSError, sqlite3.Error):
        return False


def local_status(journal, operation_id):
    values = journal.operation_status(operation_id)
    row = {"record_id": operation_id, "fields": [
        {"field_id": k, "kind": "null" if v is None else "integer" if type(v) is int else "string",
         "value": v, "unit": None} for k, v in values.items()
    ]}
    return {"schema_id": "project-operation-status-v1", "records": [row], "result": None,
            "page": {"mode": "none", "limit": 1, "offset": None, "next_cursor": None,
                     "total": 1, "truncated": False}, "status": "available"}


def build_server(reads, *, evidence=None, catalog=None, journal=None, sim_orders=None, sim_fixture=False,
                 portfolio=None, sim_close=None, score_preview=None, fixture_orders=None, risk=None, events=None, agents=None, replay=None,
                 gateway_transport="stdio", automation=None, score_catalog=None, tool_scope=None,
                 sim_accounting_enabled=False, sdk_status_enabled=False, sim_catalog_page_enabled=False, sim_catalog_scan_enabled=False, sim_catalog_recovery_key=None, sim_market_observation_enabled=False, sim_market_history_archive=None, sim_venue_book_enabled=False, sim_market_book_archive=None, local_admin_gate=None):
    authentic = isinstance(reads, SimmerRestReads) and not reads.fixture_mode
    if authentic and evidence is None:
        raise ValueError("Authentic reads require a locally resolvable evidence store")
    venue_tool = "sm_public_venue_leaderboard"
    sdk_agent_tool = "sm_public_sdk_agent_leaderboard"
    featured_tool = "sm_public_featured_skill_weather"
    catalog_names = set(CATALOG_DISPATCH)
    raw, scopes = [], {}

    def add_scope(scope, contracts):
        for contract in contracts:
            raw.append(contract)
            scopes[contract["name"]] = scope

    add_scope("base", pack("pr02"))
    dispatch = dict(DISPATCH)
    if type(sdk_status_enabled) is not bool:
        raise ValueError("Invalid trusted diagnostic configuration")
    if sdk_status_enabled and gateway_transport != "stdio":
        raise ValueError("SDK adapter status is local STDIO only")
    if sdk_status_enabled:
        # Project-only diagnostic; it must not be added to the provider
        # dispatch set or gain network annotations/evidence.
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        states = baseline["outputSchema"]["oneOf"]
        error_schema, = (v for v in states
                         if v.get("properties", {}).get("status") == {"const": "error"})
        add_scope("sdk_status", [sdk_adapter_status.contract(error_schema)])
        dispatch[sdk_adapter_status.TOOL_NAME] = "local_sdk_adapter_status"
    local_sdk_initialized = (sdk_status_enabled and type(reads) is SimmerRestReads
                             and type(reads._sdk_reads) is GuardedSdkRouteReads)
    if any(type(flag) is not bool for flag in (sim_catalog_page_enabled, sim_catalog_scan_enabled, sim_market_observation_enabled, sim_venue_book_enabled)):
        raise ValueError("Invalid trusted catalogue configuration")
    recovery_enabled = sim_catalog_recovery_key is not None
    if recovery_enabled and (type(sim_catalog_recovery_key) is not bytes or len(sim_catalog_recovery_key) != 32
                             or type(reads) is not SimmerRestReads or not reads._sim_pin):
        raise ValueError("SIM catalogue recovery requires an exact owner key and pinned agent.")
    if (sim_catalog_page_enabled or sim_catalog_scan_enabled or recovery_enabled or sim_market_observation_enabled or sim_venue_book_enabled) and gateway_transport != "stdio":
        raise ValueError("Explicit SIM catalogue requires local STDIO")
    scoped_sim_catalogue = SimCatalogScope(reads) if sim_catalog_page_enabled or sim_catalog_scan_enabled or recovery_enabled or sim_market_observation_enabled else None
    sim_catalog_page = scoped_sim_catalogue if sim_catalog_page_enabled else None
    sim_catalog_scan = SimCatalogScan(scoped_sim_catalogue) if sim_catalog_scan_enabled else None
    if sim_catalog_page_enabled:
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_catalog_page", [sim_catalog_contract.contract(baseline)])
        dispatch[sim_catalog_contract.TOOL_NAME] = "page"
    if sim_catalog_scan_enabled:
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_catalog_scan", [sim_catalog_contract.scan_contract(baseline)])
        dispatch[sim_catalog_contract.SCAN_TOOL_NAME] = "scan"
    sim_catalog_recovery = None
    if recovery_enabled:
        # Even if the operator reuses a key file, checkpoints are scoped to this identity.
        scoped_key = hmac.new(sim_catalog_recovery_key, b"sim-recovery-owner-v1\0" +
                              reads._sim_pin.encode("ascii"), hashlib.sha256).digest()
        sim_catalog_recovery = SimCatalogRecovery(scoped_sim_catalogue, checkpoint_key=scoped_key)
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_catalog_recovery", [sim_catalog_contract.recovery_contract(baseline)])
        dispatch[sim_catalog_contract.RECOVERY_TOOL_NAME] = "run"
    sim_market_observation = None
    if sim_market_observation_enabled:
        sim_market_observation = SimCatalogObservations(reads)
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_market_observation", [sim_catalog_contract.observation_contract(baseline)])
        dispatch[sim_catalog_contract.OBSERVATION_TOOL_NAME] = "observe"
    if sim_market_history_archive is not None:
        if type(sim_market_history_archive) is not SimCatalogHistoryArchive or gateway_transport != "stdio":
            raise ValueError("The private market history archive requires local STDIO.")
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_history_archive", [sim_catalog_contract.local_history_contract(baseline)])
        dispatch[sim_catalog_contract.HISTORY_ARCHIVE_TOOL] = "range"
    if sim_market_book_archive is not None:
        if type(sim_market_book_archive) is not SimCatalogBookArchive or gateway_transport != "stdio":
            raise ValueError("The private market book archive requires local STDIO.")
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_book_archive", [local_book_contract.contract(baseline)])
        dispatch[local_book_contract.TOOL_NAME] = "read_range"
    sim_venue_book = None
    if sim_venue_book_enabled:
        sim_venue_book = SimVenueBook(reads)
        baseline = next(spec for spec in raw if spec["name"] == "sm_get_health")
        add_scope("sim_venue_book", [venue_book_contract.contract(baseline)])
        dispatch[venue_book_contract.TOOL_NAME] = "observe"
    if catalog is not None:
        if not isinstance(catalog, CatalogReads) or catalog.client is not reads:
            raise ValueError("Catalog must use the same scoped read transport")
        add_scope("catalog", pack("pr04"))
        dispatch.update(CATALOG_DISPATCH)
        if gateway_transport == "streamable-http" and tool_scope and venue_tool in tool_scope:
            template = next(tool for tool in raw if tool["name"] == "sm_leaderboards")
            add_scope("http_explicit_catalog", [dict(template, name=venue_tool, description="Public venue leaderboard metrics (agent entries only).",
                            inputSchema={"type":"object", "additionalProperties":False, "required":["venue"],
                                         "properties":{"venue":{"enum":["polymarket","kalshi"]},
                                                       "limit":{"type":"integer","minimum":1,"maximum":50}}})])
            dispatch[venue_tool] = "venue_leaderboard"
            catalog_names.add(venue_tool)
        if gateway_transport == "streamable-http" and tool_scope and sdk_agent_tool in tool_scope:
            template = next(tool for tool in raw if tool["name"] == "sm_leaderboards")
            add_scope("http_explicit_catalog", [dict(template, name=sdk_agent_tool, description="Public simulated SDK-agent leaderboard metrics. No identities.",
                            inputSchema={"type":"object", "additionalProperties":False,
                                         "properties":{"limit":{"type":"integer","minimum":1,"maximum":50}}})])
            dispatch[sdk_agent_tool] = "sdk_agent_leaderboard"
            catalog_names.add(sdk_agent_tool)
        if gateway_transport == "streamable-http" and tool_scope and featured_tool in tool_scope:
            template = next(tool for tool in raw if tool["name"] == "sm_leaderboards")
            add_scope("http_explicit_catalog", [dict(template, name=featured_tool,
                            description="Observe the public weather featured-skill route without exposing its untyped contents.",
                            inputSchema={"type":"object","additionalProperties":False,"properties":{}})])
            dispatch[featured_tool] = "featured_skill_weather"
            catalog_names.add(featured_tool)
    if journal is not None:
        if not isinstance(journal, Journal):
            raise ValueError("An exact scoped journal is required")
        add_scope("journal", pack("pr05"))
        dispatch[STATUS_TOOL] = "operation_status"
    if sim_fixture and sim_orders is not None:
        raise ValueError("SIM fixture and provider lanes cannot coexist")
    if sim_orders is not None and (type(sim_orders) is not SimOrders or evidence is None
                                  or sim_orders.journal is not journal
                                  or type(sim_orders.post) not in (SimPost, ProviderSimPost)):
        raise ValueError("SIM order adapter requires the same scoped journal and evidence")
    provider_sim_orders = sim_orders is not None and type(sim_orders.post) is ProviderSimPost
    if type(sim_accounting_enabled) is not bool or sim_accounting_enabled and (
            not provider_sim_orders or sim_fixture or type(portfolio) is not PortfolioReads
            or portfolio.client is not reads):
        raise ValueError("SIM accounting requires the scoped provider SIM write profile")
    if provider_sim_orders:
        if gateway_transport != "stdio" or type(reads) is not SimmerRestReads or not authentic:
            raise ValueError("Provider SIM orders require the scoped local owner profile")
        if (type(sim_orders.pin) is not str or reads._sim_pin != sim_orders.pin
                or type(sim_orders.api_key) is not str or type(reads._api_key) is not str
                or not hmac.compare_digest(reads._api_key.encode(), sim_orders.api_key.encode())):
            raise ValueError("Provider SIM order and read identities must match")
        expected_scope = hashlib.sha256(("sim/local/v1:" + sim_orders.pin).encode("ascii")).hexdigest()
        if type(journal) is not Journal or journal.scope != expected_scope or type(evidence) is not EvidenceStore:
            raise ValueError("Provider SIM orders require dedicated durable journal and evidence")
        # Establish local authorization before an authenticated provider read.
        permit, grant = sim_orders.permit, sim_orders.strategy_grant
        has_intent = type(permit) is Order and not permit.dry_run and grant is None
        has_strategy = permit is None and type(grant) is tuple and len(grant) == 2 and all(
            type(value) is str and value for value in grant
        )
        if not callable(sim_orders.identity) or not (has_intent or has_strategy):
            raise ProviderError("BLOCKED_AUTHORIZATION", "An explicit SIM intent or strategy grant is required.",
                                phase="local_preflight")
        # No tool registration before the provider capability is verified.
        sim_orders.post.require_lane(sim_orders.pin, sim_orders.api_key)
    if sim_fixture or sim_orders is not None:
        add_scope("sim_fixture" if sim_fixture else "sim_order", pack("pr06"))
        dispatch[SIM_TOOL] = "sim_order"
    if sim_close is not None and (type(sim_close) is not SimClose or portfolio is None
                                  or sim_orders is None or sim_close.portfolio is not portfolio
                                  or sim_close.orders is not sim_orders):
        raise ValueError("SIM cashout requires the same portfolio and order scopes")
    if portfolio is not None:
        if type(portfolio) is not PortfolioReads or portfolio.client is not reads:
            raise ValueError("Portfolio must use the same scoped read transport")
        add_scope("portfolio", pack("pr07"))
        dispatch.update(PORTFOLIO_DISPATCH)
        dispatch[SIM_CLOSE] = "close"
    if score_preview is not None:
        if type(score_preview) is not ScorePreview or score_preview.journal is not journal:
            raise ValueError("Score preview requires the same scoped journal")
        add_scope("score_preview", pack("pr08"))
        dispatch.update({SCORE_TOOL:"catalog",DUTCH_TOOL:"preview"})
    if score_catalog is not None:
        if type(score_catalog) is not ScoreCatalogReads or score_catalog.base is not catalog or score_preview is not None:
            raise ValueError("Selected Score reads require the same catalog and no fixture preview.")
        spec = next(tool for tool in pack("pr08") if tool["name"] == SCORE_TOOL)
        spec["description"] = "Read a bounded list of explicit score candidates; no event discovery, payout proof, quote or order."
        spec["inputSchema"]["properties"].update({
            "market_ids": {"type": "array", "minItems": 2, "maxItems": 20, "uniqueItems": True,
                           "items": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$"}},
            "venue": {"enum": ["polymarket", "kalshi"]},
        })
        spec["inputSchema"]["required"].append("market_ids")
        add_scope("score_catalog", [spec])
        dispatch[SCORE_TOOL] = "catalog"
    if fixture_orders is not None:
        if type(fixture_orders) is not FixtureOrders or fixture_orders.journal is not journal:
            raise ValueError("Order fixtures require the same isolated journal")
        add_scope("fixture_orders", pack("pr09"))
        dispatch.update(ORDER_DISPATCH)
    if risk is not None:
        if type(risk) is not RiskReads or risk.client is not reads:
            raise ValueError("Risk reads require the same scoped transport")
        add_scope("risk", pack("pr10"))
        dispatch.update(RISK_DISPATCH)
    if events is not None:
        if type(events) is not AlertReads or events.client is not reads:
            raise ValueError("Events require the same scoped transport")
        add_scope("events", pack("pr11"))
        dispatch.update(EVENT_DISPATCH)
    if agents is not None:
        if type(agents) is not AgentViews:
            raise ValueError("Exact local agent views required")
        add_scope("agents", pack("pr12"))
        dispatch.update(AGENT_DISPATCH)
    if replay is not None:
        if type(replay) is not ReplayTools or replay.client is not reads:
            raise ValueError("Exact replay tools required")
        add_scope("replay", pack("pr14"))
        dispatch.update(REPLAY_DISPATCH)
    if automation is not None:
        if type(automation) is not ReplayWorker or gateway_transport != "stdio":
            raise ValueError("Offline replay status requires the isolated STDIO owner lane")
        add_scope("automation", pack("pr17"))
        dispatch[AUTOMATION_TOOL] = "projection"
    effects = {}
    if sim_fixture:
        effects[SIM_TOOL] = (True, False, False)  # pure preview
    elif sim_orders is not None:
        effects[SIM_TOOL] = (False, True, provider_sim_orders)
    if sim_close is not None:
        effects[SIM_CLOSE] = (False, True, provider_sim_orders)
    for name in ({DUTCH_TOOL, "sm_sim_batch", "sm_delete_orders_order_id"} & dispatch.keys()):
        effects[name] = (False, True, False)  # isolated journal/fixture state
    if authentic:
        network = (set(DISPATCH) | catalog_names | set(PORTFOLIO_DISPATCH) | set(RISK_DISPATCH)
                   | set(EVENT_DISPATCH) | {"sm_skill_catalog", sim_catalog_contract.TOOL_NAME, sim_catalog_contract.SCAN_TOOL_NAME, sim_catalog_contract.RECOVERY_TOOL_NAME, sim_catalog_contract.OBSERVATION_TOOL_NAME, venue_book_contract.TOOL_NAME}) - {SIM_CLOSE} - set(LOCAL_EVENTS)
        for name in network & dispatch.keys():
            effects[name] = (True, False, True)  # conservative for blocked reads
    registry = Registry(raw, dispatch, effects=effects, scopes=scopes,
                        transport=gateway_transport, authorized_scope=tool_scope)
    dispatch = registry.dispatch
    from .mcp.admin import LegacyDiagnosticsGate, OperationalGate
    if provider_sim_orders and sim_orders.strategy_grant is not None and type(local_admin_gate) is not OperationalGate:
        raise ValueError("Provider SIM strategy requires the operational admin binding")
    if local_admin_gate is not None:
        if gateway_transport != "stdio" or type(local_admin_gate) not in (LegacyDiagnosticsGate, OperationalGate):
            raise ValueError("Administrative binding is reserved for local STDIO")
        if type(local_admin_gate) is LegacyDiagnosticsGate and (authentic or sdk_adapter_status.TOOL_NAME not in dispatch):
            raise ValueError("Diagnostic binding requires the offline diagnostic profile")
        if type(local_admin_gate) is OperationalGate and (
                sim_fixture or type(sim_orders) is not SimOrders or sim_orders.pin != local_admin_gate.scope["agent"]
                or (sim_orders.strategy_grant[0] if sim_orders.strategy_grant else "manual") != local_admin_gate.scope["strategy"]):
            raise ValueError("Operational binding must match the configured SIM lane")
    server = sdk_compat.new_server("simmer-master", version="0.2.0")
    if local_admin_gate is None:
        register_resources(server, registry, transport=gateway_transport)

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [tool for tool in registry.tools()
                if local_admin_gate is None or local_admin_gate.allows(tool.name)]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, arguments):
        request_id = correlation_id()

        def error(code, retry=None):
            details = {"code": code, "message": ERRORS[code]}
            if type(retry) is int and 0 <= retry <= 86_400_000:
                details["retry_after_ms"] = retry
            return {"status": "error", "request_id": request_id, "error": details}

        from .mcp.admin import AdminDenied, OperationalGate
        operation_policy = None
        if type(local_admin_gate) is OperationalGate and name in dispatch and not deny_tool(name):
            try:
                operation_policy = (local_admin_gate.recovery_allowed if name == STATUS_TOOL
                                    else local_admin_gate.pin(name))
            except (AdminDenied, OSError, sqlite3.Error):
                pass

        if deny_tool(name) or name not in dispatch:
            result = error("POLICY_DENIED")
        elif (type(local_admin_gate) is OperationalGate and operation_policy is None
              or local_admin_gate is not None and type(local_admin_gate) is not OperationalGate
              and not local_admin_gate.allows(name)):
            result = error("SCOPE_DENIED")
        elif not registry.accepts(name, "inputSchema", arguments):
            result = error("VALIDATION_ERROR")
        elif name == STATUS_TOOL and operation_policy is not None and not _local_recovery_allowed(
                operation_policy, arguments["operation_id"]):
            result = error("SCOPE_DENIED")
        elif name == sdk_adapter_status.TOOL_NAME:
            result = sdk_adapter_status.projection(request_id, initialized=local_sdk_initialized)
        elif name in ORDER_DISPATCH:
            try:
                fn = (lambda: batch_preview(journal,**arguments)) if name=="sm_sim_batch" else (
                    lambda: getattr(fixture_orders,dispatch[name])(**arguments))
                data = await anyio.to_thread.run_sync(fn)
                preview = name!="sm_get_orders_open"
                result = {"status":"preview" if preview else "partial",
                          "request_id":request_id,"source":"local_fixture",
                          "data":data,"complete":preview,
                          "warnings":["SIM fixture only. No provider order or proof of TIF support."],
                          "provenance":"fixture","schema_revision":"v3.1"}
            except ProviderError as exc:
                result = error(exc.code if exc.code in ERRORS else "UPSTREAM_UNAVAILABLE")
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        elif name in {SCORE_TOOL,DUTCH_TOOL}:
            try:
                if score_catalog is not None:
                    data = await anyio.to_thread.run_sync(lambda: score_catalog.catalog(**arguments))
                    result = {"status":"partial","request_id":request_id,
                              "source":"local_fixture","data":data,"complete":False,
                              "warnings":["Selected metadata only. No completeness, settlement rules or executable quote."],
                              "provenance":"fixture","schema_revision":"v3.1"}
                    if authentic and registry.accepts(name, "outputSchema", result):
                        result.update(source="simmer_rest", provenance="provider",
                                      evidence_ref=evidence.record(name, request_id, data, False))
                else:
                    data = await anyio.to_thread.run_sync(lambda: getattr(score_preview,dispatch[name])(**arguments))
                    complete = name == DUTCH_TOOL and data["plan"]["exhaustive"]
                    result = {"status":"preview" if name==DUTCH_TOOL else "partial",
                              "request_id":request_id,"source":"local_fixture",
                              "data":data,"complete":complete,
                              "warnings":["SIM preview only; no order, fill or guaranteed return."],
                              "provenance":"fixture","schema_revision":"v3.1"}
            except ProviderError as exc:
                result = error(exc.code if exc.code in ERRORS else "UPSTREAM_UNAVAILABLE")
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        elif name == SIM_CLOSE and sim_close is None:
            result = error("BLOCKED_AUTHORIZATION")
        elif name in {SIM_TOOL,SIM_CLOSE}:
            try:
                if sim_fixture:
                    result = preview_fixture_order(arguments, fixture_scope="fixture-mcp")
                else:
                    adapter = sim_close if name == SIM_CLOSE else sim_orders
                    def execute_sim():
                        admission = None
                        if operation_policy is not None:
                            from contextlib import contextmanager
                            @contextmanager
                            def admission(effect, operation=None):
                                try:
                                    with operation_policy(effect, operation):
                                        yield
                                except (AdminDenied, OSError, sqlite3.Error):
                                    raise ProviderError("SCOPE_DENIED", "SIM permission unavailable.", phase="local_preflight") from None
                        if not provider_sim_orders:
                            return (adapter.call(**arguments) if admission is None else adapter._call(arguments, admit=admission)), None
                        attempted = None
                        def before_claim(operation, intent):
                            nonlocal attempted
                            before_ref = None
                            if sim_accounting_enabled:
                                _, before_ref = evidence.capture_sim_accounting(
                                    phase="before", operation=operation, intent=intent,
                                    journal=journal, portfolio=portfolio)
                                # 102-B: bind the pre-claim observation durably, so a later
                                # read-only reconciliation can use it after a restart.
                                journal.record_sim_accounting_before(
                                    operation, hashlib.sha256(intent.wire()).hexdigest(), before_ref)
                            attempted = operation, intent, before_ref
                        return adapter._call(arguments, before_claim=before_claim, **({"admit": admission} if admission is not None else {})), attempted
                    data, attempted = await anyio.to_thread.run_sync(execute_sim)
                    complete = data["state"] == "filled"
                    status = "preview" if data["state"] == "preview" else "ok" if complete else "pending"
                    # Injected HTTP transports are fixtures even when they exercise
                    # the exact provider wire mapping.
                    is_fixture = not provider_sim_orders
                    result = {
                        "status": status, "request_id": request_id, "data": data,
                        "source": "local_fixture" if is_fixture else "simmer_rest",
                        "provenance": "fixture" if is_fixture else "provider",
                        "complete": complete,
                        "warnings": [] if complete else ["No independently reconciled fill is asserted."],
                        "schema_revision": "v3.1",
                    }
                    if not is_fixture:
                        try:
                            operation, intent, before_ref = attempted
                            if operation != data["legs"][0]["leg_ref"]:
                                raise ValueError("SIM acknowledgement operation mismatch")
                            result["evidence_ref"] = evidence.record_sim_acknowledgement(
                                operation=operation, intent_sha=hashlib.sha256(intent.wire()).hexdigest(),
                                receipt_ref=data["receipt_ref"], journal=journal)
                        except Exception:
                            # The order may already exist even if local evidence storage failed.
                            raise AmbiguousOrder(data["legs"][0]["leg_ref"]) from None
                        if sim_accounting_enabled:
                            try:
                                def capture_and_index():
                                    _, after_ref = evidence.capture_sim_accounting(
                                        phase="after", operation=operation, intent=intent,
                                        journal=journal, portfolio=portfolio)
                                    evidence.index_sim_accounting_pair(
                                        operation=operation, intent=intent, journal=journal,
                                        pin=sim_orders.pin, fixture=False, before_ref=before_ref,
                                        after_ref=after_ref)
                                await anyio.to_thread.run_sync(capture_and_index)
                            except Exception:
                                # The durable acknowledgement remains valid. Missing accounting
                                # evidence must not turn a pending write into a retry signal.
                                result["warnings"] = ["No independently reconciled fill is asserted; "
                                                      "post-attempt accounting evidence is unavailable."]
                            else:
                                def compare_history():
                                    return evidence.compare_indexed_sim_trade_observations(
                                        operation=operation, intent=intent, journal=journal,
                                        portfolio=portfolio, fixture=False)
                                try:
                                    comparison = await anyio.to_thread.run_sync(compare_history)
                                    result["warnings"].append(_sim_accounting_warning(comparison))
                                except Exception:
                                    result["warnings"].append("SIM ledger comparison unavailable or inconsistent.")
            except AmbiguousOrder as exc:
                result = error("AMBIGUOUS_COMMIT")
                if type(exc.operation_id) is str and OP.fullmatch(exc.operation_id):
                    result["error"]["message"] += " Operation: " + exc.operation_id
                if provider_sim_orders and exc.phase == "provider_response" and type(exc.status) is int:
                    result["error"]["message"] += f" Provider HTTP status: {exc.status}."
            except (ProviderError, PreviewRejected) as exc:
                result = error(exc.code if exc.code in ERRORS else "UPSTREAM_UNAVAILABLE",
                               getattr(exc, "retry_after_ms", None))
                if isinstance(exc, ProviderError) and exc.phase == "local_preflight":
                    result["error"]["message"] = "Local SIM write capability not qualified; no order sent."
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        else:
            try:
                # Exceptions and validation errors must not include raw args,
                # credentials, or upstream body (including through SDK errors).
                handler = (sim_catalog_page if name == sim_catalog_contract.TOOL_NAME
                           else sim_catalog_scan if name == sim_catalog_contract.SCAN_TOOL_NAME
                           else sim_catalog_recovery if name == sim_catalog_contract.RECOVERY_TOOL_NAME
                           else sim_market_observation if name == sim_catalog_contract.OBSERVATION_TOOL_NAME
                           else sim_market_history_archive if name == sim_catalog_contract.HISTORY_ARCHIVE_TOOL
                           else sim_market_book_archive if name == local_book_contract.TOOL_NAME
                           else sim_venue_book if name == venue_book_contract.TOOL_NAME
                           else catalog if name in catalog_names else portfolio if name in PORTFOLIO_DISPATCH
                           else risk if name in RISK_DISPATCH else events if name in EVENT_DISPATCH
                           else agents if name in AGENT_DISPATCH else replay if name in REPLAY_DISPATCH
                           else automation if name == AUTOMATION_TOOL else reads)
                is_local = name == STATUS_TOOL
                is_local_book = name == local_book_contract.TOOL_NAME
                data = await anyio.to_thread.run_sync(
                    lambda: local_status(journal, **arguments) if is_local
                    else getattr(handler, dispatch[name])(**arguments)
                )
                if name == sim_catalog_contract.TOOL_NAME:
                    data = {"schema_id": sim_catalog_contract.PROJECTION, **data}
                if name == sim_catalog_contract.SCAN_TOOL_NAME:
                    data = {"schema_id": sim_catalog_contract.SCAN_PROJECTION, **data}
                if name == sim_catalog_contract.RECOVERY_TOOL_NAME:
                    data = {"schema_id": sim_catalog_contract.RECOVERY_PROJECTION, **data}
                if name == sim_catalog_contract.OBSERVATION_TOOL_NAME:
                    data = {"schema_id": sim_catalog_contract.OBSERVATION_PROJECTION, **data}
                if name == sim_catalog_contract.HISTORY_ARCHIVE_TOOL:
                    data = {"schema_id": sim_catalog_contract.HISTORY_ARCHIVE_SCHEMA, **data}
                if name == venue_book_contract.TOOL_NAME:
                    data = {"schema_id": venue_book_contract.PROJECTION, **data}
                if is_local_book:
                    data = {"schema_id": local_book_contract.PROJECTION, **data}
                complete = not is_local_book and name != sim_catalog_contract.HISTORY_ARCHIVE_TOOL and name not in {sim_catalog_contract.TOOL_NAME, sim_catalog_contract.SCAN_TOOL_NAME, sim_catalog_contract.RECOVERY_TOOL_NAME, sim_catalog_contract.OBSERVATION_TOOL_NAME, venue_book_contract.TOOL_NAME} and name not in catalog_names and name not in PORTFOLIO_DISPATCH and name not in RISK_DISPATCH and name not in EVENT_DISPATCH and name not in AGENT_DISPATCH and name not in REPLAY_DISPATCH and name not in {"sm_briefing", "sm_get_version_check"} and (
                    name != "sm_agent_status" or data.get("tier") != "unknown"
                )
                result = {
                    "status": "ok" if complete else "partial",
                    "request_id": request_id,
                    "source": "local_fixture",
                    "data": data,
                    "complete": complete,
                    "warnings": [] if complete else ["Some upstream fields or completeness claims are not verified or exposed."],
                    "provenance": "fixture",
                    "schema_revision": "v3.1",
                }
                if name == sim_catalog_contract.TOOL_NAME:
                    result["warnings"] = ["One filtered page only; no full catalogue or tag taxonomy is asserted."]
                if name == sim_catalog_contract.SCAN_TOOL_NAME:
                    result["warnings"] = ["Observed filtered pages only; no stable snapshot, complete taxonomy or complete event outcomes."]
                if name == sim_catalog_contract.RECOVERY_TOOL_NAME:
                    result["warnings"] = ["Keep the signed checkpoint and receipts privately. Episodes are separate; no complete snapshot or removal is attested."]
                if name == sim_catalog_contract.OBSERVATION_TOOL_NAME:
                    result["warnings"] = ["SIM qualifies catalogue membership only. External observations are not quotes, provider fills or book depth."]
                if name == LOCAL_AGENT_TOOL:
                    result["warnings"] = ["Fixture accounting only; not a balance, entitlement or separate funds."]
                if name in LOCAL_REPLAY:
                    result["warnings"] = ["Offline data and virtual fills only; not a forecast or provider outcome."]
                if name in LOCAL_EVENTS:
                    result["warnings"] = ["Local evidence only; not a provider delivery or trade fill."]
                if name == AUTOMATION_TOOL:
                    result["warnings"] = ["Offline replay state only. No provider activity or attestation."]
                if name == venue_book_contract.TOOL_NAME:
                    result["warnings"] = ["Public external Polymarket levels only; not a SIM book, simultaneous snapshot, or guarantee of execution."]
                if name == sim_catalog_contract.HISTORY_ARCHIVE_TOOL:
                    result["warnings"] = ["Private local observations only. No upstream lookup or complete provider window."]
                if is_local_book:
                    result["warnings"] = ["Private local observations only. No provider lookup, liquidity or execution is implied."]
                if is_local or is_local_book or name in {"sm_events_replay", AUTOMATION_TOOL, sim_catalog_contract.HISTORY_ARCHIVE_TOOL} or (name in LOCAL_REPLAY and name != "sm_capabilities"):
                    # This digest identifies the local projection, not a provider receipt.
                    result.update(source="project", provenance="derived",
                                  evidence_ref="sha256:" + hashlib.sha256(canonical(data).encode()).hexdigest())
                # Validate the safe projection before writing provider evidence.
                if not registry.accepts(name, "outputSchema", result):
                    result = error("SCHEMA_MISMATCH")
                elif authentic and not is_local and not is_local_book and name not in {AUTOMATION_TOOL, sim_catalog_contract.HISTORY_ARCHIVE_TOOL} and name not in LOCAL_EVENTS and name != LOCAL_AGENT_TOOL and name not in LOCAL_REPLAY:
                    will_archive = name == sim_catalog_contract.OBSERVATION_TOOL_NAME and sim_market_history_archive is not None
                    will_archive_book = name == venue_book_contract.TOOL_NAME and sim_market_book_archive is not None
                    if will_archive or will_archive_book:
                        result["evidence_ref"] = await anyio.to_thread.run_sync(
                            lambda: evidence.record(name, request_id, data, complete, fsync_directory=True))
                    else:
                        result["evidence_ref"] = evidence.record(name, request_id, data, complete)
                    result["source"] = "project" if name in {"sm_positions_expiring", sim_catalog_contract.SCAN_TOOL_NAME, sim_catalog_contract.RECOVERY_TOOL_NAME, sim_catalog_contract.OBSERVATION_TOOL_NAME, venue_book_contract.TOOL_NAME} else "simmer_rest"
                    result["provenance"] = "derived" if name in {"sm_positions_expiring", sim_catalog_contract.SCAN_TOOL_NAME, sim_catalog_contract.RECOVERY_TOOL_NAME, sim_catalog_contract.OBSERVATION_TOOL_NAME, venue_book_contract.TOOL_NAME} else "provider"
                    if will_archive:
                        try:
                            message = await anyio.to_thread.run_sync(
                                lambda: sim_market_history_archive.capture(data, result["evidence_ref"]))
                        except (ValueError, OSError, sqlite3.Error):
                            message = "Private archive update failed; this observation was not archived."
                        if message is not None:
                            result["warnings"].append(message)
                    if will_archive_book:
                        try:
                            await anyio.to_thread.run_sync(lambda: sim_market_book_archive.capture(
                                result, evidence_dir=evidence.path, expected_build=evidence.sha))
                        except (ValueError, OSError, sqlite3.Error):
                            result["warnings"].append("Private book archive update failed; this observation was not archived.")
            except ProviderError as exc:
                code = getattr(exc, "code", "UPSTREAM_UNAVAILABLE")
                if code not in ERRORS:
                    code = "UPSTREAM_UNAVAILABLE"
                retry = getattr(exc, "retry_after_ms", None)
                result = error(code, retry)
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        if name in dispatch and not registry.accepts(name, "outputSchema", result):
            result = error("SCHEMA_MISMATCH")
            if not registry.accepts(name, "outputSchema", result):

                raise sdk_compat.rpc_error(types.ErrorData(code=-32603, message="Tool contract mismatch"))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=canonical(result))],
            structuredContent=result,
            isError=result["status"] == "error",
        )
    return server


def _load_recovery_key(path):
    if path is None:
        return None
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size != 32):
            raise ValueError("SIM catalogue recovery key must be a private 32-byte regular file.")
        value = stream.read(33)
        if len(value) != 32:
            raise ValueError("SIM catalogue recovery key changed while reading.")
        return value


_MAX_SIM_INTENT_BYTES = 8192


def _load_provider_sim_intent(path):
    if path is None:
        return None
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "geteuid"):
        raise ValueError("This host cannot validate a private SIM intent file.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or not 1 <= info.st_size <= _MAX_SIM_INTENT_BYTES):
            raise ValueError("Invalid private SIM intent file.")
        body = stream.read(_MAX_SIM_INTENT_BYTES + 1)
        after = os.fstat(stream.fileno())
        if len(body) != info.st_size or (after.st_mtime_ns, after.st_ctime_ns) != (info.st_mtime_ns, info.st_ctime_ns):
            raise ValueError("SIM intent file changed while reading.")
    try:
        doc = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_config_pairs,
                         parse_int=_reject_config_number, parse_float=_reject_config_number,
                         parse_constant=_reject_config_number)
        if (type(doc) is not dict or set(doc) != {"schema_version", "agent_id", "profile", "intent"}
                or doc["schema_version"] != "1" or type(doc["agent_id"]) is not str
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", doc["agent_id"])):
            raise ValueError()
        permit = Order.parse(doc["intent"])
        if permit.dry_run:
            raise ValueError()
        limits = parse_sim_operator_config(json.dumps(doc["profile"], separators=(",", ":")).encode("ascii"))
        limits.verify(permit)
        return doc["agent_id"], permit, limits
    except (ProviderError, ValueError, RecursionError):
        raise ValueError("Invalid private SIM intent file.") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--build-sha", required=True)
    parser.add_argument("--sim-operational-admin-db", type=Path)
    parser.add_argument("--sim-operational-admin-client")
    parser.add_argument("--sim-operational-admin-account")
    parser.add_argument("--pinned-sdk-sdist", type=Path)
    state_root = parser.add_mutually_exclusive_group()
    state_root.add_argument("--journal-dir", type=Path,
                            help="Legacy explicit SIM journal directory (unmodified layout).")
    state_root.add_argument("--journal-root", type=Path,
                            help="Existing private root for agent/mode/venue scoped state.")
    parser.add_argument("--operating-mode", choices=("SIM", "LIVE"))
    parser.add_argument("--operating-venue")
    parser.add_argument("--journal-scope")
    sim_authority = parser.add_mutually_exclusive_group()
    sim_authority.add_argument("--sim-provider-intent-file", type=Path,
                               help="Local owner-only file with one explicitly approved SIM intent.")
    sim_authority.add_argument("--sim-provider-strategy-grant",
                               help="Explicit SIM strategy grant ID in the owner's private journal.")
    parser.add_argument("--sim-automation-kill-switch-file", type=Path,
                        help="Local SIM automation kill switch state file (see execution.sim_kill_switch). "
                             "Stops strategy-grant orders when engaged; manual SIM intents stay allowed.")
    parser.add_argument("--sim-order-fixture", action="store_true")
    parser.add_argument("--correct-score-fixture", action="store_true")
    parser.add_argument("--selected-score-read", action="store_true")
    parser.add_argument("--sim-catalog-page", action="store_true",
                        help="Expose the explicit SIM catalogue page tool over STDIO only.")
    parser.add_argument("--sim-catalog-scan", action="store_true",
                        help="Expose the bounded explicit-SIM catalogue discovery tool over STDIO only.")
    parser.add_argument("--sim-provider-accounting", action="store_true",
                        help="Capture private before/after observations for the explicit SIM intent.")
    parser.add_argument("--sim-catalog-recovery-key-file", type=Path,
                        help="Enable local STDIO recovery using an existing owner-only 32-byte key.")
    parser.add_argument("--sim-market-observations", action="store_true",
                        help="Enable scoped read-only SIM market metadata and external price observations via STDIO.")
    parser.add_argument("--sim-market-history-dir", type=Path,
                        help="Enable private local market-history archive in an existing owner directory.")
    parser.add_argument("--sim-market-book-dir", type=Path,
                        help="Enable bounded private local book ranges over STDIO.")
    parser.add_argument("--sim-public-venue-book", action="store_true",
                        help="Enable fixed, read-only public Polymarket book for a verified SIM catalogue market.")
    parser.add_argument("--dutching-maximin-fixture", action="store_true")
    parser.add_argument("--orders-fixture", action="store_true")
    parser.add_argument("--event-feed-dir", type=Path)
    parser.add_argument("--sim-fleet-fixture-dir", type=Path)
    parser.add_argument("--replay-dir", type=Path)
    parser.add_argument("--offline-status-dir", type=Path)
    parser.add_argument("--sdk-adapter-status", action="store_true",
                        help="Expose the opt-in local SDK adapter diagnostic over STDIO only.")
    args = parser.parse_args(argv)
    read_key = os.environ.get("SIMMER_MASTER_READ_API_KEY") or None
    read_agent = os.environ.get("SIMMER_MASTER_READ_AGENT_ID") or None
    try:
        require_sim_process(os.environ)
    except FinancialBoundaryError as exc:
        parser.error(str(exc))
    if args.sim_provider_strategy_grant is not None:
        # Strategy automation must always have a local, owner-controlled stop,
        # checked before any profile state, journal, preflight or network.
        if args.sim_automation_kill_switch_file is None:
            parser.error("Strategy SIM orders require --sim-automation-kill-switch-file")
        if AutomationKillSwitch(args.sim_automation_kill_switch_file).state() not in ("RUNNING", "HALTED"):
            parser.error("SIM automation kill switch is not initialized or invalid; "
                         "initialize it with simmer_master.execution.sim_kill_switch --resume or --halt")
    try:
        namespaced = args.journal_root is not None
        if namespaced or args.operating_mode is not None or args.operating_venue is not None:
            if not namespaced or args.journal_scope is None:
                raise ValueError("An explicit operating profile requires --journal-root and --journal-scope")
            namespace = select_namespace(mode=args.operating_mode, venue=args.operating_venue,
                                         agent=args.journal_scope)
            if (read_key is not None or read_agent is not None) and (
                    read_key is None or read_agent != namespace.agent):
                raise ValueError("Authenticated read identity must match the selected profile agent")
            namespaced_journal = open_profile_journal(args.journal_root, namespace,
                                                       evidence=args.evidence_dir)
            args.journal_dir = namespaced_journal.root
        else:
            namespaced_journal = None
    except (OSError, sqlite3.Error):
        parser.error("Could not open private profile state")
    except ValueError as exc:
        parser.error(str(exc))
    try:
        recovery_key = _load_recovery_key(args.sim_catalog_recovery_key_file)
        catalog_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_CATALOG")
        portfolio_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_PORTFOLIO")
        risk_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_RISK_READS")
        events_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_EVENTS")
        agents_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_AGENT_VIEWS")
        replay_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_REPLAY")
        skills_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_PUBLIC_SKILLS")
    except OSError:
        parser.error("SIM catalogue recovery key could not be opened safely")
    except (FinancialBoundaryError, ValueError) as exc:
        parser.error(str(exc))
    try:
        provider_intent = _load_provider_sim_intent(args.sim_provider_intent_file)
    except (OSError, ValueError):
        parser.error("Could not validate private SIM intent file")
    strategy_grant_id = args.sim_provider_strategy_grant
    provider_write = provider_intent is not None or strategy_grant_id is not None
    if namespaced_journal is not None and provider_write:
        # A fresh journal for the same SIM agent could otherwise lose the
        # legacy idempotency history. A qualified custody cutover is separate.
        parser.error("Namespaced provider writes require a qualified journal cutover")
    if args.sim_provider_accounting and not provider_write:
        parser.error("--sim-provider-accounting requires explicit SIM write authority")
    if provider_write:
        pin = provider_intent[0] if provider_intent is not None else args.journal_scope
        if (pin is None or not portfolio_enabled or args.journal_dir is None
                or args.journal_scope not in (None, pin)
                or args.sim_order_fixture or args.correct_score_fixture or args.orders_fixture
                or read_key is None or read_agent != pin):
            parser.error("Provider SIM requires matching owner scope, a private journal and no order fixtures")
        args.journal_scope = pin
    admin_args = (args.sim_operational_admin_db, args.sim_operational_admin_client,
                  args.sim_operational_admin_account)
    if strategy_grant_id is not None and not all(admin_args):
        parser.error("Provider SIM strategy requires a complete operational admin binding")
    if any(value is not None for value in admin_args):
        if not all(admin_args) or not provider_write:
            parser.error("Use a complete local operational admin binding with the SIM lane")
        if args.sim_operational_admin_account != pin:
            parser.error("Local SIM account namespace must match the SIM agent pin")
    if (args.journal_dir is None) != (args.journal_scope is None):
        parser.error("--journal-dir and --journal-scope must be specified together")
    if args.selected_score_read and (not catalog_enabled or args.correct_score_fixture):
        parser.error("--selected-score-read requires the scoped catalog without SIM fixtures")
    if args.dutching_maximin_fixture and not args.correct_score_fixture:
        parser.error("--dutching-maximin-fixture requires --correct-score-fixture")
    if args.correct_score_fixture and (args.journal_dir is None or args.journal_scope != "score-fixture"):
        parser.error("--correct-score-fixture requires an isolated score-fixture journal")
    if args.orders_fixture and (args.journal_dir is None or args.journal_scope != "orders-fixture"):
        parser.error("--orders-fixture requires an isolated orders-fixture journal")
    if args.event_feed_dir is not None and not events_enabled:
        parser.error("--event-feed-dir requires explicit event opt-in")
    if args.sim_fleet_fixture_dir is not None and not agents_enabled:
        parser.error("--sim-fleet-fixture-dir requires explicit owner agent-view opt-in")
    if skills_enabled and not replay_enabled:
        parser.error("Public skills requires separate replay opt-in")
    if args.replay_dir is not None:
        folder = args.replay_dir
        if not replay_enabled or folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077:
            parser.error("Replay requires explicit opt-in and an existing private dataset directory")
    archive = None
    if args.sim_market_history_dir is not None:
        try:
            archive = SimCatalogHistoryArchive(SimCatalogHistoryStore(args.sim_market_history_dir))
        except (ValueError, OSError):
            parser.error("Could not open private market history archive")
    book_archive = None
    if args.sim_market_book_dir is not None:
        try:
            book_archive = SimCatalogBookArchive(args.sim_market_book_dir,
                                                 read_only=not args.sim_public_venue_book)
        except (ValueError, OSError, sqlite3.Error):
            parser.error("Could not open private market book archive")
    journal = namespaced_journal
    if journal is None and args.journal_dir:
        journal = Journal(args.journal_dir, args.journal_scope)
    score_preview = ScorePreview(fixture_book(),journal,maximin_fixture=args.dutching_maximin_fixture) if args.correct_score_fixture else None
    order_book = FixtureOrders(journal) if args.orders_fixture else None
    archive_only = book_archive is not None and not any((
        catalog_enabled, portfolio_enabled, risk_enabled, events_enabled, agents_enabled, replay_enabled,
        skills_enabled, args.pinned_sdk_sdist, args.journal_dir, args.sim_order_fixture,
        args.correct_score_fixture, args.selected_score_read, args.sim_catalog_page, args.sim_catalog_scan,
        recovery_key is not None, args.sim_market_observations, args.sim_market_history_dir,
        args.sim_public_venue_book, args.dutching_maximin_fixture, args.orders_fixture,
        args.event_feed_dir, args.sim_fleet_fixture_dir, args.replay_dir, args.offline_status_dir,
        args.sdk_adapter_status,
    ))
    if archive_only or provider_write:
        try:
            evidence = EvidenceStore(args.evidence_dir, args.build_sha, create=False)
        except (ValueError, OSError):
            parser.error("Archive-only mode requires an existing private evidence directory" if archive_only
                         else "Provider SIM requires an existing private evidence directory")
    else:
        evidence = EvidenceStore(args.evidence_dir, args.build_sha)
    event_feed = None
    if args.event_feed_dir is not None:
        folder = args.event_feed_dir
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if folder.is_symlink() or folder.stat().st_mode & 0o077:
            parser.error("Event feed directory must be private")
        if (folder/"events.sqlite").is_symlink():
            parser.error("Event feed database must not be a symlink")
        event_feed = EventFeed(folder/"events.sqlite")
    fleet_file = None
    if args.sim_fleet_fixture_dir is not None:
        folder = args.sim_fleet_fixture_dir
        fleet_file = folder/"sim_fleet_fixture.sqlite"
        if (folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077
                or fleet_file.is_symlink() or not fleet_file.is_file()):
            parser.error("Use an existing isolated SIM fixture ledger in a private directory")
    from .multiprovider.simmer_plugin import SIMMER
    reads = SIMMER.rest_reads(
        pinned_sdk_sdist=args.pinned_sdk_sdist,
        catalog_enabled=catalog_enabled or args.sim_catalog_page or args.sim_catalog_scan or recovery_key is not None or args.sim_market_observations or args.sim_public_venue_book, portfolio_enabled=portfolio_enabled, risk_enabled=risk_enabled, events_enabled=events_enabled, skills_enabled=skills_enabled,
        public_health_proxy=os.environ.get("SIMMER_MASTER_PUBLIC_HEALTH_PROXY") or None,
        api_key=read_key,
        authorised_sim_agent_id=read_agent,
    )
    catalog = CatalogReads(reads) if catalog_enabled else None
    try:
        portfolio = PortfolioReads(reads) if portfolio_enabled else None
        orders = cashout = None
        if provider_write:
            dependencies = dict(journal=journal, pin=pin, api_key=reads._api_key,
                                identity=lambda: reads._pin_identity()[1], post=ProviderSimPost(),
                                kill_switch=(AutomationKillSwitch(args.sim_automation_kill_switch_file)
                                             if args.sim_automation_kill_switch_file is not None else None))
            if provider_intent is not None:
                _, permit, limits = provider_intent
                orders = SimOrders(**dependencies, permit=permit, limits=limits)
                if permit.action == "sell":
                    cashout = SimClose(portfolio, orders)
            else:
                try:
                    grant = journal.sim_strategy_grant_status(strategy_grant_id)
                    if grant is None:
                        raise ValueError("Unknown grant")
                    orders = SimOrders.for_strategy(**dependencies, strategy=grant["strategy"],
                                                    grant_id=strategy_grant_id)
                except (KeyError, ValueError):
                    parser.error("Could not verify the private SIM strategy grant")
                if grant["max_sell_shares"] is not None:
                    cashout = SimClose(portfolio, orders)
        admin_gate = None
        if all(admin_args):
            from .mcp.admin import AdminStore, OperationalGate, Principal
            try:
                admin_gate = OperationalGate(
                    AdminStore(args.sim_operational_admin_db),
                    Principal(args.sim_operational_admin_client, "operator"),
                    account=args.sim_operational_admin_account, agent=orders.pin,
                    strategy=orders.strategy_grant[0] if orders.strategy_grant else "manual")
            except (ValueError, OSError, sqlite3.Error):
                parser.error("Could not verify local operational admin binding")
        server = build_server(reads, evidence=evidence, catalog=catalog,
                                  score_catalog=ScoreCatalogReads(catalog) if args.selected_score_read else None,
                                  journal=journal, sim_fixture=args.sim_order_fixture,
                                  portfolio=portfolio, sim_orders=orders, sim_close=cashout,
                                  risk=RiskReads(reads) if risk_enabled else None,
                                  events=AlertReads(reads,event_feed) if events_enabled else None,
                                  agents=AgentViews(fleet_file) if agents_enabled else None,
                                  replay=ReplayTools(reads,args.replay_dir) if replay_enabled else None,
                                  score_preview=score_preview,fixture_orders=order_book,
                                  automation=ReplayWorker(args.offline_status_dir) if args.offline_status_dir else None,
                                  sim_accounting_enabled=args.sim_provider_accounting,
                                  sdk_status_enabled=args.sdk_adapter_status,
                                  sim_catalog_page_enabled=args.sim_catalog_page,
                                  sim_catalog_scan_enabled=args.sim_catalog_scan,
                                  sim_catalog_recovery_key=recovery_key,
                                  sim_market_observation_enabled=args.sim_market_observations,
                                  sim_market_history_archive=archive, sim_venue_book_enabled=args.sim_public_venue_book,
                                  sim_market_book_archive=book_archive, local_admin_gate=admin_gate)
        anyio.run(serve, server)
    except ProviderError as exc:
        if exc.phase != "local_preflight":
            raise
        parser.error(str(exc))
    finally:
        close = getattr(reads, "close", None)
        if close:
            close()


if __name__ == "__main__":
    main()
