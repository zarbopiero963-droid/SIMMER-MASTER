"""PR02 STDIO transport. JSON-RPC is implemented by the pinned MCP SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import anyio
from jsonschema import Draft202012Validator, FormatChecker
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .catalog import CATALOG_DISPATCH, CatalogReads
from .rest_reads import ProviderError, SimmerRestReads
from .storage.journal import Journal, OP
from .portfolio import PORTFOLIO_DISPATCH, PortfolioReads
from .risk.reads import RISK_DISPATCH, RiskReads
from .events.alerts import AlertReads, EVENT_DISPATCH, LOCAL_EVENTS
from .events.feed import EventFeed
from .agents import AgentViews, AGENT_DISPATCH, LOCAL_TOOL as LOCAL_AGENT_TOOL
from .replay.tools import ReplayTools, REPLAY_DISPATCH, LOCAL_REPLAY
from .financial_policy import FinancialBoundaryError, deny_tool, enforce_discovery, require_sim_process
from .settlement_sim import SimClose
from .execution.dutching import ScorePreview
from .execution.orders import FixtureOrders
from .execution.batches import batch_preview
from .markets.correct_score import fixture_book
from .execution.sim_order import AmbiguousOrder, SimOrders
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


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


class EvidenceStore:
    """Resolve receipts on local disk. A receipt is not an independent attestation."""

    def __init__(self, path: Path, sha: str):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("An exact build SHA is required")
        self.path = path
        self.sha = sha
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink() or self.path.stat().st_mode & 0o077:
            raise ValueError("Evidence directory must be private")

    def record(self, name, request_id, data, complete):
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
        finally:
            temp.unlink(missing_ok=True)
        return "sha256:" + digest


STATUS_TOOL = "sm_operation_status"
SIM_TOOL = "sm_sim_order"
SIM_CLOSE = "sm_sim_close_position"
SCORE_TOOL = "sm_correct_score_catalog"
DUTCH_TOOL = "sm_sim_dutch_order"
ORDER_DISPATCH = {"sm_get_orders_open":"open", "sm_delete_orders_order_id":"cancel_preview",
                  "sm_delete_orders":"review_only", "sm_delete_markets_market_id_orders":"review_only",
                  "sm_sim_batch":"batch_preview"}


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
                 portfolio=None, sim_close=None, score_preview=None, fixture_orders=None, risk=None, events=None, agents=None, replay=None):
    authentic = isinstance(reads, SimmerRestReads) and not reads.fixture_mode
    if authentic and evidence is None:
        raise ValueError("Authentic reads require a locally resolvable evidence store")
    raw = json.loads(files("simmer_master").joinpath("pr02_tools.json").read_text(encoding="utf-8"))
    dispatch = dict(DISPATCH)
    if catalog is not None:
        if not isinstance(catalog, CatalogReads) or catalog.client is not reads:
            raise ValueError("Catalog must use the same scoped read transport")
        raw += json.loads(files("simmer_master").joinpath("pr04_tools.json").read_text(encoding="utf-8"))
        dispatch.update(CATALOG_DISPATCH)
    if journal is not None:
        if not isinstance(journal, Journal):
            raise ValueError("An exact scoped journal is required")
        raw += json.loads(files("simmer_master").joinpath("pr05_tools.json").read_text(encoding="utf-8"))
        dispatch[STATUS_TOOL] = "operation_status"
    if sim_fixture and sim_orders is not None:
        raise ValueError("SIM fixture and provider lanes cannot coexist")
    if sim_orders is not None and (type(sim_orders) is not SimOrders or evidence is None
                                  or sim_orders.journal is not journal):
        raise ValueError("SIM order adapter requires the same scoped journal and evidence")
    if sim_fixture or sim_orders is not None:
        raw += json.loads(files("simmer_master").joinpath("pr06_tools.json").read_text(encoding="utf-8"))
        dispatch[SIM_TOOL] = "sim_order"
    if sim_close is not None and (type(sim_close) is not SimClose or portfolio is None
                                  or sim_orders is None or sim_close.portfolio is not portfolio
                                  or sim_close.orders is not sim_orders):
        raise ValueError("SIM cashout requires the same portfolio and order scopes")
    if portfolio is not None:
        if type(portfolio) is not PortfolioReads or portfolio.client is not reads:
            raise ValueError("Portfolio must use the same scoped read transport")
        raw += json.loads(files("simmer_master").joinpath("pr07_tools.json").read_text(encoding="utf-8"))
        dispatch.update(PORTFOLIO_DISPATCH)
        dispatch[SIM_CLOSE] = "close"
    if score_preview is not None:
        if type(score_preview) is not ScorePreview or score_preview.journal is not journal:
            raise ValueError("Score preview requires the same scoped journal")
        raw += json.loads(files("simmer_master").joinpath("pr08_tools.json").read_text(encoding="utf-8"))
        dispatch.update({SCORE_TOOL:"catalog",DUTCH_TOOL:"preview"})
    if fixture_orders is not None:
        if type(fixture_orders) is not FixtureOrders or fixture_orders.journal is not journal:
            raise ValueError("Order fixtures require the same isolated journal")
        raw += json.loads(files("simmer_master").joinpath("pr09_tools.json").read_text(encoding="utf-8"))
        dispatch.update(ORDER_DISPATCH)
    if risk is not None:
        if type(risk) is not RiskReads or risk.client is not reads:
            raise ValueError("Risk reads require the same scoped transport")
        raw += json.loads(files("simmer_master").joinpath("pr10_tools.json").read_text(encoding="utf-8"))
        dispatch.update(RISK_DISPATCH)
    if events is not None:
        if type(events) is not AlertReads or events.client is not reads:
            raise ValueError("Events require the same scoped transport")
        raw += json.loads(files("simmer_master").joinpath("pr11_tools.json").read_text(encoding="utf-8"))
        dispatch.update(EVENT_DISPATCH)
    if agents is not None:
        if type(agents) is not AgentViews:
            raise ValueError("Exact local agent views required")
        raw += json.loads(files("simmer_master").joinpath("pr12_tools.json").read_text(encoding="utf-8"))
        dispatch.update(AGENT_DISPATCH)
    if replay is not None:
        if type(replay) is not ReplayTools or replay.client is not reads:
            raise ValueError("Exact replay tools required")
        raw += json.loads(files("simmer_master").joinpath("pr14_tools.json").read_text(encoding="utf-8"))
        dispatch.update(REPLAY_DISPATCH)
    enforce_discovery(item["name"] for item in raw)
    enforce_discovery(dispatch)
    contracts = {item["name"]: item for item in raw}
    if set(contracts) != set(dispatch) or len(raw) != len(dispatch):
        raise ValueError("Runtime allowlist mismatch")
    validators = {}
    for name, tool in contracts.items():
        for key in ("inputSchema", "outputSchema"):
            Draft202012Validator.check_schema(tool[key])
            validators[name, key] = Draft202012Validator(tool[key], format_checker=FormatChecker())
    server = Server("simmer-master", version="0.2.0")

    @server.list_tools()
    async def list_tools():
        return [types.Tool(**tool, annotations=types.ToolAnnotations(readOnlyHint=tool["name"] not in {SIM_TOOL,SIM_CLOSE} or sim_fixture,
                                                               destructiveHint=tool["name"] in {SIM_TOOL,SIM_CLOSE} and not sim_fixture))
                for tool in contracts.values()]

    @server.call_tool(validate_input=False)
    async def call(name, arguments):
        request_id = uuid4().hex

        def error(code, retry=None):
            details = {"code": code, "message": ERRORS[code]}
            if type(retry) is int and 0 <= retry <= 86_400_000:
                details["retry_after_ms"] = retry
            return {"status": "error", "request_id": request_id, "error": details}

        if deny_tool(name) or name not in dispatch:
            result = error("POLICY_DENIED")
        elif not validators[name, "inputSchema"].is_valid(arguments):
            result = error("VALIDATION_ERROR")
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
                    data = await anyio.to_thread.run_sync(lambda: adapter.call(**arguments))
                    complete = data["state"] == "filled"
                    status = "preview" if data["state"] == "preview" else "ok" if complete else "pending"
                    # Injected HTTP transports are fixtures even when they exercise
                    # the exact provider wire mapping.
                    is_fixture = sim_orders.post.transport is not None
                    result = {
                        "status": status, "request_id": request_id, "data": data,
                        "source": "local_fixture" if is_fixture else "simmer_rest",
                        "provenance": "fixture" if is_fixture else "provider",
                        "complete": complete,
                        "warnings": [] if complete else ["No independently reconciled fill is asserted."],
                        "schema_revision": "v3.1",
                    }
                    if not is_fixture:
                        result["evidence_ref"] = evidence.record(name, request_id, data, complete)
            except AmbiguousOrder as exc:
                result = error("AMBIGUOUS_COMMIT")
                if type(exc.operation_id) is str and OP.fullmatch(exc.operation_id):
                    result["error"]["message"] += " Operation: " + exc.operation_id
            except (ProviderError, PreviewRejected) as exc:
                result = error(exc.code if exc.code in ERRORS else "UPSTREAM_UNAVAILABLE",
                               getattr(exc, "retry_after_ms", None))
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        else:
            try:
                # Exceptions and validation errors must not include raw args,
                # credentials, or upstream body (including through SDK errors).
                handler = (catalog if name in CATALOG_DISPATCH else portfolio if name in PORTFOLIO_DISPATCH
                           else risk if name in RISK_DISPATCH else events if name in EVENT_DISPATCH
                           else agents if name in AGENT_DISPATCH else replay if name in REPLAY_DISPATCH else reads)
                is_local = name == STATUS_TOOL
                data = await anyio.to_thread.run_sync(
                    lambda: local_status(journal, **arguments) if is_local
                    else getattr(handler, dispatch[name])(**arguments)
                )
                complete = name not in CATALOG_DISPATCH and name not in PORTFOLIO_DISPATCH and name not in RISK_DISPATCH and name not in EVENT_DISPATCH and name not in AGENT_DISPATCH and name not in REPLAY_DISPATCH and name not in {"sm_briefing", "sm_get_version_check"} and (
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
                if name == LOCAL_AGENT_TOOL:
                    result["warnings"] = ["Fixture accounting only; not a balance, entitlement or separate funds."]
                if name in LOCAL_REPLAY:
                    result["warnings"] = ["Offline data and virtual fills only; not a forecast or provider outcome."]
                if name in LOCAL_EVENTS:
                    result["warnings"] = ["Local evidence only; not a provider delivery or trade fill."]
                if is_local or name == "sm_events_replay" or (name in LOCAL_REPLAY and name != "sm_capabilities"):
                    # This digest identifies the local projection, not a provider receipt.
                    result.update(source="project", provenance="derived",
                                  evidence_ref="sha256:" + hashlib.sha256(canonical(data).encode()).hexdigest())
                # Validate the safe projection before writing provider evidence.
                if not validators[name, "outputSchema"].is_valid(result):
                    result = error("SCHEMA_MISMATCH")
                elif authentic and not is_local and name not in LOCAL_EVENTS and name != LOCAL_AGENT_TOOL and name not in LOCAL_REPLAY:
                    result["evidence_ref"] = evidence.record(name, request_id, data, complete)
                    result["source"] = "project" if name == "sm_positions_expiring" else "simmer_rest"
                    result["provenance"] = "derived" if name == "sm_positions_expiring" else "provider"
            except ProviderError as exc:
                code = getattr(exc, "code", "UPSTREAM_UNAVAILABLE")
                if code not in ERRORS:
                    code = "UPSTREAM_UNAVAILABLE"
                retry = getattr(exc, "retry_after_ms", None)
                result = error(code, retry)
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        if name in contracts and not validators[name, "outputSchema"].is_valid(result):
            result = error("SCHEMA_MISMATCH")
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=canonical(result))],
            structuredContent=result,
            isError=result["status"] == "error",
        )
    return server


async def serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--build-sha", required=True)
    parser.add_argument("--journal-dir", type=Path)
    parser.add_argument("--journal-scope")
    parser.add_argument("--sim-order-fixture", action="store_true")
    parser.add_argument("--correct-score-fixture", action="store_true")
    parser.add_argument("--orders-fixture", action="store_true")
    parser.add_argument("--event-feed-dir", type=Path)
    parser.add_argument("--sim-fleet-fixture-dir", type=Path)
    parser.add_argument("--replay-dir", type=Path)
    args = parser.parse_args()
    try:
        require_sim_process(os.environ)
    except FinancialBoundaryError as exc:
        parser.error(str(exc))
    if (args.journal_dir is None) != (args.journal_scope is None):
        parser.error("--journal-dir and --journal-scope must be specified together")
    journal = Journal(args.journal_dir, args.journal_scope) if args.journal_dir else None
    if args.correct_score_fixture and (journal is None or args.journal_scope != "score-fixture"):
        parser.error("--correct-score-fixture requires an isolated score-fixture journal")
    score_preview = ScorePreview(fixture_book(),journal) if args.correct_score_fixture else None
    if args.orders_fixture and (journal is None or args.journal_scope != "orders-fixture"):
        parser.error("--orders-fixture requires an isolated orders-fixture journal")
    order_book = FixtureOrders(journal) if args.orders_fixture else None
    evidence = EvidenceStore(args.evidence_dir, args.build_sha)
    catalog_enabled = os.environ.get("SIMMER_MASTER_ENABLE_CATALOG") == "1"
    portfolio_enabled = os.environ.get("SIMMER_MASTER_ENABLE_PORTFOLIO") == "1"
    risk_enabled = os.environ.get("SIMMER_MASTER_ENABLE_RISK_READS") == "1"
    events_enabled = os.environ.get("SIMMER_MASTER_ENABLE_EVENTS") == "1"
    if args.event_feed_dir is not None and not events_enabled:
        parser.error("--event-feed-dir requires explicit event opt-in")
    event_feed = None
    if args.event_feed_dir is not None:
        folder = args.event_feed_dir
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if folder.is_symlink() or folder.stat().st_mode & 0o077:
            parser.error("Event feed directory must be private")
        if (folder/"events.sqlite").is_symlink():
            parser.error("Event feed database must not be a symlink")
        event_feed = EventFeed(folder/"events.sqlite")
    agents_enabled = os.environ.get("SIMMER_MASTER_ENABLE_AGENT_VIEWS") == "1"
    if args.sim_fleet_fixture_dir is not None and not agents_enabled:
        parser.error("--sim-fleet-fixture-dir requires explicit owner agent-view opt-in")
    fleet_file = None
    if args.sim_fleet_fixture_dir is not None:
        folder = args.sim_fleet_fixture_dir
        fleet_file = folder/"sim_fleet_fixture.sqlite"
        if (folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077
                or fleet_file.is_symlink() or not fleet_file.is_file()):
            parser.error("Use an existing isolated SIM fixture ledger in a private directory")
    replay_enabled = os.environ.get("SIMMER_MASTER_ENABLE_REPLAY") == "1"
    skills_enabled = os.environ.get("SIMMER_MASTER_ENABLE_PUBLIC_SKILLS") == "1"
    if skills_enabled and not replay_enabled:
        parser.error("Public skills requires separate replay opt-in")
    if args.replay_dir is not None:
        folder=args.replay_dir
        if not replay_enabled or folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077:
            parser.error("Replay requires explicit opt-in and an existing private dataset directory")
    reads = SimmerRestReads(
        catalog_enabled=catalog_enabled, portfolio_enabled=portfolio_enabled, risk_enabled=risk_enabled, events_enabled=events_enabled, skills_enabled=skills_enabled,
        public_health_proxy=os.environ.get("SIMMER_MASTER_PUBLIC_HEALTH_PROXY") or None,
        api_key=os.environ.get("SIMMER_MASTER_READ_API_KEY") or None,
        authorised_sim_agent_id=os.environ.get("SIMMER_MASTER_READ_AGENT_ID") or None,
    )
    try:
        anyio.run(serve, build_server(reads, evidence=evidence,
                                  catalog=CatalogReads(reads) if catalog_enabled else None,
                                  journal=journal, sim_fixture=args.sim_order_fixture,
                                  portfolio=PortfolioReads(reads) if portfolio_enabled else None,
                                  risk=RiskReads(reads) if risk_enabled else None,
                                  events=AlertReads(reads,event_feed) if events_enabled else None,
                                  agents=AgentViews(fleet_file) if agents_enabled else None,
                                  replay=ReplayTools(reads,args.replay_dir) if replay_enabled else None,
                                  score_preview=score_preview,fixture_orders=order_book))
    finally:
        close = getattr(reads, "close", None)
        if close:
            close()


if __name__ == "__main__":
    main()
