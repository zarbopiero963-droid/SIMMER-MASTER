"""Private STDIO draft management only. Never activates strategies or contacts providers."""
import argparse
import asyncio
import sqlite3
import re
import stat
from pathlib import Path

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .replay.strategy_rules import REPLAY_FIELD_NAMES
from .strategy_drafts import DraftError, DraftStore, validate_r1_wizard, _encode
from .strategy_rules import _COMPARATORS, _CROSS
from .strategy_scheduler import OfflineScheduler, ScheduleError
from .multiprovider.core import Environment, Profile
from .multiprovider.ledger import Account
from .multiprovider.fixture_accounting import FixtureAccounting
from .multiprovider.fixture_accounting_stdio import _page, _PAGE_FIELDS

CATALOG = 'strategy_management_catalog'
READ = 'strategy_draft_read'
EDIT = 'strategy_draft_edit'
CONFIRM = 'strategy_draft_confirm'
REPORT = 'strategy_history_report'
_ID={'type':'string','pattern':'^[A-Za-z0-9._:@-]{1,128}$'}
_REV={'type':'integer','minimum':0,'maximum':2**53-1}
_POS_REV=_REV|{'minimum':1}
_NULLABLE_ID={'anyOf':[_ID,{'type':'null'}]}
_NULLABLE_REV={'anyOf':[_POS_REV,{'type':'null'}]}
_LIMIT={'type':'integer','minimum':1,'maximum':100}
_NULLABLE_TIME={'anyOf':[_REV,{'type':'null'}]}


def _shape(verb, **fields):
    props={'verb':{'const':verb}}|fields
    return {'type':'object','properties':props,'required':list(props),'additionalProperties':False}


def _report_schema(scheduler, accounting):
    alternatives=[]
    if scheduler:
        alternatives += [_shape('scheduler_report',strategy=_ID,revision=_REV,after_ms=_NULLABLE_TIME,
                                through_ms=_NULLABLE_TIME,limit=_LIMIT),
                         _shape('scheduler_allocations',strategy=_ID,revision=_REV,slot_ms=_REV)]
    if accounting:
        for verb,params in [('accounting_aggregate',{}),('accounting_strategy',{'strategy':_ID})]:
            v=_shape(verb,**params)
            v['properties'] |= _PAGE_FIELDS
            alternatives.append(v)
    return {'type':'object','oneOf':alternatives}


_SCHEMAS={CATALOG:{'type':'object','properties':{},'additionalProperties':False},
    READ:{'type':'object','oneOf':[_shape('list',id_contains={'anyOf':[_ID,{'const':''}]},after=_NULLABLE_ID,limit=_LIMIT),
                   _shape('get',id=_ID,revision=_NULLABLE_REV),_shape('status',id=_ID),
                   _shape('history',id=_ID,after=_REV,limit=_LIMIT),
                   _shape('compare',id=_ID,left_revision=_POS_REV,right_revision=_POS_REV)]},
    EDIT:{'type':'object','oneOf':[_shape('save',id=_ID,request=_ID,expected_revision=_REV,payload={'type':'object'}),
                   _shape('restore',id=_ID,request=_ID,expected_revision=_POS_REV,source_revision=_POS_REV),
                   _shape('duplicate',source=_ID,target=_ID,request=_ID,source_revision=_POS_REV),
                   _shape('archive',id=_ID,request=_ID,expected_revision=_POS_REV),
                   _shape('prepare_review',id=_ID,expected_revision=_POS_REV),
                   _shape('prepare_delete',id=_ID,expected_revision=_POS_REV)]},
    CONFIRM:{'type':'object','oneOf':[_shape('confirm_review',id=_ID,revision=_POS_REV,review_id=_ID),
                     _shape('delete',id=_ID,expected_revision=_POS_REV,request=_ID,confirmation=_ID)]}}


def _denied():
    return types.CallToolResult(isError=True,content=[types.TextContent(type='text',text='STRATEGY_DRAFT_DENIED_OR_UNAVAILABLE')])


_SECRET_KEYS=frozenset({'apikey','privatekey','walletprivatekey','secret','clientsecret','password',
                        'authorization','accesstoken','refreshtoken','bearertoken','mnemonic','seedphrase',
                        'signingkey','credentials','credential'})


def _deny_credentials(value):
    # Inspect only explicit credential-shaped keys, not provider market token IDs.
    # This is an extra boundary, not a secret scanner or proof that arbitrary
    # free text is safe; the operator must keep credentials outside draft data.
    if type(value) is dict:
        for k,v in value.items():
            canonical=re.sub('[^a-z0-9]','',k.lower())
            if canonical in _SECRET_KEYS:
                raise DraftError('Credentials are not draft parameters')
            _deny_credentials(v)
    elif type(value) is list:
        for item in value:
            _deny_credentials(item)


def _catalog(names):
    """Describe the actual offline recipe compiler, not any provider's markets."""
    return {'tools':list(names),'scope_source':'OPERATOR_BOUND_LOCAL', 'executable':False,
            'configuration_kind':'R1_REPLAY_V1','catalog_source':'LOCAL_R1_COMPILER',
            'provider_capabilities':'NOT_QUERIED','provider_market_catalog':'SEPARATE_DISCOVERY_REQUIRED',
            'fields':[{'name':f,'kind':'decimal','source':'historical_quote_tape','max_age_s':0} for f in REPLAY_FIELD_NAMES],
            'comparators':sorted(_COMPARATORS),'cross':sorted(_CROSS),
            'groups':{'AND':{'min':1,'max':32},'OR':{'min':1,'max':32},'NOT':{'exact':1}},
            'temporal':{'FOR':{'duration_s':[1,3600],'max_gap_s':[1,3600]},'ONCE':{'root_only':True,'else_allowed':False}},
            'comparison_contract':{'value':'exact decimal string or bounded integer','BETWEEN':'2 ordered values',
                                   'IN_NOT_IN':'1..32 values','CROSS':'max_gap_s required 1..3600'},
            'recipe':{'version':1,'market':'one tape market identifier','branches':[1,8],
                      'branch_required':['id','condition','action','quantity','expires_after_s'],
                      'simulated_actions':['buy','sell'],'quantity':[1,1000000],'expires_after_s':[1,3600],
                      'else':'optional except root ONCE','unknown':'blocks the recipe decision'},
            'wizard':{'required':['schema_version','configuration_kind','name','spec','wizard'],
                      'wizard_fields':['step','selections','decisions','pending'], 'pending_must_be_empty_for_review':True},
            'states':{'draft':['DRAFT','ARCHIVED','REMOVED'],'review':['VALIDATED','SAVED'],
                      'execution':'NOT_CONNECTED'},
            'limit':'LOCAL_OFFLINE_CONFIGURATION_ONLY; NO_PROVIDER_VALIDATION; NO_EXECUTION_AUTHORIZATION'}


def _accounting_read(path, account):
    mode=Path(path).lstat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o077:
        raise ValueError("Fixture accounting database must be a private regular file")
    return FixtureAccounting.read_report(path,account)


def management_server(store, *, allow_edits=False, allow_confirmations=False, scheduler=None, accounting=None):
    """Bind privileges at server creation, never from tool parameters."""
    if type(store) is not DraftStore or type(allow_edits) is not bool or type(allow_confirmations) is not bool:
        raise ValueError('Trusted scoped draft store and explicit permissions required')
    if (allow_edits and store.read_only) or (allow_confirmations and not allow_edits):
        raise ValueError('Incompatible draft permissions')
    scope=store.scope
    if scheduler is not None or accounting is not None:
        if scope['environment'] != 'FIXTURE':
            raise ValueError('Historical reports require an explicit fixture profile')
    if scheduler is not None and (scope['provider'] != 'local' or type(scheduler) is not OfflineScheduler or not scheduler.read_only or
        scheduler.scope != {'owner':scope['subject'],'account':scope['account']}):
        raise ValueError('Invalid read-only scheduler scope')
    if accounting is not None:
        if type(accounting) is not tuple or len(accounting)!=2 or type(accounting[1]) is not Account:
            raise ValueError('Explicit local accounting path and profile required')
        apath,account=accounting
        if account.profile != Profile(scope['provider'],Environment.FIXTURE) or account.account != scope['account']:
            raise ValueError('Fixture accounting scope mismatch')
        _accounting_read(apath,account)
    names=(CATALOG,READ)+((EDIT,) if allow_edits else ())+((CONFIRM,) if allow_confirmations else ())
    schemas=dict(_SCHEMAS)
    if scheduler is not None or accounting is not None:
        names+=(REPORT,)
        schemas[REPORT]=_report_schema(scheduler is not None,accounting is not None)
    server=Server('simmer-master-strategy-management-local')

    @server.list_tools()
    async def list_tools():
        return [types.Tool(name=n,description='Local non-executable strategy draft '+('lookup' if n in (READ,CATALOG,REPORT) else 'configuration change'),
                           inputSchema=schemas[n],annotations=types.ToolAnnotations(readOnlyHint=n in (READ,CATALOG,REPORT),
                            destructiveHint=n==CONFIRM,idempotentHint=n in (READ,CATALOG,REPORT),openWorldHint=False)) for n in names]

    @server.call_tool(validate_input=False)
    async def call(name,args):
        if name not in names or type(args) is not dict:
            return _denied()
        from jsonschema import Draft202012Validator
        if not Draft202012Validator(schemas[name]).is_valid(args):
            return _denied()
        a=dict(args)
        verb=a.pop('verb',None)
        try:
            if name==CATALOG:
                out=_catalog(names) | {"synthetic_history_sources":[s for s,enabled in (("T1_SCHEDULER",scheduler is not None),("T1_FIXTURE_ACCOUNTING",accounting is not None)) if enabled]}
            elif name==READ:
                if verb=='list': out=store.list_drafts(**a)
                elif verb=='get': out=store.get(a.pop('id'),**a)
                elif verb=='status': out=store.review_status(a['id'])
                elif verb=='history': out=store.history(a.pop('id'),**a)
                elif verb=='compare': out=store.compare(a.pop('id'),**a)
                else: return _denied()
            elif name==EDIT:
                if verb=='duplicate':
                    _deny_credentials(store.get(a['source'],revision=a['source_revision'])['payload'])
                    out=store.duplicate(**a)
                else:
                    draft=a.pop('id')
                    if verb=='save':
                        _encode(a['payload'])
                        _deny_credentials(a['payload'])
                        out=store.save(draft,**a)
                    elif verb=='restore':
                        _deny_credentials(store.get(draft,revision=a['source_revision'])['payload'])
                        out=store.restore(draft,**a)
                    elif verb=='archive':
                        _deny_credentials(store.get(draft,revision=a['expected_revision'])['payload'])
                        out=store.archive(draft,**a)
                    elif verb=='prepare_review': out=store.prepare_review(draft,**a)
                    elif verb=='prepare_delete': out=store.prepare_delete(draft,**a)
                    else: return _denied()
            elif name==CONFIRM:
                draft=a.pop('id')
                if verb=='confirm_review': out=store.confirm_review(draft,**a)
                elif verb=='delete': out=store.delete(draft,**a)
                else: return _denied()
            elif name==REPORT:
                if scheduler is not None and verb=='scheduler_report':
                    out=scheduler.report_page(**a)
                    source='T1_HISTORICAL_SYNTHETIC'
                elif scheduler is not None and verb=='scheduler_allocations':
                    out=scheduler.fixture_allocations(**a)
                    source='T1_HISTORICAL_FIXTURE_ALLOCATIONS'
                elif accounting is not None and verb in ('accounting_aggregate','accounting_strategy'):
                    r=_accounting_read(*accounting)
                    common={'scope':r['scope'],'receipt_count':r['receipt_count'],'source':r['source'],
                            'mark_observed':r['mark_observed'],'mark_status':r['mark_status'],'integrity':r['integrity']}
                    if verb=='accounting_aggregate':
                        data=r['aggregate'] | {'strategy_ids':sorted(r['strategies'])}
                        out=common | {'aggregate':_page(common | {'view':'aggregate'},data,a)}
                    else:
                        strategy=a.pop('strategy')
                        out=common | {'strategy':strategy,'report':_page(common | {'view':'strategy','strategy':strategy},r['strategies'][strategy],a)}
                    source='T1_FIXTURE_ACCOUNTING'
                else: return _denied()
                return {'scope':scope,'source':source,'execution':'NOT_CONNECTED','executable':False,'data':out}
            else: return _denied()
            _deny_credentials(out)
            return {'scope':store.scope,'source':'LOCAL_DRAFT_STORE','execution':'NOT_CONNECTED','executable':False,'data':out}
        except (DraftError,ScheduleError,ValueError,TypeError,KeyError,sqlite3.Error,OSError):
            return _denied()

    delegate=server.request_handlers[types.CallToolRequest]
    async def dispatch(request):
        if request.params.name not in names:
            return types.ServerResult(_denied())
        return await delegate(request)
    server.request_handlers[types.CallToolRequest]=dispatch
    return server


async def _serve(store, edits, confirmations, scheduler, accounting):
    server=management_server(store,allow_edits=edits,allow_confirmations=confirmations,scheduler=scheduler,accounting=accounting)
    async with stdio_server() as (reader,writer):
        await server.run(reader,writer,server.create_initialization_options())


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('database','subject','provider','environment','account'):
        cli.add_argument('--'+key,required=True)
    cli.add_argument('--allow-draft-edits',action='store_true')
    cli.add_argument('--allow-draft-confirmations',action='store_true')
    cli.add_argument('--scheduler-db')
    cli.add_argument('--fixture-accounting-db')
    cli.add_argument('--fixture-portfolio')
    cli.add_argument('--fixture-currency')
    a=cli.parse_args(argv)
    if a.allow_draft_confirmations and not a.allow_draft_edits:
        cli.error('Draft confirmations require explicit local edit permission')
    if any((a.fixture_accounting_db,a.fixture_portfolio,a.fixture_currency)) and not all((a.fixture_accounting_db,a.fixture_portfolio,a.fixture_currency)):
        cli.error('Explicit fixture accounting database, portfolio and currency required')
    if (a.scheduler_db or a.fixture_accounting_db) and a.environment!='FIXTURE':
        cli.error('Historical reports require explicit FIXTURE environment')
    try:
        store=DraftStore(a.database,subject=a.subject,provider=a.provider,environment=a.environment,account=a.account,
                         validate_for_review=validate_r1_wizard,read_only=not a.allow_draft_edits)
        scheduler=OfflineScheduler(a.scheduler_db,owner=a.subject,account=a.account,read_only=True) if a.scheduler_db else None
        accounting=(a.fixture_accounting_db,Account(Profile(a.provider,Environment.FIXTURE),a.account,a.fixture_portfolio,a.fixture_currency)) if a.fixture_accounting_db else None
        asyncio.run(_serve(store,a.allow_draft_edits,a.allow_draft_confirmations,scheduler,accounting))
    except (DraftError,ScheduleError,ValueError,OSError,sqlite3.Error):
        cli.error('Local draft store unavailable or permission denied')


if __name__=='__main__':
    main()
