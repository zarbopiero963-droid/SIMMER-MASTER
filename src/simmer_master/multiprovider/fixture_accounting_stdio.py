"""Private local read-only MCP for one operator-bound synthetic history."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
import hashlib
import re
import sqlite3

from mcp import types
from mcp.server.stdio import stdio_server

from .core import Environment, Profile
from .fixture_accounting import FixtureAccounting, _scope, _json
from .ledger import Account

_AGGREGATE = 'fixture_accounting_aggregate'
_STRATEGY = 'fixture_accounting_strategy'
_PAGE_FIELDS = {'page_size':{'type':'integer','minimum':1,'maximum':100},
                'cursor':{'type':'string','pattern':'^[0-9a-f]{64}:[1-9][0-9]{0,4}$'}}


def _page(common, data, args):
    size=args.get('page_size',100)
    if type(size) is not int or not 1<=size<=100:
        raise ValueError('Invalid fixture report page size')
    digest=hashlib.sha256(_json([common,data]).encode()).hexdigest()
    positions=data['positions']
    cursor=args.get('cursor')
    offset=0
    if 'cursor' in args:
        if type(cursor) is not str or not re.fullmatch(r'[0-9a-f]{64}:[1-9][0-9]{0,4}',cursor):
            raise ValueError('Invalid fixture cursor')
        bound,raw=cursor.split(':')
        offset=int(raw)
        if bound!=digest or offset>=len(positions):
            raise ValueError('Fixture snapshot changed or cursor is outside result')
    end=min(offset+size,len(positions))
    return data | {'positions':positions[offset:end], 'positions_total':len(positions),
                   'positions_offset':offset,'next_cursor':f'{digest}:{end}' if end<len(positions) else None}



def _denied():
    return types.CallToolResult(isError=True, content=[types.TextContent(type='text', text='FIXTURE_REPORT_DENIED_OR_UNAVAILABLE')])


def report_server(path, account):
    _scope(account)
    FixtureAccounting.read_report(path, account)  # Existing DB only; never initialize through MCP.
    server = sdk_compat.new_server('simmer-master-fixture-accounting')
    annotations = types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [types.Tool(name=_AGGREGATE, description='Inspect aggregate historical synthetic bookkeeping (not provider balances).',
                           inputSchema={'type':'object','properties':_PAGE_FIELDS,'additionalProperties':False}, annotations=annotations),
                types.Tool(name=_STRATEGY, description='Inspect historical synthetic bookkeeping for one strategy in the configured fixture account.',
                           inputSchema={'type':'object','properties':{'strategy':{'type':'string','minLength':1}} | _PAGE_FIELDS,
                                        'required':['strategy'],'additionalProperties':False}, annotations=annotations)]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def read(name, args):
        if type(args) is not dict or (name == _AGGREGATE and not set(args)<=set(_PAGE_FIELDS)) or (
            name == _STRATEGY and ('strategy' not in args or not set(args)<=set(_PAGE_FIELDS)|{'strategy'} or type(args['strategy']) is not str)) or name not in (_AGGREGATE,_STRATEGY):
            return _denied()
        try:
            r = FixtureAccounting.read_report(path, account)
            common = {'environment':r['environment'],'source':r['source'],'executable':False,'scope':r['scope'], 'receipt_count':r['receipt_count'],
                      'mark_observed':r['mark_observed'],'mark_status':r['mark_status'],'integrity':r['integrity']}
            if name == _AGGREGATE:
                data=r['aggregate'] | {'strategy_ids':sorted(r['strategies'])}
                return common | {'aggregate':_page(common | {'view':'aggregate'},data,args)}
            return common | {'strategy':args['strategy'],'report':_page(common | {'view':'strategy','strategy':args['strategy']},r['strategies'][args['strategy']],args)}
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
            return _denied()

    delegate = sdk_compat.call_tool_delegate(server)

    async def dispatch(request):
        if request.params.name not in (_AGGREGATE,_STRATEGY):
            return types.ServerResult(_denied())
        return await delegate(request)

    sdk_compat.set_call_tool_delegate(server, dispatch)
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
