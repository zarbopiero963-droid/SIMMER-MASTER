"""Private, explicitly configured read-only Polymarket PAPER observation MCP."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
from contextlib import suppress

from mcp import types
from mcp.server.stdio import stdio_server

from .polymarket_market_stream import FeedError, MarketFeed, find_market, open_market_socket
from .polymarket_public import PolymarketPublicRead, ReadError

_TOOL = "paper_polymarket_public_view"
_SCHEMA = {"type": "object", "properties": {"mode": {"const": "PAPER"},
            "asset_id": {"type": "string", "pattern": "^[1-9][0-9]{0,77}$"}},
           "required": ["mode", "asset_id"], "additionalProperties": False}


def _error(code):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])


def observation_server(feed, *, transport_label="INJECTED_NOT_QUALIFIED"):
    """Read an existing in-process view. Tool calls never touch the network."""
    if type(feed) is not MarketFeed or transport_label not in ("INJECTED_NOT_QUALIFIED", "POLYMARKET_PUBLIC"):
        raise ValueError("Trusted PAPER feed required")
    s = sdk_compat.new_server("simmer-master-polymarket-paper-observation")

    @sdk_compat.register_list_tools(s)
    async def list_tools():
        return [types.Tool(name=_TOOL, description="Inspect one configured public Polymarket asset for PAPER.",
                           inputSchema=_SCHEMA, annotations=types.ToolAnnotations(
                               readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))]

    @sdk_compat.register_call_tool(s, validate_input=False)
    async def read(name, args):
        if name != _TOOL or type(args) is not dict or set(args) != {"mode", "asset_id"}:
            return _error("PAPER_OBSERVATION_DENIED")
        asset = args.get("asset_id")
        if type(asset) is not str or args.get("mode") != "PAPER" or asset not in feed.assets:
            return _error("PAPER_OBSERVATION_DENIED")
        try:
            state, book, trade = feed.snapshot_view(asset)
        except FeedError:
            return _error("PAPER_OBSERVATION_UNAVAILABLE")
        def levels(seq):
            return [[format(p, "f"), format(q, "f")] for p, q in seq]
        lifecycle = feed.lifecycle if feed.generation is not None else None
        return {"mode": "PAPER", "source": transport_label, "continuity": "NOT_PROVEN",
                "condition_id": feed.condition, "asset_id": asset, "state": state,
                "book": None if book is None else {
                    "source": book.source, "timestamp_ms": book.stamp, "received_ms": book.received_ms,
                    "bids": levels(book.bids), "asks": levels(book.asks)},
                "last_trade_price": None if trade is None else {
                    "timestamp_ms": trade.stamp, "received_ms": trade.received_ms,
                    "price": format(trade.price, "f"),
                    "size": format(trade.quantity, "f"), "side": trade.side},
                "resolution_notice": None if lifecycle is None else {
                    "timestamp_ms": lifecycle[0], "winning_asset_id": lifecycle[1],
                    "winning_outcome": lifecycle[2], "source": "WS_NOTICE_NOT_SETTLEMENT"},
                "rest_resolution_state_at_reseed": feed.rest_resolution,
                "explicit_terminal_rest_seen": feed.rest_terminal_seen}
    delegate = sdk_compat.call_tool_delegate(s)

    async def dispatch(request):
        # The stock SDK logs unknown tool names. Do not send untrusted names
        # through that branch; no other capability exists in this server.
        if request.params.name != _TOOL:
            return types.ServerResult(_error("PAPER_OBSERVATION_DENIED"))
        return await delegate(request)

    sdk_compat.set_call_tool_delegate(s, dispatch)
    return s


async def _serve(feed):
    async def observe():
        with suppress(FeedError):
            await feed.run(open_market_socket)
    task = asyncio.create_task(observe())
    try:
        s = observation_server(feed, transport_label="POLYMARKET_PUBLIC")
        async with stdio_server() as (reader, writer):
            await s.run(reader, writer, s.create_initialization_options())
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--operating-mode", required=True, choices=["PAPER"])
    cli.add_argument("--public-feed", required=True, choices=["POLYMARKET"])
    cli.add_argument("--condition", required=True)
    cli.add_argument("--protocol-version", required=True, choices=["v1", "v2"])
    cli.add_argument("--freshness-ms", required=True, type=int)
    cli.add_argument("--include-resolution", action="store_true")
    args = cli.parse_args(argv)
    try:
        rest = PolymarketPublicRead.direct()
        row = find_market(rest, args.condition, args.protocol_version)
        feed = MarketFeed(rest=rest, catalog_row=row, freshness_ms=args.freshness_ms,
                          include_resolution=args.include_resolution)
    except (FeedError, ReadError, ValueError, KeyError):
        cli.error("A single identified public market is required.")
    asyncio.run(_serve(feed))


if __name__ == "__main__":
    main()
