import {setTimeout as delay} from 'node:timers/promises';
import {loadEvent} from './polymarket-reference.mjs';
import {ReadFailure} from './read-resilience.mjs';

// Documented Free ceiling, not the account's current remaining quota.
export const freeDailyLimit = 10;
const condition = /^0x[0-9a-f]{64}$/i;
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export async function prepareImport(args, check, {fetcher, wait=()=>delay(3050)}={}) {
 if (!args || Object.getPrototypeOf(args)!==Object.prototype ||
      Object.keys(args).some(k=>!['event_slug','event_id','condition_ids','reported_remaining'].includes(k)) ||
      Object.hasOwn(args,'event_slug')===Object.hasOwn(args,'event_id') ||
      !Array.isArray(args.condition_ids) || !args.condition_ids.length ||
      args.condition_ids.length>freeDailyLimit ||
      args.condition_ids.some(id=>typeof id!=='string'||!condition.test(id)) ||
      (Object.hasOwn(args,'reported_remaining') && (!Number.isSafeInteger(args.reported_remaining) ||
       args.reported_remaining<0 || args.reported_remaining>freeDailyLimit)))
  throw new ReadFailure('INVALID_ARGUMENTS');

 const event=await loadEvent(Object.hasOwn(args,'event_slug')?{slug:args.event_slug}:{event_id:args.event_id},fetcher);
 const selected=[...new Set(args.condition_ids.map(id=>id.toLowerCase()))];
 const markets=new Map(event.markets.map(m=>[m.condition_id,m]));
 const rows=[];
 let attempted=0,stopped=null;
 for(const id of selected){
  const m=markets.get(id);
  const row={condition_id:id,gamma_market_id:m?.gamma_market_id??null,question:m?.question??null,
   simmer_market_id:null,exists:null,status:'NOT_IN_EVENT',demo_verified:false};
  rows.push(row);
  if(!m)continue;
  if(stopped){row.status='NOT_CHECKED';row.reason=stopped;continue;}
  if(attempted++)await wait();
  try{
   const r=await check({condition_id:id});
   if(typeof r?.exists!=='boolean'||(r.exists&&(typeof r.market_id!=='string'||!uuid.test(r.market_id))))
    throw new ReadFailure('READ_INVALID_RESPONSE');
   row.exists=r.exists;
   row.simmer_market_id=r.exists?r.market_id:null;
   row.status=r.exists?'ALREADY_PRESENT':(m.closed===true?'PUBLIC_MARKET_CLOSED':'ABSENT_CANDIDATE');
  }catch(e){
   row.status='UNVERIFIED';
   row.error=e instanceof ReadFailure?e.code:'OPERATION_FAILED';
   row.http_status=e instanceof ReadFailure?e.httpStatus??null:null;
   if(['READ_RATE_LIMITED','READ_ACCESS_DENIED'].includes(row.error))stopped=row.error;
  }
 }
 const candidates=rows.filter(r=>r.status==='ABSENT_CANDIDATE').map(r=>r.condition_id);
 const reported=args.reported_remaining??null;
 return {
  kind:'simmer_import_plan',mode:'SIM',event:{id:event.event_id,slug:event.slug,title:event.title},
  rows,duplicate_inputs_removed:args.condition_ids.length-selected.length,registry_checks:attempted,
  quota:{documented_daily_free_limit:freeDailyLimit,provider_remaining:null,reported_remaining:reported,
   state:reported===null?'UNVERIFIED':candidates.length>reported?'EXCEEDS_REPORTED_REMAINING':'WITHIN_REPORTED_REMAINING'},
  draft:candidates.length?{polymarket_url:'https://polymarket.com/event/'+event.slug,shared:false,market_ids:candidates}:null,
  individual_importability_verified:false,execution_authorized:false,import_performed:false,
 };
}
