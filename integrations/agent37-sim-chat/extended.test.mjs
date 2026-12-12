import test from 'node:test';
import assert from 'node:assert/strict';
import {run} from './extended.mjs';
const a='11111111-1111-1111-1111-111111111111';
const b='22222222-2222-2222-2222-222222222222';
const never=()=>assert.fail('provider call not allowed');
const parse=(u,opts)=>{assert.equal(u.origin,'https://api.simmer.markets');assert.equal(opts.method,'GET');assert.equal(opts.redirect,'error');return u.searchParams;};
test('plan preserves decimal and cannot dispatch',async()=>{
 const p=await run('plan',{market_id:a,side:'yes',action:'buy',quantity:'1.2300001'},never);
 assert.equal(p.intent.amount_sim,'1.2300001');assert.equal(p.execution,'blocked');assert.equal(p.order_id,null);
 await assert.rejects(run('plan',{market_id:a,side:'yes',action:'sell',quantity:1},never),/Invalid plan/);
});
test('write and live injection rejected before transport',async()=>{
 await assert.rejects(run('trade',{},never),/Invalid command/);
 await assert.rejects(run('catalog',{venue:'polymarket'},never),/Invalid command/);
 await assert.rejects(run('history',{agent_id:b},never),/Invalid command/);
});
test('catalog passes offset before limiting but does not claim coverage or a fill price',async()=>{
 const r=await run('catalog',{offset:2,limit:1,q:'football'},async(u,o)=>{
  const p=parse(u,o);assert.equal(p.get('venue'),'sim');assert.equal(p.get('offset'),'2');assert.equal(p.get('q'),'football');
  return Response.json({markets:[{id:a,current_probability:.3}],total:4,truncated:true,capped_at_limit:true});
 },'fixture-key');
 assert.equal(r.next_offset,3);assert.equal(r.capped,true);assert.equal(r.executable_quote,false);
});
test('history pins current agent and refuses a different owner or venue',async()=>{
 for(const [venue,id] of [['sim',a],['sim',b],['polymarket',a],['sim',undefined]]){
  let reads=0;
  const promise=run('history',{limit:1},async(u,o)=>{
   const p=parse(u,o);reads++;
   if(u.pathname.endsWith('/me'))return Response.json({agent_id:a});
   assert.equal(p.get('venue'),'sim');assert.equal(p.get('agent_id'),a);
   return Response.json({trades:[{id:b,venue,agent_id:id}]});
  },'fixture-key');
  if(venue==='sim'&&id===a)assert.equal((await promise).returned,1);
  else await assert.rejects(promise,/outside requested scope/);
  assert.equal(reads,2);
 }
});
test('rate limit and bad pause state do not cause retries or defaults',async()=>{
 let reads=0;
 await assert.rejects(run('status',{},async(u,o)=>{parse(u,o);reads++;return new Response('',{status:429});},'fixture-key'),{code:'READ_RATE_LIMITED',httpStatus:429});
 assert.equal(reads,1);
 await assert.rejects(run('status',{},async()=>Response.json({trading_paused:0}),'fixture-key'),/unavailable/);
});
