import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { call } from './universal.mjs';
import { discoverBridgeProfiles } from './bridge-profiles.mjs';

const script=fileURLToPath(new URL('./universal.mjs',import.meta.url));
function cli(...args){
  const child=spawnSync(process.execPath,[script,...args],{encoding:'utf8',env:{},timeout:5000});
  assert.equal(child.error,undefined);
  return {status:child.status,payload:JSON.parse(child.status===0?child.stdout:child.stderr)};
}

test('discovery has no default, persistence or implied entitlement',()=>{
  const p=discoverBridgeProfiles();
  assert.equal(p.default_mode,null);
  assert.equal(p.selection,'EXPLICIT_PER_CALL');
  assert.equal(p.automatic_fallback,false);
  assert.equal(p.persistent_selection,false);
  assert.deepEqual(p.profiles.map(x=>x.mode),['SIM','LIVE']);
  assert.ok(p.profiles.every(x=>x.provider_write_available===false&&x.provider_entitlements==='NOT_ATTESTED_BY_BRIDGE'));
});

test('one invocation never affects any later selection',()=>{
  assert.equal(discoverBridgeProfiles({mode:'LIVE'}).profiles[0].bridge_dispatch,'DISABLED');
  assert.equal(discoverBridgeProfiles({mode:'SIM'}).profiles[0].bridge_dispatch,'EXISTING_SIM_ALLOWLIST');
  assert.equal(discoverBridgeProfiles().profiles.length,2);
  assert.throws(()=>discoverBridgeProfiles({mode:null}),{code:'EXPLICIT_MODE_REQUIRED'});
  assert.throws(()=>discoverBridgeProfiles({mode:'sim'}),{code:'EXPLICIT_MODE_REQUIRED'});
  assert.throws(()=>discoverBridgeProfiles({mode:'SIM',fallback:'LIVE'}),{code:'INVALID_ARGUMENTS'});
});

test('dispatch rejects LIVE and never falls back from SIM errors',async()=>{
  let n=0;
  const fail=()=>{n++;throw new Error('test failure');};
  await assert.rejects(call({mode:'LIVE',id:'local:plan',args:{}},fail),{code:'LIVE_DISABLED'});
  await assert.rejects(call({id:'mcp:get_portfolio'},fail),{code:'EXPLICIT_MODE_REQUIRED'});
  assert.equal(n,0);
  await assert.rejects(call({mode:'SIM',id:'mcp:get_portfolio'},fail),{code:'OPERATION_FAILED'});
  assert.equal(n,1);
});

test('real CLI discovers profiles and rejects disabled or absent mode before transport',()=>{
  const all=cli('profiles');
  assert.equal(all.status,0);
  assert.equal(all.payload.profiles.length,2);
  const live=cli('profiles','{"mode":"LIVE"}');
  assert.equal(live.status,0);
  assert.equal(live.payload.profiles[0].bridge_dispatch,'DISABLED');
  const denied=cli('call','{"mode":"LIVE","id":"mcp:get_portfolio"}');
  assert.equal(denied.status,2);
  assert.equal(denied.payload.error,'LIVE_DISABLED');
  const implicit=cli('call','{"id":"mcp:get_portfolio"}');
  assert.equal(implicit.status,2);
  assert.equal(implicit.payload.error,'EXPLICIT_MODE_REQUIRED');
});

test('real CLI only previews an existing SIM plan with no order sent',()=>{
  const plan=cli('call',JSON.stringify({mode:'SIM',id:'local:plan',args:{
    market_id:'11111111-1111-1111-1111-111111111111',action:'buy',side:'yes',quantity:'1.01',
  }}));
  assert.equal(plan.status,0);
  assert.equal(plan.payload.execution,'blocked');
  assert.equal(plan.payload.order_id,null);
});
