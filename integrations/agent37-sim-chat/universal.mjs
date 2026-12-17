import { readFile } from 'node:fs/promises';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import os from 'node:os';
import { run } from './extended.mjs';
import { reference } from './native-reference.mjs';
import { ReadFailure } from './read-resilience.mjs';
import { eventLookup, marketLookup, searchFixtures } from './polymarket-reference.mjs';
import { freeDailyLimit, prepareImport } from './import-plan.mjs';
import { nativePreflight } from './native-preflight.mjs';
import { planAccountPause } from './account-pause.mjs';
import {streamRead,streamWatch} from './public-stream.mjs';
import {readContinuity} from './stream-supervisor.mjs';
import { discoverBridgeProfiles, requireSimBridgeDispatch } from './bridge-profiles.mjs';

const dir = path.dirname(fileURLToPath(import.meta.url));
const native = (command) => async (args) => {
  if (Object.keys(args).length && (command !== 'markets' || Object.keys(args).some(k => k !== 'q')))
    fail('INVALID_ARGUMENTS');
  if (args.q != null && (typeof args.q !== 'string' || !/^[\p{L}\p{N} .,'-]{2,64}$/u.test(args.q)))
    fail('INVALID_ARGUMENTS');
  const { stdout } = await promisify(execFile)(process.execPath,
    [path.join(dir, 'read.mjs'), command, ...(args.q == null ? [] : [args.q])],
    { cwd: dir, env: { HOME: os.homedir(), PATH: '/usr/bin:/bin' }, timeout: 24000, maxBuffer: 150000 });
  return JSON.parse(stdout);
};
const rest = command => args => run(command,args);
const binding = (handler, kind, schema, output) => Object.freeze({
  run:handler, kind, schema, output, modes:['SIM'],
  proof:kind==='LOCAL_ONLY'?'OFFLINE_PASS':kind==='REFERENCE'?'NATIVE_LOCAL_PASS':kind==='PUBLIC_REFERENCE'?'PUBLIC_PROVIDER_READ_PASS':'PROVIDER_READ_PASS'
});
const obj = props => ({type:'object',additionalProperties:false,properties:props});
const oneOf=(schema,...names)=>({...schema,oneOf:names.map(name=>({required:[name]}))});
const text = {type:'string'};
const limit = {type:'integer',minimum:1}, offset = {type:'integer',minimum:0};
const stream=op=>async args=>{
 try{return await streamRead(op,args);}
 catch(e){throw new ReadFailure(e.message==='INVALID_ARGUMENTS'?'INVALID_ARGUMENTS':'STREAM_NOT_READY');}
};
const handlers = new Map([
 ['local:sim_trade_history_evidence',binding(rest('history_evidence'),'COMPOSITE_READ',
  {...obj({market_id:text,trade_id:text,limit:{...limit,maximum:200},offset,since:text,until:text}),required:['market_id','trade_id']},
  ['kind','venue','identity_verified','market_id','trade_id','state','row','offset','limit','since','until','returned','total_reported','next_offset','include_failed_requested','execution_certified'])],
 ['rest:GET /api/sdk/portfolio',binding(rest('portfolio'),'READ',obj({}),['kind','venue','requested_at_utc','observed_at_utc','balance_sim','pnl_sim','position_count','pnl_stale','execution_certified'])],
 ['rest:GET /api/sdk/positions',binding(rest('positions'),'READ',{...obj({market_id:text}),required:['market_id']},['kind','venue','identity_verified','market_id','requested_at_utc','observed_at_utc','state','shares_yes','shares_no','execution_certified'])],
 ['local:sim_evidence_snapshot',binding(rest('snapshot'),'COMPOSITE_READ',{...obj({market_id:text}),required:['market_id']},['kind','venue','atomic','execution_certified','portfolio','position'])],
 ['local:account_pause_preview',binding(args=>planAccountPause(args),'SCOPED_ACCOUNT_PREVIEW',
  {...obj({trading_paused:{type:'boolean'},expected_trading_paused:{type:'boolean'}}),required:['trading_paused','expected_trading_paused']},
  ['kind','before','after','requested','sdk_real_trading_enabled','patch_attempted','provider_http_status','outcome','execution_authorized'])],
 ['local:polymarket_stream_status',binding(stream('status'),'LOCAL_PUBLIC_CACHE',obj({}),['source','scope','cache_stale','watchlist','channels','history_entries'])],
 ['local:polymarket_stream_snapshot',binding(stream('snapshot'),'LOCAL_PUBLIC_CACHE',oneOf(obj({token_id:text,game_id:text,depth:{...limit,maximum:100}}),'token_id','game_id'),['source','scope','cache_stale','found','fresh','book','game'])],
 ['local:polymarket_stream_history',binding(stream('history'),'LOCAL_PUBLIC_CACHE',oneOf(obj({token_id:text,game_id:text,limit:{...limit,maximum:100}}),'token_id','game_id'),['source','scope','cache_stale','rows','may_have_gaps'])],
 ['local:polymarket_stream_continuity',binding(()=>readContinuity(),'LOCAL_PUBLIC_CACHE',obj({}),['source','coverage','samples','market','sports'])],
 ['local:polymarket_stream_watch',binding(async args=>{
  try{return await streamWatch(args);}
  catch(e){throw new ReadFailure(e.message==='INVALID_ARGUMENTS'||e.message==='INVALID_STREAM_CONFIG'?'INVALID_ARGUMENTS':'STREAM_NOT_READY');}
 },'LOCAL_WATCHLIST',{...obj({tokens:{type:'array',items:text,maxItems:20},game_ids:{type:'array',items:text,maxItems:20}}),required:['tokens','game_ids']},['source','scope','state','watchlist'])],
 ['mcp:simmer_preflight',binding(args=>nativePreflight(args),'READ',obj({market_id:text}),
  ['kind','venue','native_status','ok_to_trade','native_blockers','trading_paused','sdk_real_trading_enabled','market','account_pause_applied_by_native_preflight','provider_write_authorization_verified','execution_authorized'])],
 ['local:polymarket_fixture_search',binding(args=>searchFixtures(args),'PUBLIC_REFERENCE',
  {...obj({home:text,away:text,date:text,timezone:text,page:limit,limit:{...limit,maximum:50}}),required:['home','away','date']},
  ['kind','scope','date','timezone','page','next_page','provider_returned','kickoff_unknown','matches','related_groups_enumerated','sim_availability_verified'])],
 ['local:simmer_import_plan',binding(args=>prepareImport(args,rest('market_check')),'COMPOSITE_READ',
  oneOf({...obj({event_slug:text,event_id:text,condition_ids:{type:'array',items:text,minItems:1,maxItems:freeDailyLimit},
            reported_remaining:{type:'integer',minimum:0,maximum:freeDailyLimit}}),required:['condition_ids']},'event_slug','event_id'),
  ['kind','mode','event','rows','duplicate_inputs_removed','registry_checks','quota','draft','individual_importability_verified','execution_authorized','import_performed'])],
 ['local:polymarket_market',binding(args=>marketLookup(args,rest('market_check')),'COMPOSITE_READ',oneOf(obj({slug:text,gamma_market_id:text}),'slug','gamma_market_id'),['kind','market','registry','sim_tradeable','executable_quotes','import_performed'])],
 ['local:polymarket_event',binding(args=>eventLookup(args),'PUBLIC_REFERENCE',oneOf(obj({slug:text,event_id:text,limit:{...limit,maximum:100},offset}),'slug','event_id'),['kind','event_id','slug','market_count','markets','next_offset'])],
 ['rest:GET /api/sdk/markets/check',binding(rest('market_check'),'READ',oneOf(obj({condition_id:text,polymarket_slug:text,ticker:text}),'condition_id','polymarket_slug','ticker'),['exists','market_id','sim_tradeable','import_performed'])],
 ['mcp:simmer_browse_markets',binding(args=>reference('simmer_browse_markets',args),'PUBLIC_REFERENCE',obj({q:text,tags:text,limit:{...limit,maximum:200},status:{enum:['active','resolved','trending','new','ending']},min_volume:{type:'number',minimum:0},local_offset:offset,fixture:{...obj({home:text,away:text,date:text}),required:['home','away']}}),['kind','scope','provider_requested_limit','provider_returned','provider_limit_exceeded','local_limit','returned_count','duplicates_removed','matched_returned','next_local_offset','output_truncated','markets'])],
 ['mcp:simmer_get_leaderboard',binding(args=>reference('simmer_get_leaderboard',args),'PUBLIC_REFERENCE',obj({limit:{...limit,maximum:50}}),['kind','scope','legs'])],
 ['rest:GET /api/sdk/positions/monitors',binding(rest('monitors'),'READ',obj({}),['kind','monitors','by_venue','all_returned_venues_declared','execution_authorized'])],
 ['mcp:list_skills',binding(args=>reference('list_skills',args),'REFERENCE',obj({}),['kind','items'])],
 ['mcp:get_skill_docs',binding(args=>reference('get_skill_docs',args),'REFERENCE',{...obj({slug:text}),required:['slug']},['kind','slug','document','truncated'])],
 ['rest:GET /api/sdk/agents/me',binding(rest('identity'),'READ',obj({}),['identity_verified','agent_name','plan_reported','agent_real_trading_enabled'])],
 ['rest:GET /api/sdk/settings',binding(rest('settings'),'READ',obj({}),['sdk_real_trading_enabled','trading_paused','wallet_status','deposit_wallet_status','solana_wallet_status'])],
 ['mcp:get_portfolio',binding(native('portfolio'),'READ',obj({}),['venue','balance_sim','pnl_sim'])],
 ['mcp:get_positions',binding(native('positions'),'READ',obj({}),['venue','returned','rows'])],
 ['mcp:simmer_get_markets',binding(native('markets'),'READ',obj({q:text}),['venue','returned','rows'])],
 ['rest:GET /api/sdk/markets',binding(rest('catalog'),'READ',obj({q:text,tags:text,sort:{enum:['volume','created']},limit:{...limit,maximum:500},offset,tradeable_only:{type:'boolean'},market_id:text}),['rows','next_offset','total_window','capped','executable_quote'])],
 ['rest:GET /api/sdk/trades',binding(rest('history'),'READ',obj({market_id:text,limit:{...limit,maximum:200},offset,since:text,until:text,include_failed:{type:'boolean'}}),['rows','next_offset','total_reported'])],
 ['rest:GET /api/sdk/user/settings',binding(rest('status'),'READ',obj({}),['scope','trading_paused','sdk_real_trading_enabled','max_trades_per_day','max_position_usd','default_stop_loss_pct','default_take_profit_pct','auto_risk_monitor_enabled'])],
 ['local:plan',binding(rest('plan'),'LOCAL_ONLY',{...obj({market_id:text,side:{enum:['yes','no']},action:{enum:['buy','sell']},quantity:text}),required:['market_id','side','action','quantity']},['intent','fingerprint','execution','order_id'])]
]);
// Related operations share a domain, not necessarily a signature, scope or guarantee.
const related = [
  ['rest:GET /api/sdk/markets','mcp:simmer_get_markets','sdk:simmer_sdk.client.SimmerClient.get_markets'],
  ['rest:GET /api/sdk/positions','mcp:get_positions','sdk:simmer_sdk.client.SimmerClient.get_positions'],
  ['rest:GET /api/sdk/portfolio','mcp:get_portfolio','sdk:simmer_sdk.client.SimmerClient.get_portfolio'],
  ['rest:GET /api/sdk/trades','sdk:simmer_sdk.client.SimmerClient.get_trades'],
  ['rest:GET /api/sdk/markets/check','sdk:simmer_sdk.client.SimmerClient.check_market_exists'],
  ['rest:POST /api/sdk/trade','mcp:simmer_trade','sdk:simmer_sdk.client.SimmerClient.trade'],
  ['rest:GET /api/sdk/settings','sdk:simmer_sdk.client.SimmerClient.get_settings'],
];
function fail(code) { const e=new Error(code); e.code=code; throw e; }
function plain(args) { return !!args && Object.getPrototypeOf(args)===Object.prototype; }

const unqualifiedContext = new Set([
 'mcp:simmer_get_market_context', 'rest:GET /api/sdk/context/{market_id}',
 'sdk:simmer_sdk.client.SimmerClient.get_market_context'
]);

function operationEffect(h){
 if(!h)return 'NOT_EXPOSED';
 if(h.kind==='LOCAL_WATCHLIST')return 'LOCAL_CONFIG_WRITE';
 if(h.kind==='LOCAL_PUBLIC_CACHE'||h.kind==='REFERENCE')return 'LOCAL_READ';
 if(h.kind==='LOCAL_ONLY')return 'LOCAL_PREVIEW';
 if(h.kind==='SCOPED_ACCOUNT_PREVIEW')return 'PROVIDER_READ_PREVIEW';
 if(h.kind==='PUBLIC_REFERENCE')return 'PUBLIC_READ';
 if(h.kind==='READ'||h.kind==='COMPOSITE_READ')return 'PROVIDER_READ';
 return 'UNCLASSIFIED';
}
function invocation(id,h){
 if(!h||operationEffect(h)==='UNCLASSIFIED')return undefined;
 return {runner:'node',script:path.join(dir,'universal.mjs'),verb:'call',
  request_template:{mode:'SIM',id,args:{}},required_args:[...(h.schema.required??[])],
  required_one_of:h.schema.oneOf?.map(x=>x.required[0])};
}
export function describe(row) {
  const b=handlers.get(row.id);
  const localStream=b?.kind==='LOCAL_PUBLIC_CACHE'||b?.kind==='LOCAL_WATCHLIST';
  const namespace=row.surface==='rest'?row.id.split(' ')[1]:null;
  const serverOnly=row.surface==='rest'&&row.documented===false;
  const contractBlocked=unqualifiedContext.has(row.id);
  const classification=contractBlocked?'BLOCKED_PROVIDER_CONTRACT':serverOnly?(/^\/(?:api\/admin|api\/internal|internal)(?:\/|$)/.test(namespace)
    ?'RESTRICTED_NAMESPACE_NOT_EXPOSED':/^\/x402(?:\/|$)/.test(namespace)
      ?'PAYMENT_SCOPE_NOT_EXPOSED':b?.kind==='SCOPED_ACCOUNT_PREVIEW'?'QUALIFIED_PREVIEW':b?'QUALIFIED_READ':'SERVER_SCHEMA_ONLY_UNQUALIFIED'):undefined;
  const peers=related.find(group=>group.includes(row.id))?.filter(id=>id!==row.id);
  return {...row,classification,related_not_equivalent:peers,bridge:!b?'NOT_EXPOSED':b.kind,effect:operationEffect(b),invocation:invocation(row.id,b),modes:b?.modes??[],input_schema:b?.schema,
    output_fields:b?.output,proof:row.id==='mcp:simmer_preflight'?'INCOMPLETE_BY_POLICY':localStream?'LOCAL_RUNTIME_VERIFY_PER_CALL':b?.kind==='SCOPED_ACCOUNT_PREVIEW'?'NO_WRITE_PROVIDER_PROOF':b?.proof??'DISCOVERY_ONLY',
    free:localStream?'PUBLIC_FEED_NO_CREDENTIAL':b?.kind==='SCOPED_ACCOUNT_PREVIEW'?'WRITE_ENTITLEMENT_NOT_VERIFIED':b?.kind==='LOCAL_ONLY'?'NOT_APPLICABLE':b?.kind==='REFERENCE'?'KEYLESS_NATIVE_REFERENCE':b?.kind==='PUBLIC_REFERENCE'?'KEYLESS_PUBLIC_DATA':b?'OBSERVED_FOR_CURRENT_READ_PROFILE':'NOT_QUALIFIED',
    permissions:localStream?[b.kind==='LOCAL_WATCHLIST'?'local_watchlist_write':'local_cache_read']:b?.kind==='SCOPED_ACCOUNT_PREVIEW'?['existing_profile_read','account_pause_preview']:b?.kind==='LOCAL_ONLY'?['local_prepare']:b?.kind==='REFERENCE'?['keyless_reference']:b?.kind==='PUBLIC_REFERENCE'?['keyless_public_read']:b?['existing_profile_read']:[],
    errors:b?['EXPLICIT_MODE_REQUIRED','LIVE_DISABLED','INVALID_ARGUMENTS','READ_TIMEOUT','READ_RATE_LIMITED','READ_UPSTREAM_UNAVAILABLE','READ_NETWORK_UNAVAILABLE','READ_ACCESS_DENIED','READ_HTTP_ERROR','READ_INVALID_RESPONSE','READ_TRANSPORT_ERROR','OPERATION_FAILED']:[contractBlocked?'BLOCKED_PROVIDER_CONTRACT':'OPERATION_NOT_EXPOSED']};
}
export function localRows() { return [{id:'local:plan',surface:'local',name:'plan',official:false},{id:'local:sim_trade_history_evidence',surface:'local',name:'sim_trade_history_evidence',official:false,source:'Simmer authenticated trade history plus exact receipt ID match'},{id:'local:sim_evidence_snapshot',surface:'local',name:'sim_evidence_snapshot',official:false,source:'Simmer authenticated portfolio and active position reads'},{id:'local:polymarket_event',surface:'local',name:'polymarket_event',official:false,source:'Polymarket Gamma public API'},{id:'local:polymarket_market',surface:'local',name:'polymarket_market',official:false,source:'Polymarket Gamma and Simmer market check'},{id:'local:simmer_import_plan',surface:'local',name:'simmer_import_plan',official:false,source:'Simmer import contract, preview only'},{id:'local:polymarket_fixture_search',surface:'local',name:'polymarket_fixture_search',official:false,source:'Polymarket Gamma public search'}, {id:'local:account_pause_preview',surface:'local',name:'account_pause_preview',official:false,source:'Simmer global settings read and local preview'}, ...['status','snapshot','history','continuity','watch'].map(op=>({id:'local:polymarket_stream_'+op,surface:'local',name:'polymarket_stream_'+op,official:false,source:'Polymarket public WebSocket cache'}))]; }
export async function call(input, execute) {
  if(!plain(input)||Object.keys(input).some(k=>!['mode','id','args'].includes(k)))fail('INVALID_ARGUMENTS');
  requireSimBridgeDispatch(input.mode);
  if(unqualifiedContext.has(input.id))fail('BLOCKED_PROVIDER_CONTRACT');
  const h=handlers.get(input.id);
  if(!h)fail('OPERATION_NOT_EXPOSED');
  const args=input.args??{};
  if(!plain(args)||Object.keys(args).some(k=>!Object.hasOwn(h.schema.properties,k))||
      (h.schema.required??[]).some(k=>!Object.hasOwn(args,k))||
      (h.schema.oneOf&&h.schema.oneOf.filter(x=>x.required.every(k=>Object.hasOwn(args,k))).length!==1))fail('INVALID_ARGUMENTS');
  try { return await (execute?execute(input.id,args):h.run(args)); }
  catch(e) { if(e instanceof ReadFailure)throw e; fail('OPERATION_FAILED'); }
}
async function cli() {
  const [op,raw='{}',...extra]=process.argv.slice(2);
  if(extra.length||raw.length>4096)fail('INVALID_ARGUMENTS');
  let input;
  try { input=JSON.parse(raw); } catch { fail('INVALID_ARGUMENTS'); }
  if(op==='call')return await call(input);
  if(op==='profiles')return discoverBridgeProfiles(input);
  if(!plain(input))fail('INVALID_ARGUMENTS');
  const snapshot=JSON.parse(await readFile(path.join(dir,'registry.json'),'utf8'));
  if(snapshot.version!==1||!Array.isArray(snapshot.operations))fail('REGISTRY_UNAVAILABLE');
  const rows=[...snapshot.operations,...localRows()];
  if(op==='describe'){
    if(typeof input.id!=='string')fail('INVALID_ARGUMENTS');
    const row=rows.find(x=>x.id===input.id);
    if(!row)fail('UNKNOWN_OPERATION');
    return describe(row);
  }
  if(op!=='list')fail('INVALID_ARGUMENTS');
  return listOperations(snapshot,input);
}
export function listOperations(snapshot,input={}){
  if(!plain(input)||Object.keys(input).some(k=>!['surface','q','offset','limit','invocable_only'].includes(k)))fail('INVALID_ARGUMENTS');
  if(snapshot?.version!==1||!Array.isArray(snapshot.operations))fail('REGISTRY_UNAVAILABLE');
  const {surface,q='',offset=0,limit=20,invocable_only=false}=input;
  if(surface!=null&&!['rest','mcp','sdk','local'].includes(surface)||typeof q!=='string'||q.length>120||
      !Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(limit)||limit<1||limit>100||
      typeof invocable_only!=='boolean')fail('INVALID_ARGUMENTS');
  const all=[...snapshot.operations,...localRows()];
  const matched=all.filter(x=>(surface==null||x.surface===surface)&&x.id.toLowerCase().includes(q.toLowerCase()));
  const available=matched.filter(x=>handlers.has(x.id));
  const hits=invocable_only?available:matched;
  return {sources:snapshot.sources,counts:snapshot.counts,live_enabled:false,invocable_only,
    invocable_count:available.length,total:hits.length,next_offset:offset+limit<hits.length?offset+limit:null,
    rows:hits.slice(offset,offset+limit).map(x=>{
      const d=describe(x);
      return {id:x.id,official:x.official,bridge:d.bridge,effect:d.effect,classification:d.classification,required_args:d.invocation?.required_args,required_one_of:d.invocation?.required_one_of};
    })};
}
if(process.argv[1]&&pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url){
  try{console.log(JSON.stringify(await cli()));}
  catch(e){console.error(JSON.stringify({ok:false,error:e.code&&/^[A-Z_]{1,48}$/.test(e.code)?e.code:'OPERATION_FAILED',http_status:e instanceof ReadFailure?e.httpStatus:undefined,order_sent:false}));process.exitCode=2;}
}
