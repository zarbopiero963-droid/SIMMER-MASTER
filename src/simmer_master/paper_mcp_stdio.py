"""Private PAPER-only MCP inspection over STDIO. No provider or orders."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
import sqlite3

from mcp import types
from mcp.server.stdio import stdio_server

from .execution.paper import PaperLedger


_OPERATIONS = {
    "paper_state": ("Read local PAPER virtual balance, basis and positions.", False),
    "paper_audit": ("Reconcile local PAPER receipts, balance, positions and realized P&L.", False),
    "paper_receipt": ("Read a local simulated receipt by its ledger sequence.", True),
}


def _schema(receipt):
    props = {"mode": {"type": "string", "const": "PAPER"}}
    if receipt:
        props["sequence"] = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def inspection_server(ledger):
    server = sdk_compat.new_server("simmer-master-paper-inspection")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [
            types.Tool(name=name, description=description, inputSchema=_schema(receipt),
                       annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                                         idempotentHint=True, openWorldHint=False))
            for name, (description, receipt) in _OPERATIONS.items()
        ]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call_tool(name, arguments):
        if name not in _OPERATIONS:
            return _error("PAPER_TOOL_UNAVAILABLE")
        receipt = _OPERATIONS[name][1]
        if (type(arguments) is not dict or set(arguments) != set(_schema(receipt)["required"])
                or type(arguments.get("mode")) is not str or arguments["mode"] != "PAPER"):
            return _error("EXPLICIT_PAPER_MODE_AND_EXACT_ARGUMENTS_REQUIRED")
        if receipt and (type(arguments["sequence"]) is not int or not 1 <= arguments["sequence"] <= 2**53 - 1):
            return _error("INVALID_PAPER_RECEIPT_SEQUENCE")
        try:
            if name == "paper_state":
                data = await asyncio.to_thread(ledger.state)
            elif name == "paper_audit":
                data = await asyncio.to_thread(ledger.audit)
            else:
                data = await asyncio.to_thread(ledger.receipt, arguments["sequence"])
                if data is None:
                    return _error("PAPER_RECEIPT_NOT_FOUND")
        except (ValueError, sqlite3.Error, OSError):
            return _error("PAPER_INSPECTION_FAILED")
        return {"source": "LOCAL_PAPER_NOT_PROVIDER", "mode": "PAPER", "data": data}

    return server


def _error(code):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])


async def _serve(ledger):
    server = inspection_server(ledger)
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect one existing PAPER-only ledger via MCP STDIO.")
    parser.add_argument("--operating-mode", required=True, choices=["PAPER"])
    parser.add_argument("--paper-root", required=True)
    parser.add_argument("--paper-account", required=True)
    parser.add_argument("--opening-cash", required=True)
    parser.add_argument("--modeled-fee-rate", required=True)
    parser.add_argument("--freshness-ms", required=True, type=int)
    args = parser.parse_args(argv)
    try:
        ledger = PaperLedger.open_existing(args.paper_root, args.paper_account, mode=args.operating_mode,
                                           opening_cash=args.opening_cash, fee_rate=args.modeled_fee_rate,
                                           freshness_ms=args.freshness_ms)
    except (ValueError, sqlite3.Error, OSError):
        parser.error("An existing matching private PAPER ledger is required.")
    asyncio.run(_serve(ledger))


if __name__ == "__main__":
    main()
