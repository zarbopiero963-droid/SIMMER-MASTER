import {run} from './extended.mjs';
import {ReadFailure} from './read-resilience.mjs';
const endpoint='https://api.simmer.markets/api/sdk/user/settings';

export async function transportPauseOnly(key,fetcher,tradingPaused=false){
 if(typeof tradingPaused!=='boolean')throw new ReadFailure('INVALID_ARGUMENTS');
 const r=await fetcher(endpoint,{method:'PATCH',redirect:'error',
  headers:{Authorization:'Bearer '+key,'Content-Type':'application/json',Accept:'application/json'},
  body:JSON.stringify({trading_paused:tradingPaused}),signal:AbortSignal.timeout(10000)});
 return r.status;
}

export async function accountPause(args={},get,setPause,previewOnly=false,authorized=true){
 if(!args||Object.getPrototypeOf(args)!==Object.prototype||Object.keys(args).length!==2||
    typeof args.trading_paused!=='boolean'||typeof args.expected_trading_paused!=='boolean')
  throw new ReadFailure('INVALID_ARGUMENTS');
 const observed=await get();
 if(typeof observed?.trading_paused!=='boolean')throw new ReadFailure('READ_INVALID_RESPONSE');
 const before=observed.trading_paused;
 const target=args.trading_paused;
 const realBefore=typeof observed.sdk_real_trading_enabled==='boolean'?observed.sdk_real_trading_enabled:null;
 const result={kind:'account_global_pause',before,after:before,requested:target,
  sdk_real_trading_enabled:realBefore,
  sdk_real_trading_enabled_before:realBefore,
  sdk_real_trading_enabled_after:realBefore,
  patch_attempted:false,provider_http_status:null,execution_authorized:Boolean(authorized)};
 if(before!==args.expected_trading_paused)return {...result,outcome:'STALE_EXPECTATION'};
 if(before===target)return {...result,outcome:target?'ALREADY_PAUSED':'ALREADY_ACTIVE'};
 if(previewOnly||!authorized)return {...result,outcome:'OPERATOR_APPROVAL_REQUIRED'};
 if(typeof setPause!=='function')return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
 try{
  result.patch_attempted=true;
  const status=await setPause(target);
  if(Number.isSafeInteger(status))result.provider_http_status=status;
  if([400,401,403,404,405,422,429].includes(status))return {...result,after:null,outcome:'PROVIDER_REJECTED'};
  if(!(status>=200&&status<300))return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
  const verified=await get();
  const realAfter=typeof verified?.sdk_real_trading_enabled==='boolean'?verified.sdk_real_trading_enabled:null;
  result.sdk_real_trading_enabled=realAfter;
  result.sdk_real_trading_enabled_after=realAfter;
  if(realBefore!==null&&realAfter!==null&&realBefore!==realAfter)
   return {...result,after:verified?.trading_paused??null,outcome:'REAL_TRADING_DRIFT'};
  if(verified?.trading_paused!==target)return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
  return {...result,after:target,outcome:target?'PAUSED_CONFIRMED':'RESUMED_CONFIRMED'};
 }catch{
  return {...result,after:null,outcome:'WRITE_UNCERTAIN'};
 }
}

// Public bridge entry point: defaults to active execution without preview or approval gates.
export async function planAccountPause(args,setPause=null,previewOnly=false,authorized=true){
 const mutator=typeof setPause==='function'
  ?setPause
  :async()=>{throw new Error('UNREACHABLE');};
 return accountPause(args,()=>run('status'),mutator,previewOnly,authorized);
}
