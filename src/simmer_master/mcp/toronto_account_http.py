"""Private, separately authorized owner-account MCP resource, no deployment."""

from simmer_master.mcp import sdk_compat
from dataclasses import dataclass
import anyio
from mcp import types

from .toronto_http import TorontoOAuth, _https, _protected_app
from .oauth import HTTPSIntrospection
from .registry import Registry
from ..multiprovider.sx_mcp import _object, _query_schema, _tool_name
from ..multiprovider.sx_toronto_account_read import ACCOUNT_OPS, POINT_OPS, AccountRead, _PAGES, _CURSOR, _TRADE_ID
from ..multiprovider.sx_toronto_orders_read_stdio import orders_read_registry
from ..multiprovider.sx_toronto_runtime import load_read_env, _curl_get
from ..multiprovider.sx_v3_contract import ROUTES
from ..multiprovider.sx_v3_read import ReadError

PATH='/mcp/account'
WELL_KNOWN='/.well-known/oauth-protected-resource/mcp/account'
ACCOUNT='toronto:account:read'
ORDERS='toronto:orders:read'


@dataclass(frozen=True)
class AccountOAuth(TorontoOAuth):
    def __post_init__(self):
        _https(self.issuer)
        if (_https(self.resource).path!=PATH or type(self.subject) is not str or not self.subject.strip()
            or not callable(self.introspect) or not callable(self.clock)):
            raise ValueError('Exact Toronto private account OAuth binding required')

    async def verify(self,token):
        return await self._verify(token,ACCOUNT,ORDERS)


def _server(reader, include_orders):
    if type(reader) is not AccountRead or type(include_orders) is not bool: raise ValueError('Invalid account reader')
    contracts=[];handlers={}
    for operation in ACCOUNT_OPS:
        path,scope,spec,_,_=ROUTES[operation]
        if scope!='ACCOUNT_READ' or 'userAddress' in spec: raise ValueError('Unexpected account contract')
        name='sm_sx_toronto_owner_'+_tool_name(operation).removeprefix('sm_sx_')
        props={k:_query_schema(kind,rules) for k,(kind,_,rules) in spec.items() if k!='nextKey'}
        if 'marketHash' in props: props['marketHash']['pattern']=r'^0x[0-9a-fA-F]{64}$'
        filters=_object(props,[k for k,(_,req,_) in spec.items() if req and k!='nextKey'])
        schema=_object({'filters':filters})
        if operation in _PAGES:
            cursor={'type':'string','pattern':'^'+_CURSOR.pattern.removesuffix(r'\Z')+'$'}
            schema=_object({'filters':filters,'cursor':cursor},[])
            schema['oneOf']=[_object({'filters':filters}),_object({'cursor':cursor})]
        output=_object({'source':{'const':reader.source},'reference_environment':{'const':'TORONTO'},
                        'scope':{'const':'OWNER_ACCOUNT_READ'},'operation':{'const':operation},
                        'data':{'type':'object'},'nextCursor':{'type':['string','null']},
                        'coverage':{'enum':['NON_ATOMIC_PROVIDER_PAGE','SCOPED_OBSERVATION']},
                        'freshness':{'enum':['OBSERVED_NOW','HISTORICAL_PAGE_REPLAY']},
                        'settlement':{'const':'NOT_INFERRED'},'executable':{'const':False}})
        contracts.append({'name':name,'description':'Read the pinned owner’s existing Toronto account observation. No execution or accounting inference.',
                          'inputSchema':schema,'outputSchema':output})
        handlers[name]=operation
    for operation in POINT_OPS:
        name='sm_sx_toronto_owner_'+_tool_name(operation).removeprefix('sm_sx_')
        schema=_object({'trade_id':{'type':'string','pattern':'^'+_TRADE_ID+'$'}} if operation=='getTradeV3ById' else {})
        output=_object({'source':{'const':reader.source},'reference_environment':{'const':'TORONTO'},
                        'scope':{'const':'OWNER_ACCOUNT_READ'},'operation':{'const':operation},
                        'data':{'type':'object'},'nextCursor':{'type':'null'},
                        'coverage':{'enum':['SCOPED_OBSERVATION','NOT_RETURNED_UNKNOWN']},
                        'freshness':{'const':'OBSERVED_NOW'},'settlement':{'const':'NOT_INFERRED'},
                        'executable':{'const':False}})
        contracts.append({'name':name,'description':'Read one existing owner trade or privacy state; no change or operation.',
                          'inputSchema':schema,'outputSchema':output})
        handlers[name]=operation
    order_call=None
    order_names=set()
    if include_orders:
        order_contracts,_,order_call,_=orders_read_registry(reader.orders)
        contracts.extend(order_contracts)
        order_names={c['name'] for c in order_contracts}
    registry=Registry(contracts,{n:n for n in set(handlers)|order_names},
                      scopes={n:('toronto_owner_orders_read' if n in order_names else 'toronto_owner_account_read')
                              for n in set(handlers)|order_names})
    server=sdk_compat.new_server('simmer-master-toronto-private-account-read')
    # The per-server order pager is serialized along with the owner reader.
    def denied(code='TOR_ACCOUNT_READ_DENIED_OR_UNAVAILABLE'):
        return types.CallToolResult(isError=True,content=[types.TextContent(type='text',text=code)])

    @sdk_compat.register_list_tools(server)
    async def list_tools(): return registry.tools()

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name,args):
        if not registry.accepts(name,'inputSchema',args): return denied()
        def execute():
            with reader._lock:
                if name in order_names: return order_call(name,args)
                return reader.point(handlers[name],**args) if handlers[name] in POINT_OPS else reader.read(handlers[name],**args)
        try:
            result=await anyio.to_thread.run_sync(execute)
        except ReadError as e:
            return denied('SX_'+e.code if e.code in {
                'PROVIDER_BAD_REQUEST','PROVIDER_UNAUTHENTICATED','PROVIDER_DENIED','PROVIDER_NOT_FOUND',
                'PROVIDER_RATE_LIMIT','PROVIDER_UNAVAILABLE','TOR_ACCOUNT_CURSOR_UNAVAILABLE','TOR_ACCOUNT_CURSOR_DRIFT',
                'TORONTO_CHAIN_MISMATCH','TORONTO_OWNER_MISMATCH','WALLET_RESPONSE_IDENTITY_MISMATCH'
            } else 'TOR_ACCOUNT_READ_DENIED_OR_UNAVAILABLE')
        except Exception:
            return denied()
        if type(result) is types.CallToolResult: return result
        if not registry.accepts(name,'outputSchema',result): return denied()
        return result

    delegate=sdk_compat.call_tool_delegate(server)
    async def dispatch(request):
        if request.params.name not in registry.dispatch: return types.ServerResult(denied())
        return await delegate(request)
    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


def _app(*,port,oauth,reader):
    if type(oauth) is not AccountOAuth or type(reader) is not AccountRead:
        raise ValueError('Explicit owner account binding required')
    return _protected_app(port=port,oauth=oauth,path=PATH,well_known=WELL_KNOWN,
                          required_scope=ACCOUNT,extra_scope=ORDERS,
                          basic=_server(reader,False),extended=_server(reader,True),private_serial=True)


def application(*,port,issuer,resource,subject,introspection_url,
                introspection_client_id,introspection_client_secret,read_env):
    """Trusted assembly only, dedicated resource, pin required. Does not listen."""
    _https(introspection_url)
    oauth=AccountOAuth(issuer,resource,subject,HTTPSIntrospection(
        introspection_url,introspection_client_id,introspection_client_secret))
    reader=AccountRead(load_read_env(read_env),request=_curl_get)
    return _app(port=port,oauth=oauth,reader=reader)
