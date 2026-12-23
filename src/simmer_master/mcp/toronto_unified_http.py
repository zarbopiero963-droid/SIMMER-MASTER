"""Opt-in single Toronto read resource. Offline assembly, never a deployment."""
from dataclasses import dataclass
import threading
from mcp import types
from . import sdk_compat, toronto_http as catalog, toronto_account_http as owner
from .oauth import HTTPSIntrospection
from ..multiprovider.sx_mcp import _tool_name, CAPABILITIES, CATALOG as D1_CATALOG, CONTEXT, OBSERVE
from ..multiprovider.sx_toronto_account_read import AccountRead, ACCOUNT_OPS, POINT_OPS
from ..multiprovider.sx_toronto_orders_read_stdio import _NAMES as ORDER_NAMES
from ..multiprovider.sx_toronto_runtime import load_read_env, _curl_get, _transport
from ..multiprovider.sx_v3_contract import ROUTES
from ..multiprovider.sx_v3_read import ReadError, SXV3Read, TORONTO
from ..multiprovider.sx_safe import TORONTO_CHAIN_ID

SCOPES = (catalog.CATALOG, catalog.MARKET, owner.ACCOUNT, owner.ORDERS)
ALLOWED = frozenset(SCOPES)


@dataclass(frozen=True)
class UnifiedOAuth(catalog.TorontoOAuth):
    async def verify(self, token):
        info = await self._claims(token)
        if info is None:
            return 401, False
        raw = info.get('scope')
        if type(raw) is not str:
            return 403, False
        parts = raw.split(' ')
        scopes = frozenset(parts)
        if (len(parts) != len(scopes) or not scopes <= ALLOWED
                or catalog.MARKET in scopes and catalog.CATALOG not in scopes
                or owner.ORDERS in scopes and owner.ACCOUNT not in scopes):
            return 403, False
        return 200, scopes


def _denied():
    return types.CallToolResult(isError=True, content=[
        types.TextContent(type='text', text='SX_REMOTE_UNAVAILABLE_OR_INVALID_INPUT')])


def _compose(parts, *, discovery):
    # Each part has frozen expected names and reviewed SDK2 handlers.
    route = {}
    for child, names in parts:
        for name in names:
            if name in route:
                raise ValueError('Unified read name collision')
            route[name] = sdk_compat.call_tool_delegate(child)
    server = sdk_compat.new_server('simmer-master-sx-toronto-remote-discovery-read'
                                   if discovery else 'simmer-master-sx-toronto-remote-read')

    async def listing(ctx, params):
        tools = []
        for child, names in parts:
            result = await child.get_request_handler('tools/list').handler(ctx, params)
            if (len(result.tools) != len(names) or {t.name for t in result.tools} != names
                    or any(t.annotations is None or t.annotations.read_only_hint is not True
                           or t.annotations.destructive_hint is not False for t in result.tools)):
                raise ValueError('Unified read contract mismatch')
            tools.extend(result.tools)
        return types.ListToolsResult(tools=sorted(tools, key=lambda t: t.name))

    async def call(ctx, params):
        delegate = route.get(params.name)
        if delegate is None:
            return _denied()
        try:
            await listing(ctx, types.PaginatedRequestParams())
        except Exception:
            return _denied()
        return await delegate(ctx, params)

    server.add_request_handler('tools/list', types.PaginatedRequestParams, listing)
    sdk_compat.set_call_tool_delegate(server, call)
    return server


def _app(*, port, oauth, public, market, reader, source, discovery=False):
    if (type(oauth) is not UnifiedOAuth or type(reader) is not AccountRead
            or market is None or type(discovery) is not bool):
        raise ValueError('Explicit pinned unified read assembly required')
    factory = catalog._discovery_server if discovery else catalog._server
    helpers = {CAPABILITIES, D1_CATALOG, CONTEXT, OBSERVE} if discovery else set()
    public_variants, account_variants = [], []
    for extended in (False, True):
        names = frozenset({_tool_name(op) for op in (*catalog.CATALOG_OPS,
                           *(catalog.MARKET_OPS if extended else ()))} | helpers)
        scopes = frozenset({catalog.CATALOG, catalog.MARKET} if extended else {catalog.CATALOG})
        public_variants.append((scopes, (factory(public, market if extended else None, source=source), names)))
        names = frozenset({'sm_sx_toronto_owner_' + _tool_name(op).removeprefix('sm_sx_')
                           for op in (*ACCOUNT_OPS, *POINT_OPS)} | (set(ORDER_NAMES) if extended else set()))
        scopes = frozenset({owner.ACCOUNT, owner.ORDERS} if extended else {owner.ACCOUNT})
        account_variants.append((scopes, (owner._server(reader, extended), names)))
    managers = {}
    for a, pa in [(frozenset(), None), *public_variants]:
        for b, pb in [(frozenset(), None), *account_variants]:
            if a or b:
                managers[a | b] = _compose(tuple(x for x in (pa, pb) if x is not None), discovery=discovery)
    return catalog._protected_app(port=port, oauth=oauth, path=catalog.PATH, well_known=catalog.WELL_KNOWN,
        required_scope=catalog.CATALOG, extra_scope=catalog.MARKET, basic=None, extended=None, private_serial=True,
        scope_servers=managers, supported_scopes=SCOPES)


def application(*, port, issuer, resource, subject, introspection_url, introspection_client_id,
                introspection_client_secret, read_env, discovery=False):
    """Explicit assembly only; no listening, public deployment or OAuth enrolment."""
    catalog._https(introspection_url)
    oauth = UnifiedOAuth(issuer, resource, subject, HTTPSIntrospection(
        introspection_url, introspection_client_id, introspection_client_secret))
    reader = AccountRead(load_read_env(read_env), request=_curl_get)
    # Shared request guard and quota across the fixed GET-only surfaces.
    public = _transport(frozenset(ROUTES[op][0] for op in catalog.CATALOG_OPS), reader._gate, reader._guarded)
    market = _transport(frozenset(ROUTES[op][0] for op in catalog.MARKET_OPS), reader._gate, reader._guarded, reader._key)
    lock = threading.Lock()
    pinned = False

    def checked(transport):
        def read(url, pairs):
            nonlocal pinned
            with lock:
                if not pinned:
                    metadata = SXV3Read(TORONTO, public_transport=public).read('getMetadataObv3')['data']
                    domain = metadata.get('domain')
                    if (type(metadata.get('chainId')) is not int or metadata['chainId'] != TORONTO_CHAIN_ID
                            or type(domain) is not dict or type(domain.get('chainId')) is not int
                            or domain['chainId'] != TORONTO_CHAIN_ID):
                        raise ReadError('TORONTO_CHAIN_MISMATCH')
                    pinned = True
            return transport(url, pairs)
        return read

    return _app(port=port, oauth=oauth, public=checked(public), market=checked(market), reader=reader,
                source='TORONTO_HTTPS_GET', discovery=discovery)
