"""SIMMER MASTER local gateway over STDIO. No provider, credential or outbound request.

Provider reads and orders live in the servers of each provider; strategies and
PAPER have their own server. This one exposes offline replay and local records.
"""
from __future__ import annotations

from simmer_master.mcp import sdk_compat

import argparse
import hashlib
import os
import sqlite3
from pathlib import Path

import anyio
from mcp import types

from .agents import AGENT_DISPATCH, AgentViews
from .events.feed import EventFeed
from .events.local import EVENT_DISPATCH, LocalEvents
from .execution.dutching import ScorePreview
from .execution.orders import FixtureOrders
from .financial_policy import FinancialBoundaryError, deny_tool, require_sim_process
from .markets.correct_score import fixture_book
from .mcp.registry import Registry, canonical, pack
from .mcp.request_context import correlation_id
from .mcp.resources import register as register_resources
from .mcp.stdio import enabled, serve
from .ops.replay_worker import ReplayWorker, TOOL as AUTOMATION_TOOL
from .provider_http import ProviderError
from .replay.tools import REPLAY_DISPATCH, ReplayTools
from .storage.journal import Journal

ERRORS = {
    "VALIDATION_ERROR": "Arguments do not satisfy the read-only contract.",
    "UPSTREAM_UNAVAILABLE": "The local record is unavailable.",
    "POLICY_DENIED": "This operation is not enabled in the configured local scope.",
    "BLOCKED_AUTHORIZATION": "Local previews only: no order is ever sent.",
    "BLOCKED_PROVIDER_CONTRACT": "The market data were not verified.",
    "SCOPE_DENIED": "The requested scope is outside the configured local scope.",
    "AMBIGUOUS_COMMIT": "A local attempt cannot be repeated. Check the local operation status.",
    "IDEMPOTENCY_CONFLICT": "The key is bound to another local instruction.",
    "SCHEMA_MISMATCH": "The local projection did not match the frozen contract.",
}
STATUS_TOOL = "sm_operation_status"
SCORE_TOOL = "sm_correct_score_catalog"
DUTCH_TOOL = "sm_sim_dutch_order"
ORDER_DISPATCH = {"sm_get_orders_open": "open", "sm_delete_orders_order_id": "cancel_preview",
                  "sm_delete_orders": "review_only", "sm_delete_markets_market_id_orders": "review_only"}
_ORDER_WARNING = "SIM fixture only. No provider order or proof of TIF support."
_SCORE_WARNING = "SIM preview only; no order, fill or guaranteed return."
_WARNINGS = {
    **dict.fromkeys(REPLAY_DISPATCH, "Offline data and virtual fills only; not a forecast or provider outcome."),
    **dict.fromkeys(EVENT_DISPATCH, "Local evidence only; not a provider delivery or trade fill."),
    **dict.fromkeys(AGENT_DISPATCH, "Fixture accounting only; not a balance, entitlement or separate funds."),
    AUTOMATION_TOOL: "Offline replay state only. No provider activity or attestation.",
}
# Their success envelope says "fixture": the content is synthetic, not derived from a local record.
_FIXTURE_ONLY = frozenset({"sm_capabilities", "sm_webhook_lifecycle", *AGENT_DISPATCH})


def local_status(journal, operation_id):
    values = journal.operation_status(operation_id)
    row = {"record_id": operation_id, "fields": [
        {"field_id": k, "kind": "null" if v is None else "integer" if type(v) is int else "string",
         "value": v, "unit": None} for k, v in values.items()
    ]}
    return {"schema_id": "project-operation-status-v1", "records": [row], "result": None,
            "page": {"mode": "none", "limit": 1, "offset": None, "next_cursor": None,
                     "total": 1, "truncated": False}, "status": "available"}


def build_server(*, replay, journal=None, score_preview=None, fixture_orders=None, events=None,
                 agents=None, automation=None, gateway_transport="stdio", tool_scope=None):
    raw, scopes, dispatch = [], {}, {}

    def add(scope, stem, names):
        for contract in pack(stem):
            raw.append(contract)
            scopes[contract["name"]] = scope
        dispatch.update(names)

    if type(replay) is not ReplayTools:
        raise ValueError("Exact replay tools required")
    add("replay", "pr14", REPLAY_DISPATCH)
    if journal is not None:
        if not isinstance(journal, Journal):
            raise ValueError("An exact scoped journal is required")
        add("journal", "pr05", {STATUS_TOOL: "operation_status"})
    if score_preview is not None:
        if type(score_preview) is not ScorePreview or score_preview.journal is not journal:
            raise ValueError("Score preview requires the same scoped journal")
        add("score_preview", "pr08", {SCORE_TOOL: "catalog", DUTCH_TOOL: "preview"})
    if fixture_orders is not None:
        if type(fixture_orders) is not FixtureOrders or fixture_orders.journal is not journal:
            raise ValueError("Order fixtures require the same isolated journal")
        add("fixture_orders", "pr09", ORDER_DISPATCH)
    if events is not None:
        if type(events) is not LocalEvents:
            raise ValueError("Exact local events required")
        add("events", "pr11", EVENT_DISPATCH)
    if agents is not None:
        if type(agents) is not AgentViews:
            raise ValueError("Exact local agent views required")
        add("agents", "pr12", AGENT_DISPATCH)
    if automation is not None:
        if type(automation) is not ReplayWorker or gateway_transport != "stdio":
            raise ValueError("Offline replay status requires the isolated STDIO owner lane")
        add("automation", "pr17", {AUTOMATION_TOOL: "projection"})
    # These write to the isolated journal or fixture book, never outside it.
    effects = {name: (False, True, False) for name in
               {DUTCH_TOOL, "sm_delete_orders_order_id"} & dispatch.keys()}
    registry = Registry(raw, dispatch, effects=effects, scopes=scopes,
                        transport=gateway_transport, authorized_scope=tool_scope)
    dispatch = registry.dispatch
    handlers = {**dict.fromkeys(REPLAY_DISPATCH, replay), **dict.fromkeys(EVENT_DISPATCH, events),
                **dict.fromkeys(AGENT_DISPATCH, agents), AUTOMATION_TOOL: automation}
    server = sdk_compat.new_server("simmer-master", version="0.2.0")
    register_resources(server, registry, transport=gateway_transport)

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return registry.tools()

    def execute(name, arguments):
        """The success envelope, without request ID. Handlers raise closed ProviderError codes."""
        if name in ORDER_DISPATCH:
            data = getattr(fixture_orders, dispatch[name])(**arguments)
            preview = name != "sm_get_orders_open"
            return dict(status="preview" if preview else "partial", data=data, complete=preview,
                        warnings=[_ORDER_WARNING], source="local_fixture", provenance="fixture")
        if name in {SCORE_TOOL, DUTCH_TOOL}:
            data = getattr(score_preview, dispatch[name])(**arguments)
            return dict(status="preview" if name == DUTCH_TOOL else "partial", data=data,
                        complete=name == DUTCH_TOOL and data["plan"]["exhaustive"],
                        warnings=[_SCORE_WARNING], source="local_fixture", provenance="fixture")
        status = name == STATUS_TOOL
        data = local_status(journal, **arguments) if status else getattr(handlers[name], dispatch[name])(**arguments)
        complete = status or name == AUTOMATION_TOOL
        result = dict(status="ok" if complete else "partial", data=data, complete=complete,
                      warnings=[_WARNINGS[name]] if name in _WARNINGS else [],
                      source="local_fixture", provenance="fixture")
        if name not in _FIXTURE_ONLY:
            # This digest identifies the local projection, not a provider receipt.
            result.update(source="project", provenance="derived",
                          evidence_ref="sha256:" + hashlib.sha256(canonical(data).encode()).hexdigest())
        return result

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, arguments):
        request_id = correlation_id()

        def error(code):
            code = code if code in ERRORS else "UPSTREAM_UNAVAILABLE"
            return {"status": "error", "request_id": request_id, "error": {"code": code, "message": ERRORS[code]}}

        if deny_tool(name) or name not in dispatch:
            result = error("POLICY_DENIED")
        elif not registry.accepts(name, "inputSchema", arguments):
            result = error("VALIDATION_ERROR")
        else:
            try:
                # Exceptions must not include raw arguments or local paths.
                result = {"request_id": request_id, "schema_revision": "v3.1",
                          **await anyio.to_thread.run_sync(execute, name, arguments)}
            except ProviderError as exc:
                result = error(exc.code)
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


def _private(folder):
    return not folder.is_symlink() and folder.is_dir() and not folder.stat().st_mode & 0o077


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal-dir", type=Path, help="Private directory of the local operation journal.")
    parser.add_argument("--journal-scope")
    parser.add_argument("--correct-score-fixture", action="store_true")
    parser.add_argument("--dutching-maximin-fixture", action="store_true")
    parser.add_argument("--orders-fixture", action="store_true")
    parser.add_argument("--event-feed-dir", type=Path)
    parser.add_argument("--sim-fleet-fixture-dir", type=Path)
    parser.add_argument("--replay-dir", type=Path)
    parser.add_argument("--offline-status-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        events_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_EVENTS")
        agents_enabled = enabled(os.environ, "SIMMER_MASTER_ENABLE_AGENT_VIEWS")
    except (FinancialBoundaryError, ValueError) as exc:
        parser.error(str(exc))
    if (args.journal_dir is None) != (args.journal_scope is None):
        parser.error("--journal-dir and --journal-scope must be specified together")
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
    if args.replay_dir is not None and not _private(args.replay_dir):
        parser.error("Replay requires an existing private dataset directory")
    try:
        journal = Journal(args.journal_dir, args.journal_scope) if args.journal_dir else None
    except (OSError, ValueError, sqlite3.Error):
        parser.error("Could not open the private operation journal")
    event_feed = None
    if args.event_feed_dir is not None:
        folder = args.event_feed_dir
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _private(folder):
            parser.error("Event feed directory must be private")
        if (folder / "events.sqlite").is_symlink():
            parser.error("Event feed database must not be a symlink")
        event_feed = EventFeed(folder / "events.sqlite")
    fleet_file = None
    if args.sim_fleet_fixture_dir is not None:
        fleet_file = args.sim_fleet_fixture_dir / "sim_fleet_fixture.sqlite"
        if not _private(args.sim_fleet_fixture_dir) or fleet_file.is_symlink() or not fleet_file.is_file():
            parser.error("Use an existing isolated SIM fixture ledger in a private directory")
    anyio.run(serve, build_server(
        replay=ReplayTools(args.replay_dir), journal=journal,
        score_preview=(ScorePreview(fixture_book(), journal, maximin_fixture=args.dutching_maximin_fixture)
                       if args.correct_score_fixture else None),
        fixture_orders=FixtureOrders(journal) if args.orders_fixture else None,
        events=LocalEvents(event_feed) if events_enabled else None,
        agents=AgentViews(fleet_file) if agents_enabled else None,
        automation=ReplayWorker(args.offline_status_dir) if args.offline_status_dir else None))


if __name__ == "__main__":
    main()
