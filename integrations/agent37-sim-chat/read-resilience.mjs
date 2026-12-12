import {setTimeout as delay} from 'node:timers/promises';

const gateway=new Set([502,503,504]);
const network=new Set(['EAI_AGAIN','ECONNRESET','ETIMEDOUT','UND_ERR_CONNECT_TIMEOUT','UND_ERR_SOCKET']);
export class ReadFailure extends Error {
 constructor(code,httpStatus){super(code);this.code=code;this.httpStatus=httpStatus;}
}
export function statusFailure(status){
 const code=gateway.has(status)?'READ_UPSTREAM_UNAVAILABLE':status===429?'READ_RATE_LIMITED':
  status===401||status===403?'READ_ACCESS_DENIED':'READ_HTTP_ERROR';
 return new ReadFailure(code,Number.isInteger(status)&&status>=400&&status<=599?status:undefined);
}
export function transportFailure(error,signal){
 if(signal?.aborted||error?.name==='AbortError'||error?.name==='TimeoutError'||error?.code===-32001)
  return new ReadFailure('READ_TIMEOUT');
 if(network.has(error?.cause?.code??error?.code))return new ReadFailure('READ_NETWORK_UNAVAILABLE');
 return new ReadFailure('READ_TRANSPORT_ERROR');
}
function backoff(response){
 const raw=response.headers?.get('retry-after');
 if(raw==null)return 250;
 if(!/^\d+$/.test(raw))return null;
 const n=Number(raw);
 return Number.isSafeInteger(n)&&n<=1?Math.max(250,n*1000):null;
}
export async function readonlyFetch(fetcher,input,init={},sleep=delay){
 if((init.method??'GET')!=='GET'||init.body!=null)throw new ReadFailure('READ_METHOD_DENIED');
 for(let i=0;i<2;i++){
  const signal=init.signal;
  if(signal?.aborted)throw new ReadFailure('READ_TIMEOUT');
  let res, wait;
  try { res=await fetcher(input,init); }
  catch(e){
   const failure=transportFailure(e,signal);
   if(i!==0||failure.code!=='READ_NETWORK_UNAVAILABLE')throw failure;
   wait=250;
  }
  if(res){
   if(i!==0||!gateway.has(res.status)||signal?.aborted)return res;
   wait=backoff(res);
   if(wait===null)return res;
   try{void res.body?.cancel().catch(()=>{});}catch{}
  }
  try{await sleep(wait,undefined,{signal});}catch(e){throw transportFailure(e,signal);}
 }
 throw new ReadFailure('READ_TRANSPORT_ERROR');
}
