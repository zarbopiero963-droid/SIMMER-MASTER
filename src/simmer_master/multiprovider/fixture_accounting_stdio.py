"""Private local read-only MCP for one operator-bound synthetic history."""
import argparse
import asyncio
import sqlite3

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .core import Environment, Profile
from .fixture_accounting import FixtureAccounting, _scope
from .ledger import Account

_AGGREGATE = 'fixture_accounting_aggregate'
_STRATEGY = 'fixture_accounting_strategy'


def _denied():
    return types.CallToolResult(isError=True, content=[types.TextContent(type='text', text='FIXTURE_REPORT_DENIED_OR_UNAVAILABLE')])


def report_server(path, account):
    _scope(account)
    FixtureAccounting.read_report(path, account)  # Existing DB only; never initialize through MCP.
    server = Server('simmer-master-fixture-accounting')
    annotations = types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    @server.list_tools()
    async def list_tools():
        return [types.Tool(name=_AGGREGATE, description='Inspect aggregate historical synthetic bookkeeping (not provider balances).',
                           inputSchema={'type':'object','properties':{},'additionalProperties':False}, annotations=annotations),
                types.Tool(name=_STRATEGY, description='Inspect historical synthetic bookkeeping for one strategy in the configured fixture account.',
                           inputSchema={'type':'object','properties':{'strategy':{'type':'string','minLength':1}},
                                        'required':['strategy'],'additionalProperties':False}, annotations=annotations)]

    @server.call_tool(validate_input=False)
    async def read(name, args):
        if type(args) is not dict or (name == _AGGREGATE and args) or (
            name == _STRATEGY and (set(args) != {'strategy'} or type(args['strategy']) is not str)) or name not in (_AGGREGATE,_STRATEGY):
            return _denied()
        try:
            r = FixtureAccounting.read_report(path, account)
            common = {'environment':r['environment'],'source':r['source'],'executable':False,'scope':r['scope'], 'receipt_count':r['receipt_count']}
            if name == _AGGREGATE:
                return common | {'aggregate':r['aggregate']}
            return common | {'strategy':args['strategy'],'report':r['strategies'][args['strategy']]}
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
            return _denied()

    delegate = server.request_handlers[types.CallToolRequest]

    async def dispatch(request):
        if request.params.name not in (_AGGREGATE,_STRATEGY):
            return types.ServerResult(_denied())
        return await delegate(request)

    server.request_handlers[types.CallToolRequest] = dispatch
    return server


async def _serve(path, account):
    server = report_server(path, account)
    async with stdio_server() as (reader, writer):
        await server.run(reader,writer,server.create_initialization_options())


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--mode', required=True, choices=['FIXTURE'])
    cli.add_argument('--db', required=True)
    cli.add_argument('--fixture-provider', required=True)
    cli.add_argument('--account', required=True)
    cli.add_argument('--portfolio', required=True)
    cli.add_argument('--currency', required=True)
    a = cli.parse_args(argv)
    try:
        asyncio.run(_serve(a.db, Account(Profile(a.fixture_provider,Environment.FIXTURE),a.account,a.portfolio,a.currency)))
    except (ValueError, OSError, sqlite3.Error):
        cli.error('An existing explicitly scoped synthetic history is required')


if __name__ == '__main__':
    main()
