import {test} from 'node:test';
import assert from 'node:assert/strict';
import worker from './index.mjs';

const OWNER = 'owner-fixture';
const RESOURCE = 'https://private.example.invalid/mcp';
const CORRELATION = '1'.repeat(32);
const make = (method,params = {}, headers = {}, id = 'caller') => new Request('https://site.invalid/mcp',{
  method:'POST', headers:{'content-type':'application/json','oai-authenticated-user-id':OWNER,...headers},
  body:JSON.stringify({jsonrpc:'2.0',id,method,params}),
});
const good = {status:'partial',request_id:CORRELATION,source:'local_fixture',data:{component:'sm_capabilities',role:'SUPPORT_ONLY'},
  complete:false,warnings:['Offline data.'],provenance:'fixture',schema_revision:'v3.1'};
const bound = fetch => ({SIMMER_R25_OWNER:OWNER,SIMMER_R25_RESOURCE:RESOURCE,SIMMER_R25_ROUTE:{fetch}});
const check = {name:'sm_capabilities',arguments:{}};
function answer(id, value = good, requestId = CORRELATION) {
  return Response.json({jsonrpc:'2.0',id,result:{content:[{type:'text',text:'not propagated'}],
    structuredContent:value,isError:false}},{headers:{'x-request-id':requestId}});
}

test('discovery and tool list publish only the gateway check', async () => {
  const never = bound(() => assert.fail('discovery must not probe upstream'));
  const d = await (await worker.fetch(make('server/discover'),never)).json();
  assert.deepEqual(d.result,{supportedVersions:['2026-07-28'],capabilities:{tools:{}}});
  const l = await (await worker.fetch(make('tools/list'),never)).json();
  assert.deepEqual(l.result.tools.map(tool => tool.name),['sm_capabilities']);
});

test('missing or wrong owner denies before discovery and private forwarding', async () => {
  assert.equal((await worker.fetch(make('tools/list'),{})).status,403);
  const scope = bound(() => assert.fail('not authorized'));
  assert.equal((await worker.fetch(make('tools/call',check,{'oai-authenticated-user-id':'another-owner'}),scope)).status,403);
});

test('wallet and orders, malformed input, and transport fallback denied', async () => {
  let calls = 0;
  const scope = bound(() => { calls++; throw Error('Forbidden'); });
  for (const p of [{name:'sm_trade_buy'},{name:'sm_get_health'},{...check,arguments:{venue:'LIVE'}},{...check,arguments:[]},{...check,arguments:null},
    {...check,arguments:{x:'x'.repeat(17_000)}}]) {
    const bad = await (await worker.fetch(make('tools/call',p),scope)).json();
    assert.ok(bad.error);
  }
  assert.equal(calls,0);
  const blocked = await (await worker.fetch(make('tools/call',check),{SIMMER_R25_OWNER:OWNER})).json();
  assert.equal(blocked.result.isError,true);
});

test('gateway correlation preserves provenance and untrusted headers are not forwarded', async () => {
  const scope = bound(async request => {
    assert.equal(request.url,RESOURCE);
    for(const k of ['authorization','cookie','origin','oai-authenticated-user-id','x-request-id']) assert.equal(request.headers.get(k),null);
    assert.equal(request.redirect,'error');
    const rpc = await request.json();
    assert.notEqual(rpc.id,'caller');
    assert.deepEqual(rpc.params,check);
    return answer(rpc.id);
  });
  const reply = await worker.fetch(make('tools/call',check,{authorization:'Bearer untrusted',cookie:'no','x-request-id':'chosen'}),scope);
  const result = await reply.json();
  assert.equal(result.id,'caller');
  assert.equal(reply.headers.get('x-request-id'),CORRELATION);
  assert.deepEqual(result.result.structuredContent,good);
  assert.deepEqual(JSON.parse(result.result.content[0].text),good);
});

test('mismatches and untrusted payloads fail closed', async () => {
  for (const bad of [
    id => answer('forged'), id => answer(id,good,'2'.repeat(32)),
    id => answer(id,{...good,account_secret:'do not propagate'}),
    id => answer(id,{...good,provenance:'provider',source:'simmer_rest'}),
    id => answer(id,{...good,evidence_ref:'sha256:'+'0'.repeat(64)}),
    id => answer(id,{...good,status:'ok'}), id => answer(id,{...good,complete:true}),
    id => answer(id,{...good,schema_revision:'v3.2'}),
    id => answer(id,{...good,provenance:'provider'}), id => answer(id,{...good,source:'project'}),
    id => answer(id,{...good,warnings:[]}), id => answer(id,{...good,warnings:['a','b']}), id => answer(id,{...good,warnings:['x'.repeat(257)]}), id => answer(id,{...good,warnings:[1]}),
    id => answer(id,{...good,data:{...good.data,role:'ORDERS'}}), id => answer(id,{...good,data:{...good.data,component:'sm_sim_order'}}),
    id => answer(id,{...good,data:{...good.data,extra:1}}),
    id => new Response('upstream internal details',{status:401}),
    id => new Response('redirect',{status:302,headers:{location:'https://public.invalid/mcp'}}),
  ]) {
    const reply = await worker.fetch(make('tools/call',check),bound(async request=>bad((await request.json()).id)));
    assert.equal(reply.headers.get('x-request-id'),null);
    assert.deepEqual((await reply.json()).result,{content:[{type:'text',text:'The gateway is unavailable.'}],isError:true});
  }
});
