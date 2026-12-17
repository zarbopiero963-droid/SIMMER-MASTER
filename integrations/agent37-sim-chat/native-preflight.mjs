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

async function invoke(){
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
   SIMMER_MCP_ALLOW_LIVE:'false',SIMMER_MCP_PYTHON:path.join(dir,'preflight-python.py')},stderr:'ignore'});
 const client=new Client({name:'simmer-chat-sim-preflight',version:'1.0.0'});
 try{
  await client.connect(transport,{timeout:5000});
  const request={name:'simmer_preflight',arguments:{trading_venue:'sim',dry_run:true}};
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
  ok_to_trade:valid&&pf.reads_complete?pf.ok_to_trade:null,native_blockers:valid?pf.blockers.filter(x=>typeof x==='string'&&/^[A-Z_]{1,48}$/.test(x)).slice(0,20):[],
  trading_paused:pause,sdk_real_trading_enabled:typeof settings?.sdk_real_trading_enabled==='boolean'?settings.sdk_real_trading_enabled:null,
  market:scope?{market_id:scope,active_sim_catalog_match:listed?.venue==='sim'&&Array.isArray(listed?.rows)?Boolean(listing):null,provider_sim_tradeable:tradeable}:null,
  account_pause_applied_by_native_preflight:false,provider_write_authorization_verified:false,execution_authorized:false};
}
