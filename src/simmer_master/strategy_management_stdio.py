"""Private STDIO draft management only. Never activates strategies or contacts providers."""

from simmer_master.mcp import sdk_compat
import argparse
import asyncio
import sqlite3
import re
import stat
from pathlib import Path

from mcp import types
from mcp.server.stdio import stdio_server

from .replay.strategy_rules import REPLAY_FIELD_NAMES, replay_rules
from .replay.tapes import parse
from .strategy_drafts import DraftError, DraftStore, validate_r1_wizard, _encode
from .strategy_rules import _ARITY, _BETWEEN_TERMS, _COMPARATORS, _CROSS
from .mcp.registry import Registry
from .strategy_scheduler import OfflineScheduler, ScheduleError
from .draft_access import DraftAccessGuard, DraftAccessClock
from .multiprovider.core import Environment, Profile
from .multiprovider.ledger import Account
from .multiprovider.fixture_accounting import FixtureAccounting
from .multiprovider.fixture_accounting_stdio import _page, _PAGE_FIELDS
from .multiprovider.d1_fixture_reference import D1FixtureReference
from .multiprovider.sx_mcp import CATALOG as D1_MARKETS, CONTEXT as D1_CONTEXT

CATALOG = 'sm_strategy_management_catalog'
READ = 'sm_strategy_draft_read'
EDIT = 'sm_strategy_draft_edit'
CONFIRM = 'sm_strategy_draft_confirm'
REPORT = 'sm_strategy_history_report'
BACKTEST = 'sm_strategy_fixture_backtest'
DISCOVERY = 'sm_strategy_fixture_discovery'
PORTABILITY_PREVIEW = 'sm_strategy_portability_preview'
PORTABILITY_COPY = 'sm_strategy_portability_copy'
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
        alternatives += [_shape('scheduler_status',strategy=_ID,revision=_REV),_shape('scheduler_report',strategy=_ID,revision=_REV,after_ms=_NULLABLE_TIME,
                                through_ms=_NULLABLE_TIME,limit=_LIMIT),
                         _shape('scheduler_allocations',strategy=_ID,revision=_REV,slot_ms=_REV)]
    if accounting:
        for verb,params in [('accounting_aggregate',{}),('accounting_strategy',{'strategy':_ID})]:
            v=_shape(verb,**params)
            v['properties'] |= _PAGE_FIELDS
            alternatives.append(v)
    return {'type':'object','oneOf':alternatives}


_BACKTEST_SCHEMA=_shape('replay',id=_ID,revision=_POS_REV,end_epoch_s={'type':'integer','minimum':2,'maximum':4102444800},slippage_bps={'type':'integer','minimum':0,'maximum':10000})
_BACKTEST_SCHEMA['properties'] |= _PAGE_FIELDS
_COMPARE_SCHEMA=_shape('compare',left_id=_ID,left_revision=_POS_REV,right_id=_ID,right_revision=_POS_REV,
                      end_epoch_s={'type':'integer','minimum':2,'maximum':4102444800},
                      slippage_bps={'type':'integer','minimum':0,'maximum':10000})

_SCHEMAS={BACKTEST:{'type':'object','oneOf':[_BACKTEST_SCHEMA,_COMPARE_SCHEMA]},CATALOG:{'type':'object','properties':{},'additionalProperties':False},
    READ:{'type':'object','oneOf':[_shape('list',id_contains={'anyOf':[_ID,{'const':''}]},after=_NULLABLE_ID,limit=_LIMIT),
                   _shape('get',id=_ID,revision=_NULLABLE_REV),_shape('status',id=_ID),_shape('guide',id=_ID),_shape('notices',id=_ID),
                   _shape('audit',id=_ID,after=_REV,limit=_LIMIT),_shape('events',after=_REV,limit=_LIMIT),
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


def _m1_validator(payload):
    _deny_credentials(payload)
    return validate_r1_wizard(payload)


def _catalog(names):
    """Describe the actual offline recipe compiler, not any provider's markets."""
    return {'tools':list(names),'scope_source':'OPERATOR_BOUND_LOCAL', 'executable':False,
            'configuration_kind':'R1_REPLAY_V1','catalog_source':'LOCAL_R1_COMPILER',
            'provider_capabilities':'NOT_QUERIED','provider_market_catalog':'SEPARATE_DISCOVERY_REQUIRED',
            'fields':[{'name':f,'kind':'decimal','source':'historical_quote_tape','max_age_s':0} for f in REPLAY_FIELD_NAMES],
            'comparators':sorted(_COMPARATORS),'cross':sorted(_CROSS),
            'groups':{'AND':{'min':1,'max':32},'OR':{'min':1,'max':32},'NOT':{'exact':1}},
            'temporal':{'FOR':{'duration_s':[1,3600],'max_gap_s':[1,3600]},'ONCE':{'root_only':True,'else_allowed':False}},
            'comparison_contract':{'value':'exact decimal string or bounded integer','BETWEEN':'2 ordered values, both inside',
                                   'NOT_BETWEEN':'2 ordered values, true only outside them',
                                   'IN_NOT_IN':'1..32 values','CROSS':'max_gap_s required 1..3600'},
            'presence':{'EXISTS':{'fields':['op','field'],'unknown':'never'},
                        'CHANGED':{'fields':['op','field','max_gap_s'],'max_gap_s':[1,3600],'first_observation':'UNKNOWN'}},
            'expressions':{'comparators':sorted(_BETWEEN_TERMS),'sides':['left','right'],
                           'side':"{'field': name}, {'value': number} or {'op': operation, 'terms': [sides]}",
                           'operations':{op:{'min':least,'max':most} for op,(least,most) in sorted(_ARITY.items())},
                           'units':'not checked: every field keeps its own','missing_or_division_by_zero':'UNKNOWN'},
            'recipe':{'version':1,'market':'one tape market identifier','branches':[1,8],
                      'branch_required':['id','condition','action','quantity','expires_after_s'],
                      'simulated_actions':['buy','sell'],'quantity':[1,1000000],'expires_after_s':[1,3600],
                      'else':'optional except root ONCE','unknown':'blocks the recipe decision'},
            'wizard':{'required':['schema_version','configuration_kind','name','spec','wizard'],
                      'wizard_fields':['step','selections','decisions','pending'], 'pending_must_be_empty_for_review':True},
            'states':{'draft':['DRAFT','ARCHIVED','REMOVED'],'review':['VALIDATED','SAVED'],
                      'execution':'NOT_CONNECTED'},
            'limit':'LOCAL_OFFLINE_CONFIGURATION_ONLY; NO_PROVIDER_VALIDATION; NO_EXECUTION_AUTHORIZATION'}


def _qualified(snapshot):
    """Re-qualify the frozen review against its own immutable local payload."""
    if snapshot['review'] is None:
        return False
    try:
        return _encode(_m1_validator(snapshot['payload'])) == _encode(snapshot['review']['summary'])
    except (DraftError,ValueError,TypeError,KeyError):
        return False


def _guide(store,draft,tools,synthetic_tape=None):
    status,=store.review_snapshots((draft,))
    payload=status['payload']
    _deny_credentials(payload)
    required={'schema_version','configuration_kind','name','spec','wizard'}
    missing=sorted(required-payload.keys())
    wizard=payload.get('wizard')
    missing_wizard=sorted({'step','selections','decisions','pending'}-wizard.keys()) if type(wizard) is dict else ['step','selections','decisions','pending']
    pending=wizard.get('pending') if type(wizard) is dict else None
    try:
        _m1_validator(payload)
        validation='VALID_LOCAL_REPLAY_RECIPE'
    except DraftError:
        validation='INCOMPLETE_OR_UNSUPPORTED'
    qualification=('NONE' if status['review'] is None else 'QUALIFIED_LOCAL' if _qualified(status) else 'REVIEW_MISMATCH')
    allowed=['inspect','audit']
    if EDIT in tools and status['draft_state']=='DRAFT':
        allowed+=['edit','duplicate','archive']
        if status['revision']>1: allowed+=['restore_older_revision']
        if validation=='VALID_LOCAL_REPLAY_RECIPE' and status['configuration_state']=='DRAFT': allowed+=['prepare_review']
        if qualification=='REVIEW_MISMATCH': allowed+=['save_new_revision_to_revalidate']
        if CONFIRM in tools: allowed+=['prepare_logical_removal']
    if CONFIRM in tools and status['configuration_state']=='VALIDATED' and qualification=='QUALIFIED_LOCAL':
        allowed+=['confirm_exact_configuration']
    replay_ready='REPLAY_NOT_CONFIGURED'
    if synthetic_tape is not None:
        if status['configuration_state']!='SAVED' or qualification!='QUALIFIED_LOCAL':
            replay_ready='REPLAY_REQUIRES_QUALIFIED_SAVED_REVISION'
        elif status['review']['summary']['configuration']['market'] not in {q.market for q in _check_tape(synthetic_tape).quote_rows}:
            replay_ready='MARKET_NOT_IN_SYNTHETIC_TAPE'
        else:
            replay_ready='READY_FOR_HISTORICAL_SYNTHETIC_REPLAY'
            if BACKTEST in tools: allowed+=['historical_synthetic_replay','historical_synthetic_comparison']
    return {'id':draft,'revision':status['revision'],'configuration_state':status['configuration_state'],
            'missing_top_level_fields':missing,'missing_wizard_fields':missing_wizard,
            'pending_count':len(pending) if type(pending) is list else None,'validation':validation,
            'review_qualification':qualification,
            'available_local_steps':allowed,'rule_catalog_tool':CATALOG,'provider_discovery':'SEPARATE_D1_REQUIRED','synthetic_reference_discovery_tool':DISCOVERY if DISCOVERY in tools else None,
            'readiness':'NOT_OPERATIONALLY_QUALIFIED','local_replay_readiness':replay_ready,'activation_allowed':False,'executable':False,
            'blockers':['NO_PROVIDER_VALIDATION','NO_EXECUTION_AUTHORIZATION','NO_RUNTIME_CONNECTION']}


def _accounting_read(path, account):
    mode=Path(path).lstat().st_mode
    if not stat.S_ISREG(mode) or mode & 0o077:
        raise ValueError("Fixture accounting database must be a private regular file")
    return FixtureAccounting.read_report(path,account)


def _check_tape(raw):
    if type(raw) is not bytes:
        raise ValueError('Explicit immutable synthetic tape required')
    tape=parse(raw)
    if tape.source!='synthetic' or tape.signals:
        raise ValueError('Only closed synthetic quotes without signals')
    return tape


def _load_tape(path):
    p=Path(path)
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077 or not 1<=st.st_size<=1024*1024:
        raise ValueError('Private bounded regular synthetic tape required')
    with p.open('rb') as f: raw=f.read(1024*1024+1)
    _check_tape(raw)
    return raw


def _exact_recipe(snapshot,revision):
    if snapshot['revision']!=revision or snapshot['configuration_state']!='SAVED' or not _qualified(snapshot):
        raise DraftError('Exact current qualified saved local configuration required')
    return snapshot['review']['summary']['configuration']


def _replay_summary(r):
    result=r['replay']
    return {'net_pnl_micros':r['net_pnl_micros'],'gross_pnl_micros':r['gross_pnl_micros'],
            'fee_micros':result['fee_micros'],'starting_cash_micros':result['starting_cash_micros'],
            'ending_cash_micros':result['ending_cash_micros'],'virtual_fills':result['virtual_fills']}


def _backtest(store,raw,args):
    a=dict(args)
    draft=a['id'];revision=a['revision']
    status,=store.review_snapshots((draft,))
    recipe=_exact_recipe(status,revision)
    r=replay_rules(raw,recipe,end_epoch_s=a['end_epoch_s'],slippage_bps=a['slippage_bps'])
    result=r['replay']
    view={'scope':store.scope,'draft':draft,'revision':revision,'report_sha256':r['report_sha256'],
          'dataset_sha256':result['dataset_sha256'],'cutoff_exclusive_epoch_s':a['end_epoch_s'],
          'slippage_bps':a['slippage_bps'],'environment':'OFFLINE','executable':False}
    # Conserve every explanation through pagination, never emit generated signals
    # or instructions suitable for operational dispatch.
    trace=[{k:v for k,v in row.items() if k!='signal_index'} for row in r['trace']]
    page=_page(view,{'positions':trace},a)
    return view | _replay_summary(r) | {'mode':'HISTORICAL_SYNTHETIC_REPLAY','trace':page['positions'],
                   'trace_total':page['positions_total'],'trace_offset':page['positions_offset'],'next_cursor':page['next_cursor']}


def _compare_backtests(store,raw,args):
    left,right=store.review_snapshots((args['left_id'],args['right_id']))
    lrecipe=_exact_recipe(left,args['left_revision']);rrecipe=_exact_recipe(right,args['right_revision'])
    if lrecipe['market']!=rrecipe['market']:
        return {'status':'NOT_COMPARABLE','reason':'DIFFERENT_SYNTHETIC_MARKETS','executable':False}
    common={'end_epoch_s':args['end_epoch_s'],'slippage_bps':args['slippage_bps']}
    lr=replay_rules(raw,lrecipe,**common);rr=replay_rules(raw,rrecipe,**common)
    lm=_replay_summary(lr);rm=_replay_summary(rr)
    return {'status':'COMPARABLE_INDEPENDENT_SYNTHETIC_REPLAYS','source':'SAME_CLOSED_FIXTURE_TAPE',
            'dataset_sha256':lr['replay']['dataset_sha256'],'cutoff_exclusive_epoch_s':args['end_epoch_s'],
            'slippage_bps':args['slippage_bps'],'market':lrecipe['market'],'executable':False,
            'left':lm|{'id':left['id'],'revision':left['revision'],'digest':lr['report_sha256']},
            'right':rm|{'id':right['id'],'revision':right['revision'],'digest':rr['report_sha256']},
            'right_minus_left':{key:rm[key]-lm[key] for key in ('net_pnl_micros','gross_pnl_micros','fee_micros','virtual_fills')},
            'limitations':['INDEPENDENT_COUNTERFACTUALS_NOT_ADDITIVE','NO_SHARED_EXECUTION_LIQUIDITY_CLAIM','NO_FUTURE_PERFORMANCE_CLAIM']}


def _notices(store,draft,tools,synthetic_tape=None):
    guidance=_guide(store,draft,tools,synthetic_tape)
    codes=['NO_OPERATIONAL_READINESS']
    if guidance['validation']!='VALID_LOCAL_REPLAY_RECIPE': codes.append('INCOMPLETE_OR_UNSUPPORTED_DRAFT')
    if guidance['review_qualification']=='REVIEW_MISMATCH': codes.append('NEW_REVISION_REQUIRED')
    elif guidance['configuration_state']=='VALIDATED': codes.append('CONFIGURATION_CONFIRMATION_PENDING')
    elif guidance['configuration_state']=='SAVED': codes.append('SAVED_CONFIGURATION_NOT_ACTIVE')
    if guidance['local_replay_readiness']=='READY_FOR_HISTORICAL_SYNTHETIC_REPLAY': codes.append('HISTORICAL_REPLAY_AVAILABLE')
    return {'id':draft,'revision':guidance['revision'],'delivery':'LOCAL_POLL_ONLY','codes':codes,
            'activation_allowed':False,'executable':False}


def management_server(store, *, allow_edits=False, allow_confirmations=False, edit_store=None, confirmation_store=None, scheduler=None, accounting=None, synthetic_tape=None, d1_reference=None, portability=None):
    """Bind privileges at server creation, never from tool parameters."""
    if type(store) is not DraftStore or type(allow_edits) is not bool or type(allow_confirmations) is not bool:
        raise ValueError('Trusted scoped draft store and explicit permissions required')
    if not store.read_only or (allow_confirmations and not allow_edits):
        raise ValueError('Incompatible draft permissions')
    if allow_edits:
        read_guard=store.access_guard
        if type(read_guard) is not DraftAccessGuard or read_guard.write_permission is not None:
            raise ValueError('Explicit owner-issued client grant required')
        for enabled,writer,purpose in ((allow_edits,edit_store,'edit'),(allow_confirmations,confirmation_store,'confirm')):
            if enabled:
                if (type(writer) is not DraftStore or writer.read_only or writer.scope!=store.scope or
                    type(writer.access_guard) is not DraftAccessGuard or writer.access_guard.write_permission!=purpose or
                    (writer.access_guard.client,writer.access_guard.grant)!=(read_guard.client,read_guard.grant) or writer._path!=store._path or writer._validate_for_review is not _m1_validator or
                    (purpose=='confirm' and not writer._require_current_review_validation)):
                    raise ValueError('Invalid grant-bound draft writer')
    scope=store.scope
    if scheduler is not None or accounting is not None or synthetic_tape is not None or d1_reference is not None:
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
    if portability is not None:
        from .strategy_portability import DraftPortability
        if type(portability) is not DraftPortability or portability._source is not store:
            raise ValueError('Explicit local source/target portability binding required')
    names=(CATALOG,READ)+((EDIT,) if allow_edits else ())+((CONFIRM,) if allow_confirmations else ())
    schemas=dict(_SCHEMAS)
    if scheduler is not None or accounting is not None:
        names+=(REPORT,)
        schemas[REPORT]=_report_schema(scheduler is not None,accounting is not None)
    if synthetic_tape is not None:
        _check_tape(synthetic_tape)
        names+=(BACKTEST,)
    if d1_reference is not None:
        if type(d1_reference) is not D1FixtureReference or scope['provider']!='local':
            raise ValueError('Explicit local D1 synthetic reference required')
        names+=(DISCOVERY,)
        schemas[DISCOVERY]={'type':'object','oneOf':[_shape('context',request=d1_reference.schemas()[D1_CONTEXT]),
                                                     _shape('markets',request=d1_reference.schemas()[D1_MARKETS])]}
    if portability is not None:
        names+=(PORTABILITY_PREVIEW,PORTABILITY_COPY)
        schemas[PORTABILITY_PREVIEW]=_shape('preview',source_id=_ID,source_revision=_POS_REV,target_id=_ID)
        schemas[PORTABILITY_COPY]=_shape('copy',source_id=_ID,source_revision=_POS_REV,target_id=_ID,request=_ID,preview_sha256={'type':'string','pattern':'^[0-9a-f]{64}$'})
    output={'type':'object','properties':{'scope':{'type':'object','properties':{k:{'type':'string'} for k in ('subject','provider','environment','account')},'required':['subject','provider','environment','account'],'additionalProperties':False},
             'source':{'enum':['LOCAL_DRAFT_STORE','T1_HISTORICAL_SYNTHETIC','T1_HISTORICAL_FIXTURE_ALLOCATIONS','T1_FIXTURE_ACCOUNTING','HISTORICAL_SYNTHETIC_REPLAY','D1_SYNTHETIC_REFERENCE']},
             'execution':{'const':'NOT_CONNECTED'},'executable':{'const':False},'data':{'type':'object'}},
             'required':['scope','source','execution','executable','data'],'additionalProperties':False}
    read_names=(READ,CATALOG,REPORT,BACKTEST,DISCOVERY,PORTABILITY_PREVIEW)
    registry=Registry([{'name':n,'description':'Local non-executable strategy draft '+('lookup' if n in read_names else 'configuration change'),
                        'inputSchema':schemas[n],'outputSchema':output} for n in names],
                      {n:n for n in names},effects={n:(n in read_names,n==CONFIRM,False) for n in names},
                      scopes={n:'local_strategy_management' for n in names})
    server=sdk_compat.new_server('simmer-master-strategy-management-local')

    def envelope(name,source,data):
        value={'scope':scope,'source':source,'execution':'NOT_CONNECTED','executable':False,'data':data}
        return value if registry.accepts(name,'outputSchema',value) else _denied()

    def visible_names():
        try:
            with store.read_authority():
                pass
        except DraftError:
            return ()
        allowed=[]
        for n in names:
            if n in (EDIT,CONFIRM):
                writer=edit_store if n==EDIT else confirmation_store
                try:
                    with writer._tx() as db:
                        writer.access_guard.check(db,writer._scope,write=True)
                except DraftError:
                    continue
            if n in (PORTABILITY_PREVIEW,PORTABILITY_COPY):
                try:portability.permits(write=n==PORTABILITY_COPY)
                except DraftError:continue
            allowed.append(n)
        return tuple(allowed)

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [t for t in registry.tools() if t.name in visible_names()]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name,args):
        if name not in names or type(args) is not dict:
            return _denied()
        if not registry.accepts(name,'inputSchema',args):
            return _denied()
        a=dict(args)
        verb=a.pop('verb',None)
        try:
            if name==CATALOG:
                with store.read_authority():
                    out=_catalog(visible_names()) | {"synthetic_history_sources":[s for s,enabled in (("T1_SCHEDULER",scheduler is not None),("T1_FIXTURE_ACCOUNTING",accounting is not None)) if enabled],
                                                   'synthetic_backtest_available':synthetic_tape is not None,'synthetic_reference_discovery_available':d1_reference is not None}
            elif name==READ:
                if verb=='list': out=store.list_drafts(**a)
                elif verb=='get': out=store.get(a.pop('id'),**a)
                elif verb=='status': out=store.review_status(a['id'])
                elif verb=='guide': out=_guide(store,a['id'],visible_names(),synthetic_tape)
                elif verb=='notices': out=_notices(store,a['id'],visible_names(),synthetic_tape)
                elif verb=='events': out=store.events_page(**a)
                elif verb=='audit': out=store.audit_history(a.pop('id'),**a)
                elif verb=='history': out=store.history(a.pop('id'),**a)
                elif verb=='compare': out=store.compare(a.pop('id'),**a)
                else: return _denied()
            elif name==EDIT:
                if verb=='duplicate':
                    _deny_credentials(store.get(a['source'],revision=a['source_revision'])['payload'])
                    out=edit_store.duplicate(**a)
                else:
                    draft=a.pop('id')
                    if verb=='save':
                        _encode(a['payload'])
                        _deny_credentials(a['payload'])
                        out=edit_store.save(draft,**a)
                    elif verb=='restore':
                        _deny_credentials(store.get(draft,revision=a['source_revision'])['payload'])
                        out=edit_store.restore(draft,**a)
                    elif verb=='archive':
                        _deny_credentials(store.get(draft,revision=a['expected_revision'])['payload'])
                        out=edit_store.archive(draft,**a)
                    elif verb=='prepare_review': out=edit_store.prepare_review(draft,**a)
                    elif verb=='prepare_delete': out=edit_store.prepare_delete(draft,**a)
                    else: return _denied()
            elif name==CONFIRM:
                draft=a.pop('id')
                if verb=='confirm_review': out=confirmation_store.confirm_review(draft,**a)
                elif verb=='delete': out=confirmation_store.delete(draft,**a)
                else: return _denied()
            elif name==PORTABILITY_PREVIEW:
                out=portability.preview(a.pop('source_id'),**a)
            elif name==PORTABILITY_COPY:
                out=portability.copy(a.pop('source_id'),**a) | {'target_scope':portability.target_scope}
            elif name==DISCOVERY:
                with store.read_authority():
                    return envelope(name,'D1_SYNTHETIC_REFERENCE',d1_reference.read(verb,a['request']))
            elif name==BACKTEST:
                with store.read_authority():
                    out=_backtest(store,synthetic_tape,a) if verb=='replay' else _compare_backtests(store,synthetic_tape,a)
                    return envelope(name,'HISTORICAL_SYNTHETIC_REPLAY',out)
            elif name==REPORT:
                with store.read_authority():
                    if scheduler is not None and verb=='scheduler_status':
                        out=scheduler.fixture_status(**a)
                        source='T1_HISTORICAL_SYNTHETIC'
                    elif scheduler is not None and verb=='scheduler_report':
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
                    return envelope(name,source,out)
            else: return _denied()
            _deny_credentials(out)
            return envelope(name,'LOCAL_DRAFT_STORE',out)
        except (DraftError,ScheduleError,ValueError,TypeError,KeyError,sqlite3.Error,OSError):
            return _denied()

    delegate=sdk_compat.call_tool_delegate(server)
    async def dispatch(ctx, params):
        if params.name not in names:
            return _denied()
        return await delegate(ctx, params)
    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


async def _serve(store, edits, confirmations, edit_store, confirmation_store, scheduler, accounting, synthetic_tape, d1_reference, portability=None):
    server=management_server(store,allow_edits=edits,allow_confirmations=confirmations,edit_store=edit_store,confirmation_store=confirmation_store,scheduler=scheduler,accounting=accounting,synthetic_tape=synthetic_tape,d1_reference=d1_reference,portability=portability)
    async with stdio_server() as (reader,writer):
        await server.run(reader,writer,server.create_initialization_options())


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('database','subject','provider','environment','account'):
        cli.add_argument('--'+key,required=True)
    cli.add_argument('--allow-draft-edits',action='store_true')
    cli.add_argument('--allow-draft-confirmations',action='store_true')
    cli.add_argument('--client-id')
    cli.add_argument('--grant-id')
    cli.add_argument('--scheduler-db')
    cli.add_argument('--fixture-accounting-db')
    cli.add_argument('--fixture-portfolio')
    cli.add_argument('--fixture-currency')
    cli.add_argument('--synthetic-tape')
    cli.add_argument('--d1-fixture-reference')
    for key in ('provider','environment','account','grant-id'):
        cli.add_argument('--portability-target-'+key)
    a=cli.parse_args(argv)
    portability_args=(a.portability_target_provider,a.portability_target_environment,a.portability_target_account,a.portability_target_grant_id)
    if any(portability_args) and (not all(portability_args) or not a.client_id or not a.grant_id):
        cli.error('Explicit source and target portability grants and scopes required')
    if a.allow_draft_confirmations and not a.allow_draft_edits:
        cli.error('Draft confirmations require explicit local edit permission')
    if bool(a.client_id)!=bool(a.grant_id) or (a.allow_draft_edits and not a.client_id):
        cli.error('Explicit owner-issued local client grant required for draft changes')
    if any((a.fixture_accounting_db,a.fixture_portfolio,a.fixture_currency)) and not all((a.fixture_accounting_db,a.fixture_portfolio,a.fixture_currency)):
        cli.error('Explicit fixture accounting database, portfolio and currency required')
    if (a.scheduler_db or a.fixture_accounting_db or a.synthetic_tape or a.d1_fixture_reference) and a.environment!='FIXTURE':
        cli.error('Historical reports require explicit FIXTURE environment')
    try:
        access_clock=DraftAccessClock()
        def scoped_store(permission=None):
            guard=DraftAccessGuard(a.client_id,a.grant_id,permission,clock=access_clock) if a.client_id else None
            return DraftStore(a.database,subject=a.subject,provider=a.provider,environment=a.environment,account=a.account,
                              validate_for_review=_m1_validator,read_only=permission is None,
                              existing_only=True,access_guard=guard,require_current_review_validation=permission=='confirm')
        store=scoped_store()
        edit_store=scoped_store('edit') if a.allow_draft_edits else None
        confirmation_store=scoped_store('confirm') if a.allow_draft_confirmations else None
        scheduler=OfflineScheduler(a.scheduler_db,owner=a.subject,account=a.account,read_only=True) if a.scheduler_db else None
        accounting=(a.fixture_accounting_db,Account(Profile(a.provider,Environment.FIXTURE),a.account,a.fixture_portfolio,a.fixture_currency)) if a.fixture_accounting_db else None
        tape=_load_tape(a.synthetic_tape) if a.synthetic_tape else None
        reference=D1FixtureReference.from_file(a.d1_fixture_reference) if a.d1_fixture_reference else None
        portability=None
        if all(portability_args):
            from .strategy_portability import DraftPortability
            target=DraftStore(a.database,subject=a.subject,provider=a.portability_target_provider,environment=a.portability_target_environment,account=a.portability_target_account,existing_only=True,access_guard=DraftAccessGuard(a.client_id,a.portability_target_grant_id,'edit',clock=access_clock),validate_for_review=_m1_validator)
            portability=DraftPortability(store,target)
        asyncio.run(_serve(store,a.allow_draft_edits,a.allow_draft_confirmations,edit_store,confirmation_store,scheduler,accounting,tape,reference,portability))
    except (DraftError,ScheduleError,ValueError,OSError,sqlite3.Error):
        cli.error('Local draft store unavailable or permission denied')


if __name__=='__main__':
    main()
