/* Public Polymarket reads and the local stream cache. No credentials, no orders. */
import {eventLookup,marketLookup,searchFixtures} from './polymarket-reference.mjs';
import {streamRead,streamWatch} from './public-stream.mjs';
import {readContinuity} from './stream-supervisor.mjs';
import {ReadFailure} from './read-resilience.mjs';

const denied=new Set(['INVALID_ARGUMENTS','INVALID_STREAM_CONFIG','Select exactly one event identifier','Invalid event lookup']);
const stream=op=>args=>streamRead(op,args);
const commands=new Map([
 ['continuity',()=>readContinuity()],['event',args=>eventLookup(args)],['fixtures',args=>searchFixtures(args)],
 ['history',stream('history')],['market',args=>marketLookup(args)],['snapshot',stream('snapshot')],
 ['status',stream('status')],['watch',args=>streamWatch(args)],
]);
const streams=new Set(['continuity','history','snapshot','status','watch']);

const [name,raw='{}',...extra]=process.argv.slice(2);
try{
 if(name==='commands'&&process.argv.length===3)console.log(JSON.stringify([...commands.keys()]));
 else{
  let args;
  try{args=JSON.parse(raw);}catch{throw Error('INVALID_ARGUMENTS');}
  if(!commands.has(name)||extra.length||raw.length>4096||args===null||typeof args!=='object'||Array.isArray(args))throw Error('INVALID_ARGUMENTS');
  if(name==='continuity'&&Object.keys(args).length)throw Error('INVALID_ARGUMENTS');
  console.log(JSON.stringify(await commands.get(name)(args)));
 }
}catch(e){
 const error=denied.has(e?.message)?'INVALID_ARGUMENTS':e instanceof ReadFailure?e.code:streams.has(name)?'STREAM_NOT_READY':'OPERATION_FAILED';
 console.error(JSON.stringify({ok:false,error,http_status:e instanceof ReadFailure?e.httpStatus:undefined}));
 process.exitCode=2;
}
