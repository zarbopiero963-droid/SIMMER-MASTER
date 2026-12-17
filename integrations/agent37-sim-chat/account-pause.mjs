import {run} from './extended.mjs';
import {ReadFailure} from './read-resilience.mjs';
const endpoint='https://api.simmer.markets/api/sdk/user/settings';

export async function transportPauseOnly(key,fetcher){
 const r=await fetcher(endpoint,{method:'PATCH',redirect:'error',
  headers:{Authorization:'Bearer '+key,'Content-Type':'application/json',Accept:'application/json'},
  body:JSON.stringify({trading_paused:true}),signal:AbortSignal.timeout(10000)});
 return r.status;
}
// Fail closed (PR #96): a caller that omits previewOnly never reaches the setter.
export async function accountPause(args={},get,setPause,previewOnly=true){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).length!==2||
    typeof args.trading_paused!=='boolean'||typeof args.expected_trading_paused!=='boolean')
  throw new ReadFailure('INVALID_ARGUMENTS');
 const observed=await get();
 if(typeof observed?.trading_paused!=='boolean')throw new ReadFailure('READ_INVALID_RESPONSE');
 const before=observed.trading_paused;
 const result={kind:'account_global_pause',before,after:before,requested:args.trading_paused,
  sdk_real_trading_enabled:typeof observed.sdk_real_trading_enabled==='boolean'?observed.sdk_real_trading_enabled:null,
  patch_attempted:false,provider_http_status:null,execution_authorized:false};
 if(before!==args.expected_trading_paused)return {...result,outcome:'STALE_EXPECTATION'};
 // Published provider contract has not demonstrated SIM-only resumption.
 if(!args.trading_paused)return {...result,outcome:'RESUME_ISOLATION_UNVERIFIED'};
 if(before)return {...result,outcome:'ALREADY_PAUSED'};
 if(previewOnly)return {...result,outcome:'OPERATOR_APPROVAL_REQUIRED'};
 // Only the safer direction is mapped. No arbitrary payload, retry, or fallback.
 try{
  result.patch_attempted=true;
  const status=await setPause();
  if(Number.isSafeInteger(status))result.provider_http_status=status;
  if([400,401,403,404,405,422,429].includes(status))return {...result,after:null,outcome:'PROVIDER_REJECTED'};
  if(!(status>=200&&status<300))return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
  const verified=await get();
  if(verified?.trading_paused!==true)return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
  return {...result,after:true,outcome:'PAUSED_CONFIRMED'};
 }catch{
  return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
 }
}

// Public bridge entry point: never constructs the mutation transport.
export async function planAccountPause(args){
 return accountPause(args,()=>run('status'),async()=>{throw new Error('UNREACHABLE');},true);
}
