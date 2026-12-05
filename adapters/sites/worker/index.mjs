/* SIMMER MASTER · offline owner-private Sites transport adapter (no engine). */
const VERSION = '2026-07-28';
const UPSTREAM_VERSION = '2025-11-25';
const TOOL = 'sm_get_health';
const MAX = 16_384;
const NO_CACHE = {'cache-control': 'no-store'};
const HEX = /^[0-9a-f]{32}$/;
const DIGEST = /^sha256:[0-9a-f]{64}$/;
const TOOL_SPEC = {name: TOOL, description: 'Read gateway health only; no order or wallet operations.',
  inputSchema: {type: 'object', additionalProperties: false, properties: {}}};
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const keys = (value, allowed) => object(value) && Object.keys(value).every(key => allowed.includes(key));
const idOK = id => (typeof id === 'string' && id.length > 0 && id.length <= 96) || Number.isSafeInteger(id);
const same = (v, s) => typeof v === 'string' && v === s;

function envelope(id, payload, headers = {}) {
  return Response.json({jsonrpc:'2.0', id, ...payload}, {headers:{...NO_CACHE,...headers}});
}
const error = (id, code, message) => envelope(id,{error:{code,message}});
const failure = id => envelope(id,{result:{content:[{type:'text',text:'Upstream health is unavailable.'}],isError:true}});
const reject = status => new Response(null,{status,headers:NO_CACHE});

async function boundedJSON(stream) {
  if (!stream) throw new Error('body required');
  const reader = stream.getReader(), decoder = new TextDecoder('utf-8',{fatal:true});
  let length = 0, text = '';
  try {
    while (true) {
      const {done,value} = await reader.read();
      if (done) return JSON.parse(text + decoder.decode());
      length += value.byteLength;
      if (length > MAX) throw new Error('body too large');
      text += decoder.decode(value,{stream:true});
    }
  } finally { void reader.cancel().catch(() => {}); }
}

function resourceURL(value) {
  if (typeof value !== 'string' || value.length > 256) return null;
  try {
    const url = new URL(value);
    return /^https:\/\/[a-z0-9.-]+\.([a-z]+)\/mcp$/.test(value) && url.href === value ? url.href : null;
  } catch { return null; }
}

function projectHealth(result, requestID) {
  const x = result?.structuredContent;
  if (!keys(result,['structuredContent','content','isError']) || result.isError !== false ||
      !keys(x,['status','request_id','source','data','complete','warnings','provenance','schema_revision','evidence_ref']) ||
      x.request_id !== requestID || x.status !== 'ok' || x.complete !== true ||
      x.schema_revision !== 'v3.1' || !Array.isArray(x.warnings) || x.warnings.length !== 0 ||
      !keys(x.data,['up','http_status']) || x.data.up !== true ||
      !Number.isInteger(x.data.http_status) || x.data.http_status < 200 || x.data.http_status > 299) return null;
  if (x.provenance === 'provider' && x.source === 'simmer_rest' && typeof x.evidence_ref === 'string' && DIGEST.test(x.evidence_ref)) return x;
  if (x.provenance === 'fixture' && x.source === 'local_fixture' && !Object.hasOwn(x,'evidence_ref')) return x;
  return null;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== '/mcp' || url.search) return reject(404);
    if (request.method !== 'POST') return reject(405);
    // Interpret identity only after trusted Sites ingress, never on a public
    // raw Worker. Exact owner ID, no email or user-supplied forwarding.
    const owner = env?.SIMMER_R25_OWNER;
    if (typeof owner !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$/.test(owner) ||
        !same(request.headers.get('oai-authenticated-user-id'),owner)) return reject(403);
    if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('content-type') ?? '')) return reject(415);
    let rpc;
    try { rpc = await boundedJSON(request.body); }
    catch { return error(null,-32700,'Invalid JSON request'); }
    if (!keys(rpc,['jsonrpc','id','method','params']) || rpc.jsonrpc !== '2.0' || !idOK(rpc.id)) {
      return error(null,-32600,'Invalid request');
    }
    const {id,method,params = {}} = rpc;
    if (!object(params)) return error(id,-32602,'Invalid params');
    if (method === 'server/discover') return envelope(id,{result:{supportedVersions:[VERSION],capabilities:{tools:{}}}});
    if (method === 'tools/list' && Object.keys(params).length === 0) return envelope(id,{result:{tools:[TOOL_SPEC]}});
    if (method !== 'tools/call') return error(id,-32601,'Method unavailable');
    const args = Object.hasOwn(params,'arguments') ? params.arguments : {};
    if (!keys(params,['name','arguments']) || params.name !== TOOL ||
        !object(args) || Object.keys(args).length) return error(id,-32602,'Tool or arguments unavailable');

    // Deployment-specific, allowlisted private fetch binding. No internet
    // fallback and no header/cookie/credential forwarding from Sites.
    const route = env.SIMMER_R25_ROUTE, gateway = resourceURL(env.SIMMER_R25_RESOURCE);
    if (!gateway || typeof route?.fetch !== 'function') return failure(id);
    try {
      const upstreamID = crypto.randomUUID();
      const response = await route.fetch(new Request(gateway,{
        method:'POST', redirect:'error', signal:AbortSignal.timeout(4500),
        headers:{'content-type':'application/json','accept':'application/json, text/event-stream',
          'mcp-protocol-version':UPSTREAM_VERSION},
        body:JSON.stringify({jsonrpc:'2.0',id:upstreamID,method:'tools/call',params:{name:TOOL,arguments:{}}}),
      }));
      const correlation = response.headers.get('x-request-id');
      if (response.status !== 200 || !HEX.test(correlation ?? '') ||
          !/^application\/json(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) return failure(id);
      const payload = await boundedJSON(response.body);
      if (payload?.jsonrpc !== '2.0' || payload.id !== upstreamID || Object.hasOwn(payload,'error')) return failure(id);
      const data = projectHealth(payload.result,correlation);
      if (!data) return failure(id);
      return envelope(id,{result:{content:[{type:'text',text:JSON.stringify(data)}],
        structuredContent:data,isError:false}},{'x-request-id':correlation});
    } catch { return failure(id); }
  }
};
