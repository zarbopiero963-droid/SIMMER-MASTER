import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createHash } from 'node:crypto';
import { readonlyFetch, statusFailure, ReadFailure } from './read-resilience.mjs';
import { pathToFileURL } from 'node:url';
const origin = 'https://api.simmer.markets';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const amount = /^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/;
const keys = {
 catalog:['q','tags','sort','limit','offset','tradeable_only','market_id'],
 history:['limit','offset','market_id','since','until','include_failed'],
 history_evidence:['limit','offset','market_id','trade_id','since','until'],
 portfolio:[], positions:['market_id'], snapshot:['market_id'],
 plan:['market_id','side','action','quantity'],
 market_check:['condition_id','polymarket_slug','ticker'], status:[], settings:[], identity:[], monitors:[], commands:[]
};
const native = ['tools','portfolio','positions','markets'];
const usages = {catalog:'{\"q\":\"football\",\"tags\":\"sports\",\"limit\":5,\"offset\":0}',history:'{\"limit\":10,\"offset\":0}',plan:'{\"market_id\":\"<UUID>\",\"side\":\"yes\",\"action\":\"buy\",\"quantity\":\"1.25\"}'};
function reject(message) { throw new Error(message); }
const str = (v,max=250) => typeof v==='string' ? v.slice(0,max) : undefined;
const wireDecimal=v=>typeof v==='string'&&v.length<=96&&/^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$/.test(v)?v:null;
const scalar = v => typeof v==='number' && Number.isFinite(v) ? v : typeof v==='string' && v.length<=96 && /^-?(?:[0-9]+)(?:\.[0-9]+)?$/.test(v) ? v : undefined;
function query(op,a) {
 const p = new URLSearchParams({venue:'sim'});
 for (const [k,v] of Object.entries(a)) {
  if (k==='limit' || k==='offset') {
   const upper = k==='limit' ? (op==='catalog'?500:200) : Number.MAX_SAFE_INTEGER;
   if (!Number.isSafeInteger(v) || v<(k==='limit'?1:0) || v>upper) reject('Invalid '+k);
  } else if (k==='market_id') {
   if (typeof v!=='string'||!uuid.test(v)) reject('Invalid market_id');
  } else if (k==='since'||k==='until') {
   if (typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(v)||!Number.isFinite(Date.parse(v))) reject('Invalid UTC timestamp');
  } else if (k==='q'||k==='tags') {
   if (typeof v!=='string'||v.length<2||v.length>150||/[\u0000-\u001f]/u.test(v)) reject('Invalid '+k);
  } else if (k==='sort'&&!['volume','created'].includes(v)) reject('Invalid sort');
  else if ((k==='tradeable_only'||k==='include_failed')&&typeof v!=='boolean') reject('Invalid '+k);
  p.set(k==='market_id'&&op==='catalog'?'ids':k,String(v));
 }
 if(a.since&&a.until&&Date.parse(a.since)>Date.parse(a.until))reject('Reversed UTC interval');
 if(!p.has('limit'))p.set('limit','10');
 if(!p.has('offset'))p.set('offset','0');
 return p;
}
export function credentials() {
 const f=path.join(os.homedir(),'.config/simmer/credentials.env');
 const meta=fs.lstatSync(f);
 if(!meta.isFile()||meta.uid!==process.getuid()||(meta.mode&0o077)||meta.size>32768)reject('No private credential file');
 const matches=fs.readFileSync(f,'utf8').split(/\r?\n/).flatMap(l=>{
  const m=l.match(/^\s*(?:export\s+)?SIMMER_API_KEY\s*=\s*(.*?)\s*$/);
  return m?[m[1].replace(/^(['"])(.*)\1$/,'$2')]:[];
 });
 if(matches.length!==1||!/^[A-Za-z0-9._-]{8,512}$/.test(matches[0]))reject('Invalid credential format');
 return matches[0];
}
function reader(key,fetcher) {
 return async (route,query,exactFields=null) => {
  if(!['/api/sdk/agents/me','/api/sdk/trades','/api/sdk/markets','/api/sdk/user/settings','/api/sdk/settings','/api/sdk/positions/monitors','/api/sdk/markets/check','/api/sdk/portfolio','/api/sdk/positions'].includes(route))reject('Route not allowlisted');
  if(['/api/sdk/trades','/api/sdk/markets','/api/sdk/portfolio','/api/sdk/positions'].includes(route)&&query?.get('venue')!=='sim')reject('SIM scope required');
  const u=new URL(route,origin); if(query)u.search=query.toString();
  const r=await readonlyFetch(fetcher,u,{method:'GET',redirect:'error',headers:{Authorization:'Bearer '+key,Accept:'application/json'},signal:AbortSignal.timeout(10000)});
  if(r.status!==200)throw statusFailure(r.status);
  const chunks=[];let size=0;
  if(!r.body)reject('SIM response body missing');
  for await(const b of r.body){size+=b.length;if(size>2097152)reject('Response exceeds read budget; reduce page size');chunks.push(b);}
  let data;
  try{data=JSON.parse(Buffer.concat(chunks).toString('utf8'),exactFields?
      (k,v,c)=>exactFields.has(k)&&typeof v==='number'?(c?.source??null):v:undefined);}catch{throw new ReadFailure('READ_INVALID_RESPONSE');}
  if(!data||typeof data!=='object')reject('Invalid response');
  return data;
 };
}
function projectCatalog(data,p) {
 if(!Array.isArray(data.markets)||data.markets.length>Number(p.get('limit')))reject('Invalid markets page');
 const ids=new Set();
 const rows=data.markets.map(x=>{
  if(!x||!uuid.test(x.id)||ids.has(x.id)||(x.venue!=null&&x.venue!=='sim')||
    (p.has('ids')&&x.id!==p.get('ids')))reject('Market response outside requested scope');
  ids.add(x.id);
  return {market_id:x.id,question:str(x.question),status:str(x.status,24),
   indicative_yes_probability:scalar(x.current_probability),resolves_at:str(x.resolves_at,48),
   sim_tradeable:typeof x.sim_tradeable==='boolean'?x.sim_tradeable:undefined,
   tags:Array.isArray(x.tags)?x.tags.slice(0,20).map(t=>str(t,40)).filter(Boolean):undefined};
 });
 const total = Number.isSafeInteger(data.total)&&data.total>=0?data.total:undefined;
 const offset=Number(p.get('offset'));
 return {kind:'sim_catalog_page',venue:'sim',offset,limit:Number(p.get('limit')),returned:rows.length,
   total_window:total,capped:typeof data.capped_at_limit==='boolean'?data.capped_at_limit:undefined,
   truncated:typeof data.truncated==='boolean'?data.truncated:undefined,empty_reason:str(data.empty_reason,50),
   next_offset:!p.has('ids')&&rows.length>0&&total!=null&&offset+rows.length<total?offset+rows.length:null,
   executable_quote:false,rows};
}

const portfolioFields=new Set(['balance','pnl']);
const positionFields=new Set(['shares_yes','shares_no']);
const historyFields=new Set(['shares','price','cost','fee','proceeds','shares_bought','shares_sold']);
function invalid(){throw new ReadFailure('READ_INVALID_RESPONSE');}
function simPortfolio(data,requested_at,observed_at) {
 const sim=data?.sim;
 const balance=wireDecimal(sim?.balance);
 if(balance===null||balance.startsWith('-'))invalid();
 return {kind:'provider_read_sim_portfolio',venue:'sim',requested_at_utc:requested_at,observed_at_utc:observed_at,
  balance_sim:balance,pnl_sim:wireDecimal(sim.pnl),position_count:Number.isSafeInteger(sim.positions_count)&&sim.positions_count>=0?sim.positions_count:null,
  pnl_stale:typeof sim.pnl_stale==='boolean'?sim.pnl_stale:null,execution_certified:false};
}
function simPositions(data,identity,market_id,requested_at,observed_at) {
 if(typeof identity?.agent_id!=='string'||!uuid.test(identity.agent_id)||data?.agent_id!==identity.agent_id||
    !Array.isArray(data.positions)||data.positions.length>10000)invalid();
 if(data.positions.some(x=>x?.venue!=='sim'||typeof x.market_id!=='string'||!uuid.test(x.market_id)))invalid();
 const matching=data.positions.filter(x=>x.market_id===market_id);
 if(matching.length>1)invalid();
 const row=matching[0];
 const yes=wireDecimal(row?.shares_yes),no=wireDecimal(row?.shares_no);
 if(row&&(!yes||!no||yes.startsWith('-')||no.startsWith('-')))invalid();
 return {kind:'provider_read_sim_active_position',venue:'sim',identity_verified:true,market_id,requested_at_utc:requested_at,observed_at_utc:observed_at,
  state:row?'OBSERVED':'NOT_OBSERVED',shares_yes:yes,shares_no:no,execution_certified:false};
}
export async function run(op,args={},fetcher=globalThis.fetch,key) {
 if(!Object.hasOwn(keys,op)||!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).some(k=>!keys[op].includes(k)))reject('Invalid command or arguments');
 if(op==='commands')return {native_mcp:native,official_rest:['catalog','history','status','settings','identity','monitors','market_check','portfolio','positions'],
   local_only:['plan'],examples:usages,live_enabled:false,submit_available:false,order_book_sim:'not exposed'};
 if(op==='plan'){
  if(typeof args.market_id!=='string'||!uuid.test(args.market_id)||!['yes','no'].includes(args.side)||
      !['buy','sell'].includes(args.action)||typeof args.quantity!=='string'||args.quantity.length>100||
      !amount.test(args.quantity)||!/[1-9]/.test(args.quantity))reject('Invalid plan');
  const intent={venue:'sim',market_id:args.market_id,side:args.side,action:args.action,
   [args.action==='buy'?'amount_sim':'shares']:args.quantity};
  return {kind:'local_only_no_order',intent,fingerprint:createHash('sha256').update(JSON.stringify(intent)).digest('hex'),
   execution:'blocked',order_id:null};
 }
 if(['positions','snapshot'].includes(op)&&(typeof args.market_id!=='string'||!uuid.test(args.market_id)))
  throw new ReadFailure('INVALID_ARGUMENTS');
 const get=reader(key??credentials(),fetcher);
 const now=()=>new Date().toISOString();
 const readPortfolio=async()=>{
  const requested=now();
  return simPortfolio(await get('/api/sdk/portfolio',new URLSearchParams({venue:'sim'}),portfolioFields),requested,now());
 };
 const readPosition=async()=>{
  const requested=now();
  const [identity,positions]=await Promise.all([get('/api/sdk/agents/me'),
   get('/api/sdk/positions',new URLSearchParams({venue:'sim',status:'active'}),positionFields)]);
  return simPositions(positions,identity,args.market_id,requested,now());
 };
 if(op==='portfolio')return await readPortfolio();
 if(op==='positions')return await readPosition();
 if(op==='snapshot'){
  const [portfolio,position]=await Promise.all([readPortfolio(),readPosition()]);
  return {kind:'simmer_sim_evidence_snapshot',venue:'sim',atomic:false,execution_certified:false,portfolio,position};
 }
 if(op==='market_check'){
  if(Object.keys(args).length!==1)reject('Select exactly one market identifier');
  const p=new URLSearchParams();
  if(Object.hasOwn(args,'condition_id')){
   if(typeof args.condition_id!=='string'||!/^0x[0-9a-f]{64}$/i.test(args.condition_id))reject('Invalid condition ID');
   p.set('condition_id',args.condition_id.toLowerCase());
  }else if(Object.hasOwn(args,'polymarket_slug')){
   if(typeof args.polymarket_slug!=='string'||! /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(args.polymarket_slug)||args.polymarket_slug.length>160)reject('Invalid Polymarket slug');
   p.set('url','https://polymarket.com/event/'+args.polymarket_slug);
  }else{
   if(typeof args.ticker!=='string'||! /^[A-Z0-9][A-Z0-9._-]{1,127}$/.test(args.ticker))reject('Invalid Kalshi ticker');
   p.set('ticker',args.ticker);
  }
  const d=await get('/api/sdk/markets/check',p);
  if(typeof d.exists!=='boolean'||(d.exists&&(typeof d.market_id!=='string'||!uuid.test(d.market_id))))
   throw new ReadFailure('READ_INVALID_RESPONSE');
  return {kind:'simmer_market_check',selector:Object.keys(args)[0],exists:d.exists,
   market_id:d.exists?d.market_id:null,sim_tradeable:null,import_performed:false};
 }
 if(op==='monitors'){
  const d=await get('/api/sdk/positions/monitors');
  if(!Array.isArray(d.settings)||d.settings.length>1000)reject('Invalid monitor response');
  const counts={sim:0,polymarket:0,kalshi:0,unstated:0};
  for(const row of d.settings){
   if(!row||typeof row!=='object')reject('Invalid monitor row');
   counts[['sim','polymarket','kalshi'].includes(row.venue)?row.venue:'unstated']++;
  }
  return {kind:'provider_read_account_monitor_scope',monitors:d.settings.length,by_venue:counts,
   all_returned_venues_declared:counts.unstated===0,execution_authorized:false};
 }
 if(op==='settings'){
  const d=await get('/api/sdk/settings');
  if(typeof d.sdk_real_trading_enabled!=='boolean')reject('SDK setting unavailable');
  const flag=name=>typeof d[name]==='boolean'?d[name]:null;
  const known=name=>Object.hasOwn(d,name)?(d[name]===null?'absent':typeof d[name]==='string'&&d[name]?'present':'unknown'):'unknown';
  return {kind:'provider_read',sdk_real_trading_enabled:d.sdk_real_trading_enabled,
   trading_paused:flag('trading_paused'),has_legacy_wallet:flag('has_legacy_wallet'),
   polymarket_allowances_set:flag('polymarket_allowances_set'),
   wallet_status:known('wallet_address'),deposit_wallet_status:known('deposit_wallet_address'),
   solana_wallet_status:known('solana_wallet_address')};
 }
 if(op==='identity'){
  const d=await get('/api/sdk/agents/me');
  if(typeof d.agent_id!=='string'||!uuid.test(d.agent_id))reject('SIM agent not verified');
  const plan=[d.plan,d.tier,d.account_tier,d.subscription_tier].find(x=>typeof x==='string'&&['free','pro','elite'].includes(x.toLowerCase()));
  return {kind:'provider_read',identity_verified:true,agent_name:str(d.name,60),
   plan_reported:plan?.toLowerCase()??null,agent_real_trading_enabled:typeof d.real_trading_enabled==='boolean'?d.real_trading_enabled:null};
 }
 if(op==='status'){
  const d=await get('/api/sdk/user/settings');
  if(typeof d.trading_paused!=='boolean')reject('Pause state unavailable');
  return {kind:'provider_read',venue:'sim',trading_paused:d.trading_paused,
   sdk_real_trading_enabled:typeof d.sdk_real_trading_enabled==='boolean'?d.sdk_real_trading_enabled:undefined,
   max_trades_per_day:Number.isSafeInteger(d.max_trades_per_day)&&d.max_trades_per_day>=0?d.max_trades_per_day:null,
   max_position_usd:scalar(d.max_position_usd)??null,
   default_stop_loss_pct:scalar(d.default_stop_loss_pct)??null,
   default_take_profit_pct:scalar(d.default_take_profit_pct)??null,
   auto_risk_monitor_enabled:typeof d.auto_risk_monitor_enabled==='boolean'?d.auto_risk_monitor_enabled:null,
   scope:'account_global',submit_available:false,live_enabled:false};
 }
 let searchArgs=args;
 if(op==='history_evidence'){
  const {trade_id,market_id,...bounds}=args;
  if(typeof trade_id!=='string'||!uuid.test(trade_id)||typeof market_id!=='string'||!uuid.test(market_id))
   throw new ReadFailure('INVALID_ARGUMENTS');
  searchArgs={...bounds,market_id,include_failed:true};
 }
 const p=query(op==='history_evidence'?'history':op,searchArgs);
 if(op==='catalog'){
  p.set('status','active');
  return projectCatalog(await get('/api/sdk/markets',p),p);
 }
 const identity=await get('/api/sdk/agents/me');
 if(typeof identity.agent_id!=='string'||!uuid.test(identity.agent_id))reject('SIM agent not verified');
 p.set('agent_id',identity.agent_id);
 const requested=now();
 const d=await get('/api/sdk/trades',p,historyFields);
 const observed=now();
 const list=d.trades, ids=new Set();
 if(!Array.isArray(list)||list.length>Number(p.get('limit')))reject('Invalid history page');
 const rows=list.map(x=>{
  // History rows carry the trade identifier as `id` (authentic READ_ONLY shape, issue #102);
  // a `trade_id` naming a different trade makes the row ambiguous, never resolved by preference.
  const id=x?.id;
  if(!x||x.venue!=='sim'||x.agent_id!==identity.agent_id||typeof id!=='string'||!uuid.test(id)||ids.has(id)||
     (Object.hasOwn(x,'trade_id')&&x.trade_id!==id)||
     (args.market_id&&x.market_id!==args.market_id))reject('History response outside requested scope');
  ids.add(id);
  return {trade_id:id,market_id:uuid.test(x.market_id)?x.market_id:undefined,side:str(x.side,8),action:str(x.action,8),
   created_at:str(x.created_at,48),fill_status:str(x.fill_status,24),shares:wireDecimal(x.shares),
   price:wireDecimal(x.price),cost:wireDecimal(x.cost),fee:wireDecimal(x.fee),
   proceeds:wireDecimal(x.proceeds),shares_bought:wireDecimal(x.shares_bought),shares_sold:wireDecimal(x.shares_sold),
   failure_category:str(x.failure_category,32)};
 });
 const total=Number.isSafeInteger(d.total)&&d.total>=0?d.total:undefined;
 const offset=Number(p.get('offset'));
 const next=rows.length>0&&total!=null&&offset+rows.length<total?offset+rows.length:null;
 if(op==='history_evidence'){
  const row=rows.find(x=>x.trade_id===args.trade_id)??null;
  return {kind:'sim_trade_history_evidence',venue:'sim',identity_verified:true,market_id:args.market_id,trade_id:args.trade_id,
   state:row?'OBSERVED_IN_HISTORY':'NOT_OBSERVED_IN_PAGE',row,requested_at_utc:requested,observed_at_utc:observed,
   offset,limit:Number(p.get('limit')),since:args.since??null,until:args.until??null,returned:rows.length,total_reported:total??null,next_offset:next,include_failed_requested:true,execution_certified:false};
 }
 return {kind:'sim_history_page',venue:'sim',offset,limit:Number(p.get('limit')),returned:rows.length,
  total_reported:total,next_offset:next,rows};
}
if(process.argv[1]&&pathToFileURL(path.resolve(process.argv[1])).href===import.meta.url){
 try{
  const [op,raw='{}',...extra]=process.argv.slice(2);
  if(extra.length||raw.length>2048)reject('Invalid command arguments');
  let params;try{params=JSON.parse(raw);}catch{reject('Invalid JSON arguments');}
  console.log(JSON.stringify(await run(op,params)));
 }catch(e){const safe=e instanceof SyntaxError?'Invalid provider JSON':e.message;
  console.error(JSON.stringify({ok:false,error:/^[A-Za-z0-9 ',;_-]{1,125}$/.test(safe)?safe:'Read unavailable',http_status:e instanceof ReadFailure?e.httpStatus:undefined,order_sent:false}));
  process.exitCode=2;
 }
}
