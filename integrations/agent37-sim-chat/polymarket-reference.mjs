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
 return {gamma_market_id:m.id,condition_id:m.conditionId.toLowerCase(),slug:m.slug,question:bounded(m.question,300),
  type:bounded(m.sportsMarketType,64),line:typeof m.line==='number'&&Number.isFinite(m.line)?m.line:null,
  outcomes,indicative_prices:prices,accepting_orders:boolean(m.acceptingOrders),closed:boolean(m.closed)};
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
