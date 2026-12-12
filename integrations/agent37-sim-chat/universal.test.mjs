import test from 'node:test';
import assert from 'node:assert/strict';
import { call, describe, localRows } from './universal.mjs';

const never = () => assert.fail('transport was invoked');

test('mode is explicit and LIVE cannot run any known operation', async () => {
  await assert.rejects(call({id:'mcp:get_portfolio'}, never), {code:'EXPLICIT_MODE_REQUIRED'});
  await assert.rejects(call({mode:'LIVE',id:'mcp:get_portfolio'}, never), {code:'LIVE_DISABLED'});
  await assert.rejects(call({mode:'LIVE',id:'rest:POST /api/sdk/trade'}, never), {code:'LIVE_DISABLED'});
});
test('discovery and arbitrary target selection are not execution grants', async () => {
  const write={id:'rest:POST /api/sdk/trade',surface:'rest',official:true};
  assert.equal(describe(write).bridge,'NOT_EXPOSED');
  await assert.rejects(call({mode:'SIM',id:write.id}, never),{code:'OPERATION_NOT_EXPOSED'});
  await assert.rejects(call({mode:'SIM',id:'https://remote.invalid'},never),{code:'OPERATION_NOT_EXPOSED'});
  await assert.rejects(call({mode:'SIM',id:'sdk:simmer_sdk.client.SimmerClient.trade'},never),{code:'OPERATION_NOT_EXPOSED'});
});
test('an allowed native read is dispatched once without any argument fallback', async () => {
  let calls=0;
  const r=await call({mode:'SIM',id:'mcp:get_portfolio'},(id,args)=>{
    ++calls;assert.equal(id,'mcp:get_portfolio');assert.deepEqual(args,{});
    return {venue:'sim',balance_sim:10000};
  });
  assert.equal(calls,1);assert.equal(r.balance_sim,10000);
  await assert.rejects(call({mode:'SIM',id:'mcp:get_portfolio',args:{venue:'polymarket'}},never),
    {code:'INVALID_ARGUMENTS'});
});
test('local plan requires the quantity and retains the no-order state', async () => {
  const id=localRows()[0].id;
  await assert.rejects(call({mode:'SIM',id,args:{}},never),{code:'INVALID_ARGUMENTS'});
  const p=await call({mode:'SIM',id,args:{market_id:'11111111-1111-1111-1111-111111111111',
    side:'yes',action:'buy',quantity:'1.01'}});
  assert.equal(p.execution,'blocked');assert.equal(p.order_id,null);
});
