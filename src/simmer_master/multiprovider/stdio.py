"""Explicit providerless MCP bootstrap; the legacy gateway remains available."""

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
    if "--strategy-management" in args:
        if args[:2] != ["--without-simmer", "--strategy-management"]:
            parser = argparse.ArgumentParser(description=__doc__)
            parser.error("Strategy management requires explicit providerless bootstrap")
        from ..strategy_management_stdio import main as strategy_main
        return strategy_main(args[2:])
    if "--without-simmer" not in args:
        from .simmer_plugin import SIMMER
        return SIMMER.serve_stdio(args)
    if args != ["--without-simmer"]:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.error("--without-simmer cannot be combined with provider options")
    return asyncio.run(_serve_core())


if __name__ == "__main__":
    main()
