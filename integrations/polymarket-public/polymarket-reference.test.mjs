import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const never = () => assert.fail('transport was invoked');

test('bounded retry applies only to proven read failures',async()=>{
 const {readonlyFetch}=await import('./read-resilience.mjs');
 let attempts=0,waits=[];
 const res=await readonlyFetch(async()=>new Response('',{status:++attempts===1?503:200}),
  'https://fixture.invalid',{method:'GET'},async delay=>{waits.push(delay);});
 assert.equal(res.status,200);assert.equal(attempts,2);assert.deepEqual(waits,[250]);
 await assert.rejects(readonlyFetch(never,'https://fixture.invalid',{method:'POST'}),{code:'READ_METHOD_DENIED'});
});

test('rates, redirects and long Retry-After do not retry',async()=>{
 const {readonlyFetch}=await import('./read-resilience.mjs');
 for(const [status,header] of [[429,null],[503,'8'],[403,null],[404,null]]){
  let n=0;
  const r=await readonlyFetch(async()=>{n++;return new Response('',{status,headers:header?{'retry-after':header}:{}});},
    'https://fixture.invalid',{},never);
  assert.equal(r.status,status);assert.equal(n,1);
 }
 await assert.rejects(readonlyFetch(async()=>{throw new TypeError('unexpected redirect');},'https://fixture.invalid',{},never),{code:'READ_TRANSPORT_ERROR'});
});

test('transient transport reset retries once but cancellation never retries',async()=>{
 const {readonlyFetch}=await import('./read-resilience.mjs');
 let attempts=0;
 const r=await readonlyFetch(async()=>{
  if(++attempts===1)throw new TypeError('reset',{cause:{code:'ECONNRESET'}});
  return new Response('ok');
 },'https://fixture.invalid',{},async()=>{});
 assert.equal(attempts,2);assert.equal(r.status,200);
 await assert.rejects(readonlyFetch(never,'https://fixture.invalid',{signal:AbortSignal.abort()},never),{code:'READ_TIMEOUT'});
});

test('public event lookup validates identity and sends no credentials',async()=>{
 const {eventLookup}=await import('./polymarket-reference.mjs');
 const fixture={id:'123',slug:'a-fixture',active:true,closed:false,markets:[{id:'45',slug:'a-fixture-home',conditionId:'0x'+'a'.repeat(64),
  outcomes:'["Yes","No"]',outcomePrices:'["0.615","0.385"]',clobTokenIds:'["111","222"]'}]};
 const got=await eventLookup({event_id:'123'},async(u,o)=>{
  assert.equal(u.href,'https://gamma-api.polymarket.com/events/123');assert.equal(o.method,'GET');
  assert.equal(o.redirect,'error');assert.equal(new Headers(o.headers).has('Authorization'),false);
  return Response.json(fixture);
 });
 assert.deepEqual([got.active,got.closed],[true,false]);
 assert.equal(got.executable_quotes,false);assert.equal(got.markets[0].gamma_market_id,'45');
 assert.deepEqual(got.markets[0].indicative_prices,['0.615','0.385']);
 assert.deepEqual(got.markets[0].outcome_tokens,[{outcome:'Yes',token_id:'111'},{outcome:'No',token_id:'222'}]);
 await assert.rejects(eventLookup({slug:'wrong-slug'},async()=>Response.json(fixture)),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(eventLookup({slug:'https://other.invalid'},never),/Invalid event lookup/);
});

test('market lookup binds the Gamma identity and sends no credentials',async()=>{
 const {marketLookup}=await import('./polymarket-reference.mjs');
 const condition='0x'+'b'.repeat(64), fixture={id:'45',slug:'a-fixture-home',conditionId:condition,
  closed:true,acceptingOrders:false};
 for(const [args,pathname] of [[{slug:fixture.slug},'/markets/slug/'+fixture.slug],[{gamma_market_id:'45'},'/markets/45']]){
  const got=await marketLookup(args,async(u,o)=>{
   assert.equal(u.origin,'https://gamma-api.polymarket.com');assert.equal(u.pathname,pathname);
   assert.equal(o.method,'GET');assert.equal(o.redirect,'error');assert.equal(new Headers(o.headers).has('Authorization'),false);
   return Response.json(fixture);
  });
  assert.deepEqual([got.market.closed,got.market.accepting_orders],[true,false]);
  assert.equal(got.market.condition_id,condition);assert.equal(got.executable_quotes,false);
 }
 await assert.rejects(marketLookup({gamma_market_id:'46'},async()=>Response.json(fixture)),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(marketLookup({slug:'../x'},never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(marketLookup({slug:'a',gamma_market_id:'45'},never),{code:'INVALID_ARGUMENTS'});
});

test('keyless fixture search checks both teams and kickoff date, not the resolution date',async()=>{
 const {searchFixtures}=await import('./polymarket-reference.mjs');
 const row=(id,title,startTime)=>({id,slug:'match-'+id,title,startTime,endDate:'2026-12-13T04:00:00Z'});
 const r=await searchFixtures({home:'Como',away:'Bologna',date:'2026-12-13'},async(url,o)=>{
  assert.equal(url.origin,'https://gamma-api.polymarket.com');assert.equal(url.pathname,'/public-search');
  assert.equal(url.searchParams.get('q'),'Como Bologna');assert.equal(url.searchParams.get('search_profiles'),'false');
  assert.equal(o.method,'GET');assert.equal(new Headers(o.headers).has('Authorization'),false);
  return Response.json({events:[row('1','Como 1907 vs. Bologna FC','2026-12-12T23:15:00Z'),
    row('1','Como 1907 vs. Bologna FC','2026-12-12T23:15:00Z'),row('2','Como vs Bologna','2026-12-12T00:15:00Z'),
    row('3','Serie A Season Winner','2026-12-12T23:15:00Z'),row('4','Como vs Bologna',null),
    row('5','Comoros vs Bologna','2026-12-12T23:15:00Z')],pagination:{hasMore:true}});
 });
 assert.deepEqual(r.matches.map(x=>x.event_id),['1']);assert.equal(r.kickoff_unknown,1);
 assert.equal(r.provider_returned,6);assert.equal(r.next_page,2);
 assert.equal(r.related_groups_enumerated,false);
});

test('public fixture search distinguishes null results from an invalid response',async()=>{
 const {searchFixtures}=await import('./polymarket-reference.mjs');
 const args={home:'Como',away:'Bologna',date:'2026-12-12',timezone:'UTC'};
 const r=await searchFixtures(args,async()=>Response.json({events:null,pagination:{hasMore:false}}));
 assert.deepEqual(r.matches,[]);assert.equal(r.next_page,null);
 await assert.rejects(searchFixtures(args,async()=>Response.json({pagination:{hasMore:false}})),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(searchFixtures({...args,date:'2026-02-31'},never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(searchFixtures({...args,timezone:'Not/AZone'},never),{code:'INVALID_ARGUMENTS'});
});

test('a span of samples is not a 24h pass from startup',async()=>{
 const {summarize}=await import('./stream-supervisor.mjs');
 const row={at:100000,session:'12345678-1234-1234-1234-123456789012',cache_stale:false,
  market:{state:'OPEN',gaps:0},sports:{state:'OFF',gaps:0}};
 assert.equal(summarize([row],100020).market.window_observed_24h,false);
 const s=summarize([row,{...row,at:165000,market:{state:'OPEN',gaps:1}}],165000);
 assert.equal(s.market.observed_boundaries,1);assert.equal(s.market.open_samples,2);
});

test('the command line runs only the listed reads and hides every other error',async()=>{
 const home=await mkdtemp(path.join(tmpdir(),'polymarket-public-'));
 try{
  const run=(...args)=>spawnSync(process.execPath,[fileURLToPath(new URL('./cli.mjs',import.meta.url)),...args],
   {env:{HOME:home,PATH:process.env.PATH},encoding:'utf8',timeout:20000});
  assert.deepEqual(JSON.parse(run('commands').stdout),['continuity','event','fixtures','history','market','snapshot','status','watch']);
  assert.equal(JSON.parse(run('continuity').stdout).samples,0);
  for(const [args,error] of [[['trade'],'INVALID_ARGUMENTS'],[['constructor'],'INVALID_ARGUMENTS'],[[],'INVALID_ARGUMENTS'],
    [['event','{"slug":"../x"}'],'INVALID_ARGUMENTS'],[['market','{}'],'INVALID_ARGUMENTS'],[['event','not json'],'INVALID_ARGUMENTS'],[['event','null'],'INVALID_ARGUMENTS'],
    [['fixtures','{"home":"A"}'],'INVALID_ARGUMENTS'],[['watch','{"tokens":[],"game_ids":[],"endpoint":"ws://other"}'],'INVALID_ARGUMENTS'],
    [['status','{}','x'],'INVALID_ARGUMENTS'],[['continuity','{"x":1}'],'INVALID_ARGUMENTS'],[['event','"'+'x'.repeat(5000)+'"'],'INVALID_ARGUMENTS'],[['status'],'STREAM_NOT_READY']]){
   const got=run(...args);
   assert.equal(got.status,2,args.join(' '));assert.equal(got.stdout,'');assert.deepEqual(JSON.parse(got.stderr),{ok:false,error});
  }
 }finally{await rm(home,{recursive:true,force:true});}
});
test('the command line replaces a remote failure with one closed code',()=>{
 const run=fetcher=>JSON.parse(spawnSync(process.execPath,['--import','data:text/javascript,'+encodeURIComponent(`globalThis.fetch=async()=>${fetcher}`),
  fileURLToPath(new URL('./cli.mjs',import.meta.url)),'event','{"slug":"a-fixture"}'],{env:{PATH:process.env.PATH},encoding:'utf8',timeout:20000}).stderr);
 assert.deepEqual(run("new Response(new ReadableStream({pull(c){c.error(Error('remote text'));}}))"),{ok:false,error:'OPERATION_FAILED'});
 assert.deepEqual(run("new Response('remote text',{status:429})"),{ok:false,error:'READ_RATE_LIMITED',http_status:429});
});

test('every refused status has one closed code and never the remote text',async()=>{
 const {statusFailure}=await import('./read-resilience.mjs');
 for(const [status,code] of [[502,'READ_UPSTREAM_UNAVAILABLE'],[503,'READ_UPSTREAM_UNAVAILABLE'],[504,'READ_UPSTREAM_UNAVAILABLE'],
  [429,'READ_RATE_LIMITED'],[401,'READ_ACCESS_DENIED'],[403,'READ_ACCESS_DENIED'],[404,'READ_HTTP_ERROR'],[500,'READ_HTTP_ERROR']]){
  const failure=statusFailure(status);
  assert.deepEqual([failure.code,failure.httpStatus,failure.message],[code,status,code]);
 }
 for(const status of [200,302,600,'503',undefined])assert.equal(statusFailure(status).httpStatus,undefined);
});
