import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { fileURLToPath,pathToFileURL } from 'node:url';
import { ReadFailure,statusFailure,transportFailure } from './read-resilience.mjs';
const dir=path.dirname(fileURLToPath(import.meta.url));
const root=path.join(os.homedir(),'simmer-official-mcp.ZHPA1p','node_modules','simmer-mcp');

const publicRoutes=Object.freeze({
 simmer_browse_markets:'/api/markets',simmer_get_leaderboard:'/api/leaderboard/all',
});
const publicLegs=['sdk_agents','native_agents','polymarket','kalshi'];
const boundText=(x,max=200)=>typeof x==='string'?x.slice(0,max):undefined;
const finite=x=>typeof x==='number'&&Number.isFinite(x)?x:undefined;
const numberField=x=>finite(x)??(typeof x==='string'&&x.length<=96&&/^-?[0-9]+(?:\.[0-9]+)?$/.test(x)?x:undefined);
const queryText=x=>typeof x==='string'&&x.length>=1&&x.length<=150&&!/[\x00-\x1f]/.test(x);

function verifyPublic(name,args) {
 const k=Object.keys(args);
 const max=name==='simmer_browse_markets'?200:50;
 if(args.limit!==undefined&&(!Number.isSafeInteger(args.limit)||args.limit<1||args.limit>max))throw Error('Invalid public limit');
 if(name==='simmer_get_leaderboard') {
  if(k.some(x=>x!=='limit'))throw Error('Invalid leaderboard request');
 } else if(k.some(x=>!['q','tags','status','min_volume','limit','local_offset','fixture'].includes(x))||
   (args.q!==undefined&&!queryText(args.q))||(args.tags!==undefined&&!queryText(args.tags))||
   (args.status!==undefined&&!['active','resolved','trending','new','ending'].includes(args.status))||
   (args.min_volume!==undefined&&!(finite(args.min_volume)>=0)))throw Error('Invalid public market request');
 if(name==='simmer_browse_markets') {
  if(args.local_offset!==undefined&&(!Number.isSafeInteger(args.local_offset)||args.local_offset<0||args.local_offset>1000))throw Error('Invalid local offset');
  const f=args.fixture;
  if(f!==undefined&&(!f||Object.getPrototypeOf(f)!==Object.prototype||Object.keys(f).some(k=>!['home','away','date'].includes(k))||
   !queryText(f.home)||!queryText(f.away)||!tokens(f.home).length||!tokens(f.away).length||f.home.toLowerCase()===f.away.toLowerCase()||
   (f.date!==undefined&&(typeof f.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(f.date)||
    !Number.isFinite(Date.parse(f.date+'T00:00:00Z'))||new Date(f.date+'T00:00:00Z').toISOString().slice(0,10)!==f.date))))throw Error('Invalid fixture filter');
 }
}

function publicLabel(value) {
 const label=boundText(value,100);
 if(!label||/0x[0-9a-f]{6,}|\b[1-9A-HJ-NP-Za-km-z]{32,64}\b/i.test(label))return undefined;
 return label;
}
function tokens(value) { return String(value??'').normalize('NFKD').toLowerCase().match(/[\p{L}\p{N}]+/gu)??[]; }
function startOn(row) {
 const value=row.event_start_time??row.event_start_at??row.kickoff_at;
 if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(value)||!Number.isFinite(Date.parse(value)))return undefined;
 return value;
}
function italianDate(value) {
 const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Rome',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(value));
 const obj=Object.fromEntries(parts.map(x=>[x.type,x.value]));return obj.year+'-'+obj.month+'-'+obj.day;
}
function projectPublic(name,text,max,query,offset=0,fixture,providerLimit=max) {
 const data=JSON.parse(text);
 if(name==='simmer_browse_markets'){
  if(!Array.isArray(data.markets)||data.markets.length>1000)throw Error('Invalid public market page');
  const requested=tokens(query);
  const ids=new Set();
  let duplicates=0,unverifiedFixtureDates=0;
  const hits=data.markets.filter(x=>{
   if(!x||typeof x!=='object')throw Error('Invalid public market row');
   if(typeof x.id==='string'&&x.id){
    if(ids.has(x.id)){duplicates++;return false;}
    ids.add(x.id);
   }
   const words=new Set([...tokens(x.question),...tokens(x.event_name)]);
   if(!requested.every(word=>words.has(word)))return false;
   if(!fixture)return true;
   if(![...tokens(fixture.home),...tokens(fixture.away)].every(word=>words.has(word)))return false;
   if(/\b(champion(?:ship)?|(?:season|league) winner|finish (?:top|bottom))\b/i.test([x.event_name,x.question].join(' ')))return false;
   if(!fixture.date)return true;
   const start=startOn(x);
   if(!start){unverifiedFixtureDates++;return false;}
   return italianDate(start)===fixture.date;
  });
  const selected=hits.slice(offset,offset+max);
  return {kind:'native_public_markets',scope:'public_catalog_not_sim_eligibility',
   provider_requested_limit:providerLimit,provider_returned:data.markets.length,
   provider_limit_exceeded:data.markets.length>providerLimit,
   local_limit:max,returned_count:selected.length,duplicates_removed:duplicates,matched_returned:hits.length,
   local_offset:offset,next_local_offset:offset+max<hits.length?offset+max:null,
   output_truncated:offset+max<hits.length,unverified_fixture_dates:unverifiedFixtureDates,
   market_coverage:'provider_window_only',
   markets:selected.map(x=>({
   id:boundText(x.id,64),question:boundText(x.question,250),event_name:boundText(x.event_name,200),status:boundText(x.status,24),
   indicative_probability:finite(x.probability),event_start:startOn(x),resolves_at:boundText(x.resolves_at,48),
   volume_24h:finite(x.volume_24h),
  }))};
 }
 if(publicLegs.some(k=>!Array.isArray(data[k])||data[k].length>max))throw Error('Invalid leaderboard page');
 return {kind:'native_public_leaderboard',scope:'public_cross_venue_not_account_access',
  legs:Object.fromEntries(publicLegs.map(k=>[k,data[k].map((x,i)=>({rank:i+1,
   name:publicLabel(x.name??x.display_name),pnl:numberField(x.total_pnl),
   trades:numberField(x.total_trades??x.trades_count),win_rate:numberField(x.win_rate)}))]))};
}
export async function reference(name,args={},invoke) {
 const slug=args.slug;
 const isPublic=Object.hasOwn(publicRoutes,name);
 if(isPublic)verifyPublic(name,args);
 if(!isPublic&&(!['list_skills','get_skill_docs'].includes(name)||Object.keys(args).some(k=>k!=='slug')||
    (name==='list_skills'&&Object.keys(args).length)||
    (name==='get_skill_docs'&&(typeof slug!=='string'||!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(slug)))))throw Error('Invalid reference request');
 const localLimit=args.limit??5;
 const {local_offset=0,fixture,...upstream}=args;
 const wire=isPublic?{...upstream,limit:name==='simmer_browse_markets'&&local_offset
   ?Math.min(200,localLimit+local_offset):localLimit}:args;
 if(name==='simmer_browse_markets'&&fixture&&!wire.q)wire.q=fixture.home;
 const out=await (invoke??native)(name,wire);
 if(out.isError&&isPublic){const status=out._meta?.status_code;
  if(Number.isInteger(status)&&status>=400&&status<=599)throw statusFailure(status);
  throw new ReadFailure('READ_UNAVAILABLE');
 }
 if(out.isError||out.content?.length!==1||out.content[0]?.type!=='text'||
    typeof out.content[0].text!=='string'||out.content[0].text.length>250000)throw Error('Reference unavailable');
 const text=out.content[0].text;
 if(isPublic)return projectPublic(name,text,localLimit,wire.q,local_offset,fixture,wire.limit);
 if(name==='get_skill_docs')return {kind:'native_reference_untrusted_text',slug,
   document:text.slice(0,12000),truncated:text.length>12000};
 const list=JSON.parse(text);
 if(!Array.isArray(list)||list.length>100)throw Error('Invalid skill list');
 return {kind:'native_reference',items:list.map(x=>({slug:x.slug,name:x.name,
    description:typeof x.description==='string'?x.description.slice(0,250):undefined,version:x.version,tier:x.tier}))};
}

async function native(name,args) {
 const manifest=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
 if(manifest.name!=='simmer-mcp'||manifest.version!=='3.5.13'||
    manifest.bin?.['simmer-mcp']!=='./dist/mcp-server.js')throw Error('Package mismatch');
 const req=createRequire(path.join(root,'package.json'));
 const {Client}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/index.js')));
 const {StdioClientTransport}=await import(pathToFileURL(req.resolve('@modelcontextprotocol/sdk/client/stdio.js')));
 const permit=JSON.stringify(publicRoutes[name]??null);
 const moduleUrl=JSON.stringify(pathToFileURL(path.join(dir,'read-resilience.mjs')).href);
 const code=`import { readonlyFetch } from ${moduleUrl}; const get=globalThis.fetch; globalThis.fetch=(input,init={})=>{
   const url=new URL(input);
   if(${permit}===null||url.origin!=="https://api.simmer.markets"||url.username||url.password||
      url.pathname!==${permit}||(init.method??"GET")!=="GET"||init.body!=null||
      new Headers(init.headers).has("authorization"))throw Error("Reference network denied");
   return readonlyFetch(get,input,{...init,redirect:"error"});
 };`;
 const guard='data:text/javascript,'+encodeURIComponent(code);
 const transport=new StdioClientTransport({command:process.execPath,
  args:['--import',guard,path.join(root,'dist','mcp-server.js')],
  cwd:dir,env:{PATH:'/usr/bin:/bin',HOME:dir,SIMMER_API_KEY:'',SIMMER_MCP_ALLOW_LIVE:'false'},stderr:'ignore'});
 const client=new Client({name:'simmer-chat-reference',version:'1.0.0'});
 try{
  await client.connect(transport,{timeout:5000});
  return await client.callTool({name,arguments:args},undefined,{timeout:publicRoutes[name]?24000:5000});
 }catch(e){throw transportFailure(e);}finally{await client.close();}
}
