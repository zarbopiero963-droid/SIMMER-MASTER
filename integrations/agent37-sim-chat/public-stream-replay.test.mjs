import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,writeFile,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {setTimeout as delay} from 'node:timers/promises';
import {emptyDoc,acceptMarket,collect,streamRead,maxSameTimestampObservations} from './public-stream.mjs';

const cfg={tokens:['11','12'],game_ids:[]};
const ts=1770000000000;
const snap=(t=ts,size='1',id='11')=>({event_type:'book',asset_id:id,timestamp:String(t),
 bids:[{price:'0.5000',size}],asks:[{price:'0.6',size:'15'}]});
const write=(size,px='0.5',asset_id='11',side='BUY')=>({asset_id,price:px,size,side});
const delta=(rows,t=ts)=>({event_type:'price_change',timestamp:t===null?null:String(t),price_changes:rows});

test('A then B then replay of normalized A in same millisecond does not rewind the book',()=>{
 const d=emptyDoc();
 acceptMarket(d,snap(),cfg,ts);
 acceptMarket(d,delta([write('02.5000')]),cfg,ts+1);
 acceptMarket(d,delta([write('3')]),cfg,ts+2);
 assert.equal(acceptMarket(d,delta([write('2.5','0.50000')]),cfg,ts+3),true);
 assert.equal(d.books['11'].bids['0.5'],'3');
 assert.equal(d.books['11'].synced,false);
 assert.equal(d.books['11'].tainted,'AMBIGUOUS_SAME_TIMESTAMP_REPLAY');
 assert.equal(d.channels.market.book_anomalies,1);
 assert.equal(d.history.length,3);
 assert.equal(acceptMarket(d,delta([write('4')],ts+1),cfg,ts+4),false);
 assert.equal(d.books['11'].bids['0.5'],'3');
});

test('independent tokens, independent levels and three distinct writes to a single level in same ms do not taint',()=>{
 const d=emptyDoc();
 acceptMarket(d,[snap(),snap(ts,'15','12')],cfg,ts);
 acceptMarket(d,delta([write('7'),write('8','0.51'),write('7','0.5','12')]),cfg,ts+1);
 acceptMarket(d,delta([write('7')]),cfg,ts+2);
 acceptMarket(d,delta([write('9'),write('6')]),cfg,ts+3);
 assert.equal(d.books['11'].bids['0.5'],'6');
 assert.equal(d.books['11'].bids['0.51'],'8');
 assert.equal(d.books['12'].bids['0.5'],'7');
 assert.equal(d.channels.market.book_anomalies,0);
 assert.equal(d.history.filter(x=>x.type==='book_change').length,3);
});

test('replayed conflicting equal-ms book cannot undo a delta; newer full book or post-reconnect full book resynchronizes',()=>{
 const d=emptyDoc();
 acceptMarket(d,snap(),cfg,ts);
 acceptMarket(d,delta([write('3')]),cfg,ts+1);
 assert.equal(acceptMarket(d,snap(),cfg,ts+2),true);
 assert.equal(d.books['11'].tainted,'AMBIGUOUS_SAME_TIMESTAMP_SNAPSHOT');
 assert.equal(d.books['11'].bids['0.5'],'3');
 acceptMarket(d,snap(ts,'1'),cfg,ts+3);
 assert.equal(d.books['11'].synced,false);
 acceptMarket(d,snap(ts+1,'4'),cfg,ts+4);
 assert.equal(d.books['11'].synced,true);
 assert.equal(d.books['11'].bids['0.5'],'4');
 d.channels.market.revision++;
 acceptMarket(d,snap(ts,'9'),cfg,ts+5);
 assert.equal(d.books['11'].bids['0.5'],'4');
 acceptMarket(d,snap(ts+1,'5'),cfg,ts+6);
 assert.equal(d.books['11'].revision,d.channels.market.revision);
 assert.equal(d.books['11'].bids['0.5'],'5');
});

test('after observing a higher timestamp no-op, older deltas are ignored and missing timestamp taints scoped books only',()=>{
 const d=emptyDoc();
 acceptMarket(d,[snap(),snap(ts,'8','12')],cfg,ts);
 acceptMarket(d,delta([write('1')],ts+1),cfg,ts+1);
 acceptMarket(d,delta([write('6')],ts),cfg,ts+2);
 assert.equal(d.books['11'].bids['0.5'],'1');
 acceptMarket(d,delta([write('6','0.5','999')],null),cfg,ts+3);
 assert.equal(d.channels.market.book_anomalies,0);
 assert.equal(acceptMarket(d,delta([write('6')],null),cfg,ts+4),true);
 assert.equal(d.books['11'].tainted,'INVALID_BOOK_DELTA');
 assert.equal(d.books['12'].synced,true);
 assert.equal(d.channels.market.invalid_frames,1);
});

test('replay state is bounded and not persisted in JSON, without forgetting old writes silently',()=>{
 const d=emptyDoc();
 acceptMarket(d,snap(),cfg,ts);
 for(let i=0;i<maxSameTimestampObservations-1;i++)
  assert.equal(acceptMarket(d,delta([write(String(i+2))]),cfg,ts+i+1),false);
 assert.equal(acceptMarket(d,delta([write('9999')]),cfg,ts+maxSameTimestampObservations),true);
 assert.equal(d.books['11'].tainted,'BOOK_REPLAY_WINDOW_EXHAUSTED');
 const saved=JSON.parse(JSON.stringify(d));
 assert.equal(Object.keys(saved.books['11']).includes('observations'),false);
 assert.equal(saved.books['11'].bids['0.5'],String(maxSameTimestampObservations));
});

test('exact book duplicate does not refresh stale book timestamp',()=>{
 const d=emptyDoc();
 acceptMarket(d,snap(),cfg,ts);
 acceptMarket(d,snap(),cfg,ts+20000);
 assert.equal(d.books['11'].received_ms,ts);
 assert.equal(d.history.length,1);
});

test('collector immediately marks cache unsafe after replay and only fresh full snapshot on new subscription recovers',async(t)=>{
 const dir=await mkdtemp(path.join(tmpdir(),'stream-replay-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 await writeFile(path.join(dir,'config.json'),JSON.stringify({tokens:['11'],game_ids:[]}),{mode:0o600});
 const sockets=[];
 class Fake extends EventTarget{
  constructor(){super();sockets.push(this);}
  send(){}
  close(){}
  event(type,data){this.dispatchEvent(Object.assign(new Event(type),{data}));}
 }
 const close=await collect(dir,{getWebSocket:()=>Fake,now:()=>ts+10});
 t.after(close);
 try{
  sockets[0].event('open');
  for(const payload of [snap(),delta([write('2')]),delta([write('3')]),delta([write('2')])])
   sockets[0].event('message',JSON.stringify(payload));
  let cached;
  const waitUntil=async(fn,tries=80)=>{for(let i=0;i<tries;i++){if(await fn())return true;await delay(60);}return false;};
  assert.ok(await waitUntil(async()=>{
   cached=await streamRead('snapshot',{token_id:'11'},dir,()=>ts+10);
   return cached.book_taint_reason==='AMBIGUOUS_SAME_TIMESTAMP_REPLAY';
  }));
  assert.equal(cached.fresh,false);
  assert.equal(cached.book_synchronized,false);
  assert.equal(Object.hasOwn(cached,'book'),false);
  assert.ok(await waitUntil(()=>sockets.length===2));
  sockets[1].event('open');
  sockets[1].event('message',JSON.stringify(delta([write('6')],ts+1)));
  const stale=await streamRead('snapshot',{token_id:'11'},dir,()=>ts+10);
  assert.equal(stale.fresh,false);
  sockets[1].event('message',JSON.stringify(snap(ts+1,'7')));
  assert.ok(await waitUntil(async()=>{
   cached=await streamRead('snapshot',{token_id:'11'},dir,()=>ts+10);
   return cached.fresh;
  }));
  assert.equal(cached.book_taint_reason,null);
  assert.equal(cached.book.bids[0].size,'7');
  assert.equal((await streamRead('status',{},dir,()=>ts+10)).channels.market.connections,2);
 }finally{await close();}
});

test('restart retains accepted no-op timestamp, rejects older initial snapshot and accepts same-time full truth',async(t)=>{
 const dir=await mkdtemp(path.join(tmpdir(),'stream-watermark-'));t.after(()=>rm(dir,{recursive:true,force:true}));
 await writeFile(path.join(dir,'config.json'),JSON.stringify({tokens:['11'],game_ids:[]}),{mode:0o600});
 const sockets=[];
 class Fake extends EventTarget{
  constructor(){super();sockets.push(this);}
  send(){}
  close(){}
  event(type,data){this.dispatchEvent(Object.assign(new Event(type),{data}));}
 }
 const first=await collect(dir,{getWebSocket:()=>Fake,now:()=>ts+10});t.after(first);
 sockets[0].event('open');
 sockets[0].event('message',JSON.stringify(snap(ts,'1')));
 sockets[0].event('message',JSON.stringify(delta([write('1')],ts+5)));
 await first();
 const checkpoint=JSON.parse(await readFile(path.join(dir,'checkpoint.json'),'utf8'));
 assert.equal(checkpoint.books['11'].source_ms,ts);
 assert.deepEqual(checkpoint.book_watermarks,{'11':ts+5});
 const second=await collect(dir,{getWebSocket:()=>Fake,now:()=>ts+10});t.after(second);
 try{
  sockets[1].event('open');
  sockets[1].event('message',JSON.stringify(snap(ts+4,'4')));
  await delay(3100); // checkpoint after the stale initial full frame
  const rejected=await streamRead('snapshot',{token_id:'11'},dir,()=>ts+10);
  assert.equal(rejected.found,false);assert.equal(rejected.fresh,false);
  sockets[1].event('message',JSON.stringify(snap(ts+5,'5')));
  await delay(3100); // checkpoint after authoritative frame at the watermark
  const accepted=await streamRead('snapshot',{token_id:'11'},dir,()=>ts+10);
  assert.equal(accepted.fresh,true);assert.equal(accepted.book.bids[0].size,'5');
 }finally{await second();}
});
