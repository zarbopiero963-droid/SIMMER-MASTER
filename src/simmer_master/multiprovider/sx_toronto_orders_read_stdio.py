"""Private local MCP: owner Toronto existing-order reads; no execution."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
import re
import threading

from mcp import types
from mcp.server.stdio import stdio_server

from ..mcp.registry import Registry
from .sx_toronto_orders_read import TorontoOrdersRead,OrdersReadBinding,ActiveOrderPager,ORDERS_READ,_HEX,_CLIENT,_CURSOR
from .sx_toronto_runtime import load_read_env,_binding,_transport,_curl_get,ReadConfig
from .sx_v3_read import ORIGIN,ReadError
from .sx_safe import TORONTO_CHAIN_ID

ACTIVE='sm_sx_toronto_owner_orders_active'
BY_ID='sm_sx_toronto_owner_order_by_id'
BATCH='sm_sx_toronto_owner_orders_by_ids'
BY_CLIENT='sm_sx_toronto_owner_order_by_client_id'
_NAMES=(ACTIVE,BY_ID,BATCH,BY_CLIENT)


def _object(props,required=None):
    return {'type':'object','properties':props,'required':list(props) if required is None else required,'additionalProperties':False}


def orders_read_registry(reader):
    if type(reader) is not TorontoOrdersRead: raise ValueError('SX_ORDER_INVALID_READ_BINDING')
    pager=ActiveOrderPager(reader)
    order_id={'type':'string','pattern':'^'+_HEX+'$'}
    tag={'type':'string','pattern':'^'+_CLIENT+'$'}
    cursor={'type':'string','pattern':'^'+_CURSOR+'$'}
    filters=_object({'marketHash':order_id,'eventId':{'type':'string','minLength':2,'maxLength':64},
                     'sortBy':{'enum':['createdAt','event','totalBetSize']},'sortAsc':{'type':'boolean'},'perPage':{'type':'integer','minimum':1,'maximum':100}},[])
    filters['not']={'required':['marketHash','eventId']}
    active=_object({'filters':filters,'cursor':cursor},[]);active['oneOf']=[_object({'filters':filters}),_object({'cursor':cursor})]
    schemas={ACTIVE:active,BY_ID:_object({'order_id':order_id}),BATCH:_object({'order_ids':{'type':'array','items':order_id,'minItems':1,'maxItems':100,'uniqueItems':True}}),BY_CLIENT:_object({'client_id':tag})}
    row=_object({'id':order_id,'marketHash':order_id,'eventId':{'type':'string'},'clientOrderId':{'anyOf':[tag,{'type':'null'}]},
                 'isBettingOutcomeOne':{'type':'boolean'},'percentageOdds':{'type':'string'},'totalBetSize':{'type':'string'},'remainingSize':{'type':'string'},
                 'status':{'enum':['PENDING','ACTIVE','INACTIVE']},'inactiveReason':{'type':['string','null']},'inactiveReasonState':{'enum':['KNOWN','ABSENT','UNRECOGNIZED']},
                 'expiry':{'type':['string','null']},'expiryState':{'enum':['VALUE','NULL','NOT_RETURNED']},'createdAt':{'type':'string'},'updatedAt':{'type':'string'},'settlement':{'const':'NOT_INFERRED'},'executable':{'const':False}})
    props={'source':{'const':reader.source},'environment':{'const':'TORONTO'},'scope':{'const':'OWNER_ORDERS_READ'},
           'orders':{'type':'array','items':row,'maxItems':100},'coverage':{'type':'string'},'not_returned':{'type':'array','items':order_id},
           'settlement':{'const':'NOT_INFERRED'},'executable':{'const':False}}
    active_out=props|{'nextCursor':{'anyOf':[cursor,{'type':'null'}]},'complete_active_traversal':{'type':'boolean'},'atomic_snapshot':{'const':False},'freshness':{'enum':['WITHIN_READ_WINDOW','HISTORICAL_PAGE_REPLAY','UNAVAILABLE']}}
    contracts=[{'name':n,'description':'Read existing own Toronto order observations; not an order transmission or settlement history.',
                'inputSchema':schemas[n],'outputSchema':_object(active_out if n==ACTIVE else props)} for n in _NAMES]
    registry=Registry(contracts,{n:n for n in _NAMES},scopes={n:'toronto_owner_orders_read' for n in _NAMES})
    def denied():
        return types.CallToolResult(isError=True,content=[types.TextContent(type='text',text='SX_ORDER_READ_DENIED_OR_UNAVAILABLE')])

    def call(name,args):
        if name not in _NAMES or not registry.accepts(name,'inputSchema',args): return denied()
        try:
            if name==ACTIVE: out=pager.resume(args['cursor']) if 'cursor' in args else pager.open(args['filters'])
            elif name==BY_ID: out=reader.by_id(args['order_id'])
            elif name==BATCH: out=reader.batch(args['order_ids'])
            else: out=reader.by_client_id(args['client_id'])
            out.pop('next_key_internal',None)
            if name==ACTIVE: out.setdefault('atomic_snapshot',False)
            if not registry.accepts(name,'outputSchema',out): return denied()
            return out
        except ValueError as exc:
            code=str(exc)
            if code in ('SX_ORDER_UNAUTHENTICATED','SX_ORDER_DENIED','SX_ORDER_RATE_LIMIT','SX_ORDER_UNAVAILABLE','SX_ORDER_CURSOR_UNAVAILABLE','SX_ORDER_TRANSPORT_FAILED'):
                return types.CallToolResult(isError=True,content=[types.TextContent(type='text',text=code)])
            return denied()
    return contracts,registry,call,denied


def orders_read_server(reader):
    _,registry,call,denied=orders_read_registry(reader)
    server=sdk_compat.new_server('simmer-master-toronto-owner-orders-read')

    @sdk_compat.register_list_tools(server)
    async def tools(): return registry.tools()

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def run(name,args): return call(name,args)

    delegate=sdk_compat.call_tool_delegate(server)
    async def dispatch(request):
        if request.params.name not in _NAMES: return types.ServerResult(denied())
        return await delegate(request)
    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


def build_owner_read_runtime(config, *, request=_curl_get):
    """Explicit key/metadata proxy preflight, separate GET-only route allowlist."""
    if type(config) is not ReadConfig or not callable(request): raise ValueError('SX_ORDER_INVALID_READ_BINDING')
    gate=[threading.Lock(),0.0,0.0]
    bound=_binding(config,request,_gate=gate)
    account=bound.get('account')
    binding=OrdersReadBinding(account,TORONTO_CHAIN_ID,frozenset({ORDERS_READ}))
    def get(url,pairs):
        if not url.startswith(ORIGIN): raise ValueError('SX_ORDER_SCOPE_MISMATCH')
        path=url[len(ORIGIN):]
        if (path not in ('/orders-v3','/orders-v3/batch') and
            not re.fullmatch('/orders-v3/'+_HEX,path) and not re.fullmatch('/orders-v3/client/'+_CLIENT,path)):
            raise ValueError('SX_ORDER_SCOPE_MISMATCH')
        return _transport(frozenset({path}),gate,request,config.key)(url,pairs)
    return orders_read_server(TorontoOrdersRead(binding,get,source='TORONTO_HTTPS_GET' if request is _curl_get else 'ISOLATED_FIXTURE'))


async def _serve(server):
    async with stdio_server() as (reader,writer):
        await server.run(reader,writer,server.create_initialization_options())


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--read-env',required=True)
    args=cli.parse_args(argv)
    try:
        asyncio.run(_serve(build_owner_read_runtime(load_read_env(args.read_env))))
    except (ValueError,ReadError,OSError):
        cli.error('Toronto existing-order read binding unavailable')


if __name__=='__main__':main()
