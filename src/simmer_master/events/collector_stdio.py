"""Opt-in local read-only MCP for an explicitly wired collector."""

from simmer_master.mcp import sdk_compat
from collections.abc import Iterable
from datetime import datetime, timezone

from .collector import Collector, Stream

TOOL = "sm_collector_snapshot"
_SCOPE = ("provider", "environment", "market_id", "feed", "transport")


def _scope(stream):
    return (stream.market.profile.provider, stream.market.profile.environment.value,
            stream.market.native_id, stream.feed, stream.transport.value)


def market_data_server(collector: Collector, streams: Iterable[Stream], *, clock=None):
    """Owner wiring only; client arguments select a permitted exact scope."""
    from mcp.types import TextContent, Tool
    import json

    scope_index = {_scope(key): key for key in streams}
    if not scope_index:
        raise ValueError("An explicit collector read allowlist is required")
    if clock is None:
        clock = lambda: datetime.now(timezone.utc)
    server = sdk_compat.new_server("simmer-master-collector-local")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [Tool(
            name=TOOL,
            description="Local collector snapshot; stale or unavailable data is not returned as market values.",
            inputSchema={"type": "object", "properties": {k: {"type": "string", "minLength": 1} for k in _SCOPE},
                         "required": list(_SCOPE), "additionalProperties": False},
        )]

    @sdk_compat.register_call_tool(server)
    async def call_tool(name, arguments):
        if name != TOOL or type(arguments) is not dict or set(arguments) != set(_SCOPE) or not all(
                type(arguments[k]) is str for k in _SCOPE):
            raise ValueError("Invalid collector query")
        scope = tuple(arguments[k] for k in _SCOPE)
        if scope not in scope_index:
            raise ValueError("Collector stream outside allowed scope")
        view = collector.read(scope_index[scope], now=clock())
        return [TextContent(type="text", text=json.dumps({
            "schema": "collector.snapshot.v1", "scope": dict(zip(_SCOPE, scope)),
            "status": view.status, "continuity": view.continuity, "sequence": view.sequence,
            "source_at": view.source_at.isoformat() if view.source_at else None,
            "received_at": view.received_at.isoformat() if view.received_at else None,
            "oldest_source_at": view.oldest_source_at.isoformat() if view.oldest_source_at else None,
            "field_source_at": ({k: ts.isoformat() for k, ts in view.field_source_at}
                                if view.status == "fresh" else None),
            "values": dict(view.values) if view.status == "fresh" else None,
        }, ensure_ascii=True))]

    return server


async def serve_market_data_stdio(collector: Collector, streams: Iterable[Stream]):
    from mcp.server.stdio import stdio_server

    server = market_data_server(collector, streams)
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())
