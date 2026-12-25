"""Private guided profile inventory and offline P2 descriptor preflight.

No network, credential discovery, launch command execution, account access,
service publication, financial operation or production qualification.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

from ..financial_policy import FinancialBoundaryError, enforce_discovery

# Stable owner-facing profile IDs, never environment aliases/fallbacks.
_PROFILES = MappingProxyType({
    'SX_TORONTO': ('sx_bet', 'TORONTO', 'PRIVATE_TORONTO_SETUP'),
    'SX_MAINNET_PUBLIC': ('sx_bet', 'LIVE', 'LOCAL_PUBLIC_READ_DESCRIPTOR_CHECK'),
    'SIMMER_SIM': ('simmer', 'SIM', 'EXISTING_COMPONENTS_NOT_ASSEMBLED'),
    'SIMMER_PRODUCTION_PUBLIC': ('simmer', 'LIVE', 'LOCAL_PUBLIC_READ_DESCRIPTOR_CHECK'),
    'KALSHI_DEMO': ('kalshi', 'DEMO', 'EXISTING_COMPONENTS_NOT_ASSEMBLED'),
    'KALSHI_PRODUCTION_PUBLIC': ('kalshi', 'LIVE', 'LOCAL_PUBLIC_READ_DESCRIPTOR_CHECK'),
    'POLYMARKET_PAPER': ('polymarket', 'PAPER', 'EXISTING_COMPONENTS_NOT_ASSEMBLED'),
    'POLYMARKET_DIRECT_PUBLIC': ('polymarket', 'LIVE', 'LOCAL_PUBLIC_READ_DESCRIPTOR_CHECK'),
})
PROFILES = tuple(_PROFILES)
# This inventory is the reviewed P2 registry, not a count of provider coverage.
_PUBLIC_OPS = MappingProxyType({
    'SX_MAINNET_PUBLIC': ('get_sports', 'get_leagues', 'get_active_leagues', 'get_active_fixtures',
        'get_fixture_status', 'search_events', 'get_live_scores', 'get_active_markets', 'find_markets',
        'get_popular_markets', 'get_public_trades_v3', 'get_metadata_obv3'),
    'SIMMER_PRODUCTION_PUBLIC': ('health',),
    'KALSHI_PRODUCTION_PUBLIC': ('get_series_list', 'get_series', 'get_events', 'get_event',
        'get_markets', 'get_market', 'get_market_orderbook', 'get_trades'),
    'POLYMARKET_DIRECT_PUBLIC': ('events', 'markets', 'book', 'price', 'trades', 'resolution'),
})
# Private one-owner readers: same IDs as their guides, never a profile above.
PRIVATE_READS = MappingProxyType({
    'SIMMER_OWNER_ACCOUNTING': ('simmer', 'simmer_owner_summary_stdio',
        ('sm_simmer_owner_identity_read', 'sm_simmer_owner_accounting_read'), 'P2_SIMMER_OWNER_ACCOUNTING_READ.md'),
    'POLYMARKET_OWNER_POSITIONS': ('polymarket', 'polymarket_owner_positions_stdio',
        ('sm_polymarket_owner_positions_read',), 'P2_POLYMARKET_OWNER_POSITIONS_READ.md'),
    'SX_MAINNET_OWNER_BALANCE': ('sx_bet', 'sx_mainnet_owner_balance_stdio',
        ('sm_sx_mainnet_owner_balance_read',), 'P2_SX_MAINNET_OWNER_BALANCE_READ.md'),
    'SX_MAINNET_OWNER_ACCOUNT': ('sx_bet', 'sx_mainnet_owner_account_stdio',
        ('sm_sx_mainnet_account_balance_read', 'sm_sx_mainnet_account_positions_read',
         'sm_sx_mainnet_account_orders_read', 'sm_sx_mainnet_account_trades_read',
         'sm_sx_mainnet_account_ledger_read'), 'P2_SX_MAINNET_OWNER_ACCOUNT_READ.md'),
    'KALSHI_OWNER_BALANCE': ('kalshi', 'kalshi_owner_balance_stdio',
        ('sm_kalshi_owner_balance_read',), 'P2_KALSHI_OWNER_BALANCE_READ.md'),
})
# Loader codes are fixed strings; anything else becomes PRIVATE_FILE_DENIED.
_FILE_CODES = MappingProxyType({
    'SX_TORONTO_READ_ENV_PATH': 'PRIVATE_FILE_PATH_OR_NAME',
    'SX_TORONTO_READ_ENV_UNSAFE': 'PRIVATE_FILE_MISSING_OR_UNSAFE',
    'SX_TORONTO_READ_ENV_INVALID': 'PRIVATE_FILE_FORMAT',
    'SX_MAINNET_READ_ENV_INVALID': 'PRIVATE_FILE_FORMAT',
    'KALSHI_PRODUCTION_READ_ENV_INVALID': 'PRIVATE_FILE_FORMAT',
    'CREDENTIALS_MISSING': 'PRIVATE_FILE_MISSING_OR_UNSAFE',
    'CREDENTIALS_UNREADABLE': 'PRIVATE_FILE_MISSING_OR_UNSAFE',
    'CREDENTIALS_UNSAFE': 'PRIVATE_FILE_MISSING_OR_UNSAFE',
    'CREDENTIALS_FORMAT': 'PRIVATE_FILE_FORMAT',
    'OWNER_WALLET_UNAVAILABLE': 'PRIVATE_FILE_MISSING_OR_UNSAFE',
    'OWNER_WALLET_INVALID': 'PRIVATE_FILE_FORMAT',
})
PUBLIC_PROFILES = tuple(_PUBLIC_OPS)


class ProfileSetupError(ValueError):
    """Fixed diagnostics; never echo caller-supplied values."""


def profile_plan(profile):
    if type(profile) is not str or profile not in _PROFILES:
        raise ProfileSetupError('PROFILE_NOT_SUPPORTED')
    provider, environment, state = _PROFILES[profile]
    result = {'profile': profile, 'provider': provider, 'environment': environment,
              'mode': 'PLAN_ONLY', 'setup': state, 'network': 'NOT_RUN',
              'provider_calls': 0, 'public_ingress': False, 'service_started': False,
              'account_access': False, 'execution_enabled': False,
              'operational_certification': 'NOT_RUN', 'fallback': False}
    if profile in PUBLIC_PROFILES:
        result.update({'expected_public_tools': len(_PUBLIC_OPS[profile]),
                       'credentials_required_for_this_public_profile': False,
                       'transport': 'PRIVATE_STDIO_PUBLIC_READ',
                       'next_step': 'CHECK_PUBLIC_PROFILE_OFFLINE',
                       'personal_account_and_venue_availability': 'NOT_RUN'})
    elif profile == 'SX_TORONTO':
        result.update({'next_step': 'EXISTING_TORONTO_TEMPLATE_CHECK_PAIR',
                       'catalog_profile': 'TORONTO_CATALOG_READ',
                       'account_profile': 'TORONTO_ACCOUNT_READ',
                       'unified_profile': 'TORONTO_UNIFIED_READ',
                       'unified_opt_in': True,
                       'owner_proxy_pin_required_for_unified': True,
                       'owner_proxy_pin_required_for_account': True,
                       'remote_client_qualification': 'SEPARATE_NOT_RUN'})
    else:
        result.update({'next_step': 'ASSIGN_REMAINING_PROFILE_SETUP',
                       'missing': 'GUIDED_PRIVATE_ASSEMBLY_NOT_IMPLEMENTED',
                       'credentials': 'NOT_INSPECTED'})
    return result


def _deny_io(*args, **kwargs):
    raise ProfileSetupError('PREFLIGHT_NETWORK_DENIED')


def _fixture_reader(profile):
    from ..multiprovider import production_public as p2, kalshi_public as kalshi, polymarket_public as poly
    clock = lambda: datetime(2000, 1, 1, tzinfo=timezone.utc)
    if profile == 'SX_MAINNET_PUBLIC':
        return p2.SXMainnetPublicRead(_deny_io, clock)
    if profile == 'SIMMER_PRODUCTION_PUBLIC':
        return p2.SimmerProductionPublicRead(_deny_io, clock)
    if profile == 'KALSHI_PRODUCTION_PUBLIC':
        return p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC, _deny_io, clock)
    if profile == 'POLYMARKET_DIRECT_PUBLIC':
        return poly.PolymarketProductionPublicRead(_deny_io, clock)
    raise ProfileSetupError('PUBLIC_PROFILE_NOT_SUPPORTED')


async def inspect_public_profile(profile):
    """Invoke the actual SDK tools/list handler on a transport-denying reader.

    This is descriptor verification only, never a provider or client test.
    Verify exact names, read-only annotations and JSON Schema validity.
    Do not execute tools/call or start a listener, even if a descriptor drifts.
    """
    from ..multiprovider.production_public_stdio import build_server
    plan = profile_plan(profile)
    if profile not in PUBLIC_PROFILES:
        raise ProfileSetupError('PUBLIC_PROFILE_NOT_SUPPORTED')
    reader = _fixture_reader(profile)
    if (reader.profile.provider != plan['provider']
            or reader.profile.environment.value != plan['environment']):
        raise ProfileSetupError('PROFILE_BINDING_MISMATCH')
    expected = frozenset('sm_prod_public_' + plan['provider'] + '_' + op for op in _PUBLIC_OPS[profile])
    names, digest = await _descriptors(build_server(reader), expected)
    return plan | {'mode': 'OFFLINE_DESCRIPTOR_CHECK', 'descriptor_check': 'PASS',
                   'tools_count': len(names), 'tool_names': names, 'descriptor_sha256': digest,
                   'provider_calls': 0, 'tools_call': 'NOT_RUN',
                   'client_wire': 'NOT_RUN', 'authentic_provider': 'NOT_RUN'}


def private_read_plan(name):
    if type(name) is not str or name not in PRIVATE_READS:
        raise ProfileSetupError('PRIVATE_READ_NOT_SUPPORTED')
    provider, module, tools, guide = PRIVATE_READS[name]
    return {'private_read': name, 'provider': provider, 'environment': 'LIVE', 'mode': 'PLAN_ONLY',
            'module': 'simmer_master.multiprovider.' + module, 'expected_tools': len(tools),
            'guide': 'docs/' + guide, 'transport': 'PRIVATE_STDIO_OWNER_READ',
            'network': 'NOT_RUN', 'provider_calls': 0, 'public_ingress': False, 'service_started': False,
            'account_access': False, 'execution_enabled': False, 'fallback': False,
            'next_step': 'CHECK_PRIVATE_READ_OFFLINE', 'operational_certification': 'NOT_RUN'}


async def _deny_async_io(*args, **kwargs):
    _deny_io()


def _private_server(name, path):
    """The real loader and server of one reader, on a transport that refuses everything."""
    if name == 'SIMMER_OWNER_ACCOUNTING':
        from ..credentials import load_credentials
        from ..multiprovider import simmer_owner_summary_stdio as reader
        # The venue only selects a bucket of the answer; the descriptors do not change.
        return reader.build_server(reader.OwnerReader(load_credentials(path), 'polymarket', request=_deny_async_io))
    if name == 'POLYMARKET_OWNER_POSITIONS':
        from ..multiprovider import polymarket_owner_positions_stdio as reader
        return reader.build_server(reader.PositionsReader(reader.load_wallet(path), request=_deny_io))
    if name == 'SX_MAINNET_OWNER_ACCOUNT':
        from ..multiprovider import sx_mainnet_owner_account_stdio as reader
        return reader.build_server(reader.AccountReader(reader.load(path), request=_deny_async_io))
    if name == 'SX_MAINNET_OWNER_BALANCE':
        from ..multiprovider import sx_mainnet_owner_balance_stdio as reader
    else:
        from ..multiprovider import kalshi_owner_balance_stdio as reader
    return reader.build_server(reader.BalanceReader(reader.load(path), request=_deny_async_io))


async def inspect_private_read(name, path):
    """Load the owner's private file locally and check the real tools/list; nothing is sent or shown."""
    plan = private_read_plan(name)
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ProfileSetupError('PRIVATE_FILE_PATH_OR_NAME')
    try:
        server = _private_server(name, path)
    except FinancialBoundaryError:
        raise
    except Exception as exc:
        raise ProfileSetupError(_FILE_CODES.get(str(exc), 'PRIVATE_FILE_DENIED')) from None
    names, digest = await _descriptors(server, frozenset(PRIVATE_READS[name][2]))
    return plan | {'mode': 'OFFLINE_PRIVATE_READ_CHECK', 'private_file': 'VALID_FORMAT_AND_PERMISSIONS',
                   'descriptor_check': 'PASS', 'tools_count': len(names), 'tool_names': names,
                   'descriptor_sha256': digest, 'tools_call': 'NOT_RUN', 'client_wire': 'NOT_RUN',
                   'owner_environment_and_key_scope': 'NOT_VERIFIED', 'authentic_provider': 'NOT_RUN'}


async def _descriptors(server, expected):
    from jsonschema.validators import validator_for
    from mcp import types
    entry = server.get_request_handler('tools/list')
    if entry is None:
        raise ProfileSetupError('DESCRIPTOR_HANDLER_MISSING')
    results = await entry.handler(None, types.PaginatedRequestParams())
    tools = results.tools
    names = [t.name for t in tools]
    if len(names) != len(expected) or frozenset(names) != expected or results.next_cursor is not None:
        raise ProfileSetupError('DESCRIPTOR_INVENTORY_MISMATCH')
    enforce_discovery(names)
    descriptors = []
    for tool in sorted(tools, key=lambda x: x.name):
        annotation = tool.annotations
        if (annotation is None or annotation.read_only_hint is not True
                or annotation.destructive_hint is not False
                or annotation.idempotent_hint is not True or annotation.open_world_hint is not True
                or type(tool.input_schema) is not dict or tool.input_schema.get('type') != 'object'
                or tool.input_schema.get('additionalProperties') is not False
                or tool.output_schema is not None):
            raise ProfileSetupError('DESCRIPTOR_READ_ONLY_MISMATCH')
        try:
            validator_for(tool.input_schema).check_schema(tool.input_schema)
        except Exception:
            raise ProfileSetupError('DESCRIPTOR_SCHEMA_INVALID') from None
        descriptors.append({'name': tool.name, 'input_schema': tool.input_schema,
                            'annotations': annotation.model_dump(mode='json', by_alias=True),
                            'output_schema': tool.output_schema})
    raw = json.dumps(descriptors, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return sorted(names), sha256(raw).hexdigest()
