import {ReadFailure,readonlyFetch,statusFailure} from './read-resilience.mjs';
const origin='https://gamma-api.polymarket.com';
const slugOK=x=>typeof x==='string'&&x.length<=160&&/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(x);
const idOK=x=>typeof x==='string'&&/^[1-9][0-9]{0,15}$/.test(x);
const bounded=(x,n)=>typeof x==='string'?x.slice(0,n):null;
const boolean=x=>typeof x==='boolean'?x:null;
function array(x,max){
 if(typeof x==='string'&&x.length<=5000){try{x=JSON.parse(x);}catch{return null;}}
 return Array.isArray(x)&&x.length<=max?x:null;
}
export async function eventLookup(args={},fetcher=globalThis.fetch){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).some(k=>!['slug','event_id','limit','offset'].includes(k))||
    Object.hasOwn(args,'slug')===Object.hasOwn(args,'event_id'))throw Error('Select exactly one event identifier');
 const {slug,event_id,offset=0,limit=20}=args;
 if((slug!==undefined?!slugOK(slug):!idOK(event_id))||
    !Number.isSafeInteger(limit)||limit<1||limit>100||!Number.isSafeInteger(offset)||offset<0)throw Error('Invalid event lookup');
 const event=await loadEvent({slug,event_id},fetcher);
 const count=event.markets.length;
 return {...event,next_offset:offset+limit<count?offset+limit:null,markets:event.markets.slice(offset,offset+limit)};
}

export async function loadEvent({slug,event_id},fetcher=globalThis.fetch){
 if((slug===undefined)===(event_id===undefined)||(slug!==undefined?!slugOK(slug):!idOK(event_id)))
  throw new ReadFailure('INVALID_ARGUMENTS');
 const target=new URL(slug!==undefined?'/events/slug/'+slug:'/events/'+event_id,origin);
 const j=await gammaGet(target,fetcher);
 if(!idOK(j?.id)||!slugOK(j?.slug)||!Array.isArray(j?.markets)||j.markets.length>1000||
    (slug!==undefined?j.slug!==slug:j.id!==event_id))throw new ReadFailure('READ_INVALID_RESPONSE');
 const ids=new Set();
 const accepted=[];
 for(const m of j.markets){
  const market=marketRow(m);
  if(ids.has(market.condition_id))continue;
  ids.add(market.condition_id);
  accepted.push(market);
 }
 return {kind:'public_polymarket_event',scope:'public_reference_not_simmer_eligibility',event_id:j.id,slug:j.slug,
  title:bounded(j.title,200),start_time:bounded(j.startTime,48),active:boolean(j.active),closed:boolean(j.closed),
  market_count:accepted.length,child_events_included:false,executable_quotes:false,markets:accepted};
}

async function gammaGet(target,fetcher){
 const r=await readonlyFetch(fetcher,target,{method:'GET',redirect:'error',headers:{Accept:'application/json'},signal:AbortSignal.timeout(10000)});
 if(r.status!==200)throw statusFailure(r.status);
 if(!r.body)throw new ReadFailure('READ_INVALID_RESPONSE');
 const chunks=[];let size=0;
 for await(const b of r.body){size+=b.length;if(size>4000000)throw new ReadFailure('READ_INVALID_RESPONSE');chunks.push(b);}
 try{return JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{throw new ReadFailure('READ_INVALID_RESPONSE');}
}
function marketRow(m){
 if(!idOK(m?.id)||!slugOK(m?.slug)||typeof m?.conditionId!=='string'||!/^0x[0-9a-f]{64}$/i.test(m.conditionId))
  throw new ReadFailure('READ_INVALID_RESPONSE');
 const outcomes=array(m.outcomes,40)?.map(x=>bounded(x,80))??null;
 let prices=array(m.outcomePrices,40)?.map(x=>typeof x==='string'&&/^(0(?:\.[0-9]+)?|1(?:\.0+)?)$/.test(x)&&x.length<=40?x:null)??null;
 if(outcomes?.length!==prices?.length)prices=null;
 const ids=array(m.clobTokenIds,40);
 const outcome_tokens=ids&&outcomes&&ids.length===outcomes.length&&new Set(ids).size===ids.length&&
  ids.every(x=>typeof x==='string'&&/^[1-9][0-9]{0,77}$/.test(x)&&BigInt(x)<2n**256n)&&outcomes.every(x=>typeof x==='string')?
  outcomes.map((outcome,i)=>({outcome,token_id:ids[i]})):null;
 return {gamma_market_id:m.id,condition_id:m.conditionId.toLowerCase(),slug:m.slug,question:bounded(m.question,300),
  type:bounded(m.sportsMarketType,64),line:typeof m.line==='number'&&Number.isFinite(m.line)?m.line:null,
  outcomes,outcome_tokens,indicative_prices:prices,accepting_orders:boolean(m.acceptingOrders),closed:boolean(m.closed)};
}
export async function marketLookup(args={},check,fetcher=globalThis.fetch){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).length!==1||
    (!Object.hasOwn(args,'slug')&&!Object.hasOwn(args,'gamma_market_id')))
  throw new ReadFailure('INVALID_ARGUMENTS');
 const bySlug=Object.hasOwn(args,'slug');
 const identifier=bySlug?args.slug:args.gamma_market_id;
 if(!(bySlug?slugOK(identifier):idOK(identifier)))throw new ReadFailure('INVALID_ARGUMENTS');
 const target=new URL((bySlug?'/markets/slug/':'/markets/')+identifier,origin);
 const market=marketRow(await gammaGet(target,fetcher));
 if((bySlug?market.slug:market.gamma_market_id)!==identifier)throw new ReadFailure('READ_INVALID_RESPONSE');
 let registry;
 try{
  const result=await check({condition_id:market.condition_id});
  registry={status:result.exists?'PRESENT':'ABSENT',exists:result.exists,simmer_market_id:result.market_id};
 }catch(e){
  registry={status:'UNVERIFIED',exists:null,simmer_market_id:null,
   error:e instanceof ReadFailure?e.code:'OPERATION_FAILED',
   http_status:e instanceof ReadFailure?e.httpStatus??null:null};
 }
 return {kind:'polymarket_simmer_market_lookup',market,registry,sim_tradeable:null,executable_quotes:false,import_performed:false};
}

const teamName=x=>typeof x==='string'&&x.length>=2&&x.length<=64&&/^[\p{L}\p{M}\p{N} .,'’&-]+$/u.test(x)&&/[\p{L}\p{N}]/u.test(x);
const tokens=x=>x.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const contains=(side,name)=>(' '+tokens(side)+' ').includes(' '+tokens(name)+' ');

export async function searchFixtures(args={},fetcher=globalThis.fetch){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).some(k=>!['home','away','date','timezone','page','limit'].includes(k)))
  throw new ReadFailure('INVALID_ARGUMENTS');
 const {home,away,date,timezone='Europe/Rome',page=1,limit=20}=args;
 if(!teamName(home)||!teamName(away)||tokens(home)===tokens(away)||typeof date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(date)||
    !Number.isFinite(Date.parse(date))||new Date(date).toISOString().slice(0,10)!==date||
    typeof timezone!=='string'||timezone.length>64||!Number.isSafeInteger(page)||page<1||!Number.isSafeInteger(limit)||limit<1||limit>50)
  throw new ReadFailure('INVALID_ARGUMENTS');
 let day;try{day=new Intl.DateTimeFormat('en-CA',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'});}
 catch{throw new ReadFailure('INVALID_ARGUMENTS');}
 const target=new URL('/public-search',origin);
 target.search=new URLSearchParams({q:home.trim()+' '+away.trim(),page,limit_per_type:limit,search_profiles:false,search_tags:false});
 const result=await gammaGet(target,fetcher);
 const rows=result?.events===null?[]:result?.events;
 if(!Array.isArray(rows)||rows.length>300||typeof result?.pagination?.hasMore!=='boolean')
  throw new ReadFailure('READ_INVALID_RESPONSE');
 const byId=new Map();
 let kickoff_unknown=0;
 for(const e of rows){
  if(typeof e?.title!=='string'||e.title.length>500||!idOK(e.id)||!slugOK(e.slug))
   throw new ReadFailure('READ_INVALID_RESPONSE');
  const sides=e.title.split(/\s+(?:vs\.?|v\.?|versus|at|[-–—])\s+/iu);
  if(sides.length!==2||!((contains(sides[0],home)&&contains(sides[1],away))||
    (contains(sides[1],home)&&contains(sides[0],away))))continue;
  const kickoff=e.startTime;
  if(typeof kickoff!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(kickoff)||!Number.isFinite(Date.parse(kickoff))){
    kickoff_unknown++;continue;
  }
  const parts=Object.fromEntries(day.formatToParts(new Date(kickoff)).map(x=>[x.type,x.value]));
  if(parts.year+'-'+parts.month+'-'+parts.day!==date)continue;
  byId.set(e.id,{event_id:e.id,slug:e.slug,title:e.title,start_time:kickoff});
 }
 return {kind:'public_polymarket_fixture_search',scope:'matched_returned_search_page',date,timezone,
  page,next_page:result.pagination.hasMore?page+1:null,provider_returned:rows.length,kickoff_unknown,
  matches:[...byId.values()],related_groups_enumerated:false,sim_availability_verified:false};
}
