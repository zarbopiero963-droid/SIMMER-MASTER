import assert from 'node:assert/strict';
import worker from './index.mjs';

// Test-only stand-in for the still unprovisioned private delivery binding.
const port = Number(process.argv[2]);
assert.ok(Number.isInteger(port) && port > 1024 && port <= 65535);
const resource = 'https://gateway.test.invalid/mcp';
const owner = 'owner-fixture';
const env = {SIMMER_R25_OWNER:owner,SIMMER_R25_RESOURCE:resource,SIMMER_R25_ROUTE:{
  async fetch(request) {
    assert.equal(request.url,resource);
    const headers = new Headers(request.headers);
    headers.set('authorization','Bearer fixture-http-token');
    return await fetch('http://127.0.0.1:'+port+'/mcp',{method:'POST',headers,
      body:await request.arrayBuffer(),signal:request.signal,redirect:'error'});
  },
}};
const request = () => new Request('https://isolated.invalid/mcp',{method:'POST',
  headers:{'oai-authenticated-user-id':owner,'content-type':'application/json'},
  body:JSON.stringify({jsonrpc:'2.0',id:10,method:'tools/call',params:{name:'sm_capabilities',arguments:{}}})});
const reply = await worker.fetch(request(),env);
const {id,result} = await reply.json();
assert.equal(id,10);
assert.equal(result.isError,false);
assert.equal(result.structuredContent.data.component,'sm_capabilities');
assert.equal(result.structuredContent.provenance,'fixture');
assert.match(reply.headers.get('x-request-id'),/^[0-9a-f]{32}$/);
assert.equal(result.structuredContent.request_id,reply.headers.get('x-request-id'));
console.log('PASS local R25 JavaScript -> real Python MCP transport (local fixture only)');
