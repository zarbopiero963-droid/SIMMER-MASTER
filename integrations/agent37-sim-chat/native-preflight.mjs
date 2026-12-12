import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {credentials,run} from './extended.mjs';
import {ReadFailure} from './read-resilience.mjs';
const dir=path.dirname(fileURLToPath(import.meta.url));
const uuid=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

async function invoke(marketId=null){
 const root=path.join(os.homedir(),'simmer-official-mcp.ZHPA1p','node_modules','simmer-mcp');
 const entry=path.join(root,'dist','mcp-server.js');
 const pkg=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
 if(pkg.name!=='simmer-mcp'||pkg.version!=='3.5.13'||
    createHash('sha256').update(fs.readFileSync(entry)).digest('hex')!=='5864b42afbf7054a4c50b265a72214d4fb9fd8caaa2809520f275c22fd62f604')
  throw new ReadFailure('READ_INVALID_RESPONSE');
 const req=createRequire(path.join(root,'package.json'));
 const {Client}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/index.js')));
 const {StdioClientTransport}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/stdio.js')));
 const transport=new StdioClientTransport({command:process.execPath,
  args:['--import',path.join(dir,'preflight-node-get-only.mjs'),entry],
  cwd:dir,env:{PATH:'/usr/bin:/bin',HOME:dir,SIMMER_API_KEY:credentials(),
   SIMMER_MCP_ALLOW_LIVE:'false',SIMMER_MCP_PYTHON:path.join(dir,'preflight-python.py'),
   ...(marketId?{SIMMER_CHAT_CONTEXT_ID:marketId}:{})},stderr:'ignore'});
 const client=new Client({name:'simmer-chat-sim-preflight',version:'1.0.0'});
 try{
  await client.connect(transport,{timeout:5000});
  const request=marketId?{name:'simmer_get_market_context',arguments:{market_id:marketId,venue:'sim'}}:
   {name:'simmer_preflight',arguments:{trading_venue:'sim',dry_run:true}};
  return await client.callTool(request,undefined,{timeout:24000});
 }finally{await client.close();}
}

export async function nativePreflight(args={},call=invoke,read=run){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).some(k=>k!=='market_id')||
    (Object.hasOwn(args,'market_id')&&(typeof args.market_id!=='string'||!uuid.test(args.market_id))))
  throw new ReadFailure('INVALID_ARGUMENTS');
 const scope=Object.hasOwn(args,'market_id')?args.market_id:null;
 const settled=await Promise.allSettled([call(),read('status'),...(scope?[read('catalog',{market_id:scope,limit:1,tradeable_only:true})]:[])]);
 const tool=settled[0].status==='fulfilled'?settled[0].value:null;
 const pf=!tool?.isError?tool?._meta?.result:null;
 const valid=pf?.venue==='sim'&&typeof pf.ok_to_trade==='boolean'&&typeof pf.reads_complete==='boolean'&&Array.isArray(pf.blockers);
 const settings=settled[1].status==='fulfilled'?settled[1].value:null;
 const pause=typeof settings?.trading_paused==='boolean'?settings.trading_paused:null;
 const listed=settled[2]?.status==='fulfilled'?settled[2].value:null;
 const listing=scope&&listed?.venue==='sim'&&Array.isArray(listed?.rows)?
  listed.rows.find(x=>x?.market_id===scope):null;
 const tradeable=typeof listing?.sim_tradeable==='boolean'?listing.sim_tradeable:null;
 return {kind:'native_sim_preflight_read',venue:'sim',native_status:valid?(pf.reads_complete?'READS_COMPLETE':'READS_INCOMPLETE'):'UNAVAILABLE',
  ok_to_trade:valid?pf.ok_to_trade:null,native_blockers:valid?pf.blockers.filter(x=>typeof x==='string'&&/^[A-Z_]{1,48}$/.test(x)).slice(0,20):[],
  trading_paused:pause,sdk_real_trading_enabled:typeof settings?.sdk_real_trading_enabled==='boolean'?settings.sdk_real_trading_enabled:null,
  market:scope?{market_id:scope,active_sim_catalog_match:listed?.venue==='sim'&&Array.isArray(listed?.rows)?Boolean(listing):null,provider_sim_tradeable:tradeable}:null,
  account_pause_applied_by_native_preflight:false,provider_write_authorization_verified:false,execution_authorized:false};
}

const limitedText=(x,max)=>typeof x==='string'?x.slice(0,max):null;
const num=x=>typeof x==='number'&&Number.isFinite(x)?x:null;
export async function nativeMarketContext(args={},call=invoke){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).length!==1||
    typeof args.market_id!=='string'||!uuid.test(args.market_id))throw new ReadFailure('INVALID_ARGUMENTS');
 const reply=await call(args.market_id);
 if(reply?.isError||reply?.content?.length!==1||reply.content[0]?.type!=='text'||
    typeof reply.content[0].text!=='string'||reply.content[0].text.length>300000)
  throw new ReadFailure('READ_INVALID_RESPONSE');
 let data;try{data=JSON.parse(reply.content[0].text);}catch{throw new ReadFailure('READ_INVALID_RESPONSE');}
 const m=data?.market;
 if(m?.id!==args.market_id)throw new ReadFailure('READ_INVALID_RESPONSE');
 const sim=data.positions?.sim;
 const position=typeof sim?.has_position==='boolean'?{has_position:sim.has_position,
  side:['yes','no'].includes(sim.side)?sim.side:null,shares:num(sim.shares),value_sim:num(sim.current_value),pnl_sim:num(sim.unrealized_pnl)}:null;
 const estimate_scope=data.slippage?.venue==='sim'?'SIM_PROVIDER_ESTIMATE':
  data.slippage?.venue==='polymarket'||data.slippage?.venue==='kalshi'?'NON_SIM_ESTIMATES_WITHHELD':'UNVERIFIED';
 const sim_estimates=estimate_scope==='SIM_PROVIDER_ESTIMATE'&&Array.isArray(data.slippage?.estimates)?
  data.slippage.estimates.slice(0,20).map(x=>({amount:num(x?.amount_usd),shares:num(x?.shares),avg_price:num(x?.avg_price),slippage_pct:num(x?.slippage_pct)})):null;
 return {kind:'native_market_context_read',requested_venue:'sim',market:{market_id:m.id,question:limitedText(m.question,300),
  status:limitedText(m.status,24),probability_reference:num(m.current_probability),resolves_at:limitedText(m.resolves_at,48),
  resolution_criteria:limitedText(m.resolution_criteria,1000)},
  sim_position:position,estimate_scope,sim_estimates,executable_quote:false,execution_authorized:false};
}
