"""Providerless MCP bootstrap of the strategy management server."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
import sys


async def _serve_core():
    from mcp.server.stdio import stdio_server

    server = sdk_compat.new_server("simmer-master-core")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        # No adapter is registered. Never expose a fixture or choose a
        # different provider to stand in for the missing capabilities.
        return []

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    # Accepted, without effect, from launchers written before the provider was removed.
    if args[:1] == ["--without-simmer"]:
        del args[0]
    if args[:1] == ["--strategy-management"]:
        from ..strategy_management_stdio import main as strategy_main
        return strategy_main(args[1:])
    if args:
        argparse.ArgumentParser(description=__doc__).error("Unknown option; only --strategy-management is supported")
    return asyncio.run(_serve_core())


if __name__ == "__main__":
    main()
