import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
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

test('native reference allowlist accepts bundled docs as data and rejects lookup traversal', async () => {
  const {reference}=await import('./native-reference.mjs');
  await assert.rejects(reference('get_skill_docs',{slug:'../credentials'},never),/Invalid reference/);
  await assert.rejects(reference('simmer_trade',{},never),/Invalid reference/);
  const x=await reference('get_skill_docs',{slug:'simmer'},async(n,args)=>{
    assert.equal(n,'get_skill_docs');assert.equal(args.slug,'simmer');
    return {content:[{type:'text',text:'Example only'}]};
  });
  assert.equal(x.kind,'native_reference_untrusted_text');
  assert.equal(x.document,'Example only');
});
test('account settings disclose booleans and status only; identity never exposes ID or key', async()=>{
  const {run}=await import('./extended.mjs');
  const get=(route,body)=>async(url,opts)=>{
    assert.equal(url.origin,'https://api.simmer.markets');assert.equal(url.pathname,route);
    assert.equal(opts.method,'GET');assert.equal(opts.redirect,'error');
    return Response.json(body);
  };
  const id=await run('identity',{},get('/api/sdk/agents/me',{agent_id:'11111111-1111-1111-1111-111111111111',
      name:'Fixture',api_key:'must_not_show',real_trading_enabled:true}),'fixture');
  assert.equal(id.identity_verified,true);assert.equal(id.plan_reported,null);
  assert.equal(id.agent_id,undefined);assert.equal(id.api_key,undefined);
  const data=await run('settings',{},get('/api/sdk/settings',{sdk_real_trading_enabled:false,
      wallet_address:'must_not_show',deposit_wallet_address:null}),'fixture');
  assert.equal(data.wallet_status,'present');assert.equal(data.deposit_wallet_status,'absent');
  assert.equal(data.solana_wallet_status,'unknown');assert.equal(data.wallet_address,undefined);
});
test('server-schema-only administrative and payment paths are not permission grants', async()=>{
  for(const [id,classification] of [['rest:GET /api/admin/demo','RESTRICTED_NAMESPACE_NOT_EXPOSED'],
    ['rest:POST /x402/briefing','PAYMENT_SCOPE_NOT_EXPOSED'],
    ['rest:GET /api/sdk/unverified','SERVER_SCHEMA_ONLY_UNQUALIFIED']]){
    assert.equal(describe({id,surface:'rest',documented:false}).classification,classification);
    await assert.rejects(call({mode:'SIM',id},never),{code:'OPERATION_NOT_EXPOSED'});
  }
});

test('native public projection is separate from SIM eligibility and strips wallet data',async()=>{
 const {reference}=await import('./native-reference.mjs');
 const out=await reference('simmer_get_leaderboard',{limit:1},async(n,wire)=>{
  assert.equal(n,'simmer_get_leaderboard');assert.deepEqual(wire,{limit:1});
  const row={name:'Public',total_pnl:'1.20',wallet_address:'not-released',id:'not-released'};
  return {content:[{type:'text',text:JSON.stringify({sdk_agents:[row],native_agents:[],polymarket:[{name:'Wallet 0x1111111111111111111111111111111111111111'}],kalshi:[]})}]};
 });
 assert.equal(out.scope,'public_cross_venue_not_account_access');
 assert.equal(out.legs.polymarket[0].name,undefined);
 assert.deepEqual(out.legs.sdk_agents,[{rank:1,name:'Public',pnl:'1.20',trades:undefined,win_rate:undefined}]);
 await assert.rejects(call({mode:'SIM',id:'mcp:simmer_browse_markets',args:{venue:'polymarket'}},never),
   {code:'INVALID_ARGUMENTS'});
 await assert.rejects(reference('simmer_browse_markets',{limit:201},never),/Invalid public limit/);
});
test('account-wide monitor scope preserves an unknown venue and never grants execution',async()=>{
 const {run}=await import('./extended.mjs');
 const r=await run('monitors',{},async(u,o)=>{
  assert.equal(u.pathname,'/api/sdk/positions/monitors');assert.equal(o.method,'GET');
  return Response.json({settings:[{venue:'sim'},{market_id:'not-released'}]});
 },'fixture');
 assert.deepEqual(r.by_venue,{sim:1,polymarket:0,kalshi:0,unstated:1});
 assert.equal(r.all_returned_venues_declared,false);assert.equal(r.execution_authorized,false);
 assert.equal(JSON.stringify(r).includes('not-released'),false);
});

test('public grouped search accepts provider over-return and uses title or event word match',async()=>{
 const {reference}=await import('./native-reference.mjs');
 const items=[{id:'noise',question:'Unrelated championship winner'},
  {id:'near',question:'Will Comoedienne win?'},
  {id:'match1',question:'Home win?',event_name:'Como vs Bologna'},
  {id:'match2',question:'Will Como win?'}];
 const r=await reference('simmer_browse_markets',{q:'Como',limit:1},async(n,wire)=>{
  assert.equal(n,'simmer_browse_markets');assert.deepEqual(wire,{q:'Como',limit:1});
  return {content:[{type:'text',text:JSON.stringify({markets:items,limit_applied:1})}]};
 });
 assert.equal(r.provider_returned,4);assert.equal(r.matched_returned,2);
 assert.equal(r.provider_requested_limit,1);assert.equal(r.provider_limit_exceeded,true);
 assert.equal(r.local_limit,1);assert.equal(r.returned_count,1);
 assert.equal(r.output_truncated,true);assert.equal(r.markets.length,1);
 assert.equal(r.markets[0].id,'match1');assert.equal(r.markets[0].event_name,'Como vs Bologna');
});

test('browse distinguishes the actual upstream request from the local page limit',async()=>{
 const {reference}=await import('./native-reference.mjs');
 const items=[{id:'one',question:'One'},{id:'two',question:'Two'}];
 let calls=0;
 const r=await reference('simmer_browse_markets',{limit:1,local_offset:1},async(n,wire)=>{
  calls++;assert.equal(n,'simmer_browse_markets');assert.deepEqual(wire,{limit:2});
  return {content:[{type:'text',text:JSON.stringify({markets:items,limit_applied:999})}]};
 });
 assert.equal(calls,1);assert.equal(r.provider_requested_limit,2);
 assert.equal(r.provider_returned,2);assert.equal(r.provider_limit_exceeded,false);
 assert.equal(r.local_limit,1);assert.equal(r.returned_count,1);
 assert.equal(r.markets[0].id,'two');assert.equal(r.next_local_offset,null);
 const schema=describe({id:'mcp:simmer_browse_markets',surface:'mcp'}).output_fields;
 for(const f of ['provider_requested_limit','provider_limit_exceeded','local_limit','returned_count'])assert.ok(schema.includes(f));
});

test('fixture filters discard season futures, require real event date, deduplicate then paginate locally',async()=>{
 const {reference}=await import('./native-reference.mjs');
 const items=[
  {id:'season',question:'Como Bologna Serie A Champion',event_start_time:'2026-12-12T19:45:00Z'},
  {id:'unknown',question:'Como vs Bologna',resolves_at:'2026-12-12T19:45:00Z'},
  {id:'first',question:'Home',event_name:'Como vs Bologna',event_start_time:'2026-12-12T19:45:00Z'},
  {id:'first',question:'Home duplicate',event_name:'Como vs Bologna',event_start_time:'2026-12-12T19:45:00Z'},
  {id:'second',question:'Draw',event_name:'Como vs Bologna',event_start_time:'2026-12-12T19:45:00Z'},
 ];
 const data=await reference('simmer_browse_markets',{limit:1,local_offset:1,
  fixture:{home:'Como',away:'Bologna',date:'2026-12-12'}},async(n,wire)=>{
  assert.deepEqual(wire,{limit:2,q:'Como'});
  return {content:[{type:'text',text:JSON.stringify({markets:items})}]};
 });
 assert.equal(data.duplicates_removed,1);assert.equal(data.unverified_fixture_dates,1);
 assert.equal(data.matched_returned,2);assert.equal(data.next_local_offset,null);
 assert.equal(data.markets[0].id,'second');
});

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
test('preserves authenticated retry exhaustion and rate limit as errors, not empty output',async()=>{
 const {run}=await import('./extended.mjs');
 for(const [status,code,n] of [[503,'READ_UPSTREAM_UNAVAILABLE',1],[429,'READ_RATE_LIMITED',1]]){
  let attempts=0;
  await assert.rejects(run('catalog',{},async()=>{attempts++;return new Response('',{status,headers:{'retry-after':'8'}});},'fixture'),
    e=>e.code===code&&e.httpStatus===status);
  assert.equal(attempts,n);
 }
 const clean=await run('catalog',{},async()=>Response.json({markets:[],empty_reason:'no_matches'}),'fixture');
 assert.equal(clean.returned,0);assert.equal(clean.empty_reason,'no_matches');
});
test('public MCP error metadata reaches the user without remote error text',async()=>{
 const {reference}=await import('./native-reference.mjs');
 await assert.rejects(reference('simmer_browse_markets',{q:'Como'},async()=>({
   isError:true,_meta:{status_code:503},content:[{type:'text',text:'redact this body'}],
 })),e=>e.code==='READ_UPSTREAM_UNAVAILABLE'&&e.httpStatus===503&&!e.message.includes('redact'));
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

test('market check uses exactly one validated identifier and does not infer DEMO tradeability',async()=>{
 const {run}=await import('./extended.mjs');
 const id='0x'+'b'.repeat(64);
 const got=await run('market_check',{condition_id:id},async(u,o)=>{
  assert.equal(u.pathname,'/api/sdk/markets/check');assert.equal(o.method,'GET');
  assert.deepEqual([...u.searchParams],[['condition_id',id]]);
  return Response.json({exists:false,api_key:'redact'});
 },'fixture');
 assert.deepEqual(got,{kind:'simmer_market_check',selector:'condition_id',exists:false,market_id:null,sim_tradeable:null,import_performed:false});
 await assert.rejects(run('market_check',{condition_id:id,polymarket_slug:'a-fixture'},never,'fixture'),/Select exactly one/);
 await assert.rejects(run('market_check',{polymarket_slug:'../unsafe'},never,'fixture'),/Invalid Polymarket slug/);
 await assert.rejects(run('market_check',{condition_id:id},async()=>Response.json({exists:true,market_id:'7584715'}),'fixture'),{code:'READ_INVALID_RESPONSE'});
});
test('public event lookup validates identity and never forwards Simmer credentials',async()=>{
 const {eventLookup}=await import('./polymarket-reference.mjs');
 const fixture={id:'123',slug:'a-fixture',markets:[{id:'45',slug:'a-fixture-home',conditionId:'0x'+'a'.repeat(64),
  outcomes:'["Yes","No"]',outcomePrices:'["0.615","0.385"]',clobTokenIds:'["111","222"]'}]};
 const got=await eventLookup({event_id:'123'},async(u,o)=>{
  assert.equal(u.href,'https://gamma-api.polymarket.com/events/123');assert.equal(o.method,'GET');
  assert.equal(o.redirect,'error');assert.equal(new Headers(o.headers).has('Authorization'),false);
  return Response.json(fixture);
 });
 assert.equal(got.executable_quotes,false);assert.equal(got.markets[0].gamma_market_id,'45');
 assert.deepEqual(got.markets[0].indicative_prices,['0.615','0.385']);
 assert.deepEqual(got.markets[0].outcome_tokens,[{outcome:'Yes',token_id:'111'},{outcome:'No',token_id:'222'}]);
 await assert.rejects(eventLookup({slug:'wrong-slug'},async()=>Response.json(fixture)),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(eventLookup({slug:'https://other.invalid'},never),/Invalid event lookup/);
});

test('direct market lookup binds Gamma identity to the Simmer check and preserves absence',async()=>{
 const {marketLookup}=await import('./polymarket-reference.mjs');
 const condition='0x'+'b'.repeat(64), fixture={id:'45',slug:'a-fixture-home',conditionId:condition};
 for(const [args,pathname] of [[{slug:fixture.slug},'/markets/slug/'+fixture.slug],[{gamma_market_id:'45'},'/markets/45']]){
  let checks=0;
  const got=await marketLookup(args,async selector=>{
   checks++;assert.deepEqual(selector,{condition_id:condition});
   return {exists:false,market_id:null};
  },async(u,o)=>{
   assert.equal(u.origin,'https://gamma-api.polymarket.com');assert.equal(u.pathname,pathname);
   assert.equal(o.method,'GET');assert.equal(o.redirect,'error');assert.equal(new Headers(o.headers).has('Authorization'),false);
   return Response.json(fixture);
  });
  assert.equal(checks,1);assert.equal(got.registry.status,'ABSENT');assert.equal(got.registry.exists,false);
  assert.equal(got.sim_tradeable,null);assert.equal(got.import_performed,false);
 }
});
test('direct lookup keeps registry failures separate and rejects a Gamma identity mismatch',async()=>{
 const {marketLookup}=await import('./polymarket-reference.mjs');
 const {ReadFailure}=await import('./read-resilience.mjs');
 const fixture={id:'45',slug:'a-fixture-home',conditionId:'0x'+'a'.repeat(64)};
 const fixtureFetch=async()=>Response.json(fixture);
 const got=await marketLookup({gamma_market_id:'45'},async()=>{throw new ReadFailure('READ_ACCESS_DENIED',403);},fixtureFetch);
 assert.deepEqual(got.registry,{status:'UNVERIFIED',exists:null,simmer_market_id:null,error:'READ_ACCESS_DENIED',http_status:403});
 await assert.rejects(marketLookup({gamma_market_id:'46'},never,fixtureFetch),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(marketLookup({slug:'../x'},never,never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(call({mode:'LIVE',id:'local:polymarket_market',args:{gamma_market_id:'45'}},never),{code:'LIVE_DISABLED'});
});

test('SIM import plan binds selected conditions to one event, deduplicates and never drafts present or closed markets',async()=>{
 const {prepareImport}=await import('./import-plan.mjs');
 const [a,b,c,x]=['a','b','c','d'].map(ch=>'0x'+ch.repeat(64));
 const fixture={id:'123',slug:'league-fixture',title:'Fixture',markets:[
  {id:'41',slug:'market-one',conditionId:a},{id:'42',slug:'market-two',conditionId:b},
  {id:'43',slug:'market-three',conditionId:c,closed:true}]};
 const seen=[], waits=[];
 const opts={wait:async()=>waits.push(true),fetcher:async(url,o)=>{
  assert.equal(url.href,'https://gamma-api.polymarket.com/events/123');
  assert.equal(o.method,'GET');assert.equal(new Headers(o.headers).has('Authorization'),false);
  return Response.json(fixture);
 }};
 const result=await prepareImport({event_id:'123',condition_ids:[a,a.toUpperCase(),b,c,x],reported_remaining:0},async({condition_id})=>{
  seen.push(condition_id);
  return condition_id===b?{exists:true,market_id:'11111111-1111-1111-1111-111111111111'}:{exists:false,market_id:null};
 },opts);
 assert.deepEqual(seen,[a,b,c]);assert.equal(waits.length,2);
 assert.deepEqual(result.rows.map(row=>row.status),['ABSENT_CANDIDATE','ALREADY_PRESENT','PUBLIC_MARKET_CLOSED','NOT_IN_EVENT']);
 assert.equal(result.duplicate_inputs_removed,1);assert.equal(result.registry_checks,3);
 assert.deepEqual(result.draft,{polymarket_url:'https://polymarket.com/event/league-fixture',shared:false,market_ids:[a]});
 assert.equal(result.quota.provider_remaining,null);assert.equal(result.quota.state,'EXCEEDS_REPORTED_REMAINING');
 assert.equal(result.execution_authorized,false);assert.equal(result.import_performed,false);
});
test('SIM import plan stops after rate limit, distinguishes unknown quota and rejects mode or sharing override',async()=>{
 const {prepareImport}=await import('./import-plan.mjs');
 const {ReadFailure}=await import('./read-resilience.mjs');
 const [a,b]=['a','b'].map(ch=>'0x'+ch.repeat(64));
 let calls=0;
 const r=await prepareImport({event_slug:'a-fixture',condition_ids:[a,b]},async()=>{
  ++calls;throw new ReadFailure('READ_RATE_LIMITED',429);
 },{wait:never,fetcher:async()=>Response.json({id:'123',slug:'a-fixture',markets:[
  {id:'41',slug:'market-one',conditionId:a},{id:'42',slug:'market-two',conditionId:b}]})});
 assert.equal(calls,1);assert.equal(r.draft,null);
 assert.deepEqual(r.rows.map(x=>[x.status,x.exists]),[['UNVERIFIED',null],['NOT_CHECKED',null]]);
 assert.equal(r.quota.state,'UNVERIFIED');
 await assert.rejects(prepareImport({event_id:'123',condition_ids:[]},never,{fetcher:never}),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(prepareImport({event_id:'123',condition_ids:[a],shared:true},never,{fetcher:never}),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(call({mode:'LIVE',id:'local:simmer_import_plan',args:{event_id:'123',condition_ids:[a]}},never),{code:'LIVE_DISABLED'});
 await assert.rejects(call({mode:'SIM',id:'rest:POST /api/sdk/markets/import'},never),{code:'OPERATION_NOT_EXPOSED'});
});
test('SIM preview for multiple absent markets uses only the explicitly selected condition IDs',async()=>{
 const {prepareImport}=await import('./import-plan.mjs');
 const ids=['a','b','c'].map(ch=>'0x'+ch.repeat(64)), fixture={id:'123',slug:'a-fixture',markets:ids.map((conditionId,i)=>({id:String(41+i),slug:'market-'+i,conditionId}))};
 const r=await prepareImport({event_id:'123',condition_ids:[ids[2],ids[0]],reported_remaining:2},
  async()=>({exists:false,market_id:null}),{wait:async()=>{},fetcher:async()=>Response.json(fixture)});
 assert.deepEqual(r.draft.market_ids,[ids[2],ids[0]]);
 assert.equal(r.quota.state,'WITHIN_REPORTED_REMAINING');
 assert.equal(r.individual_importability_verified,false);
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
 assert.equal(r.related_groups_enumerated,false);assert.equal(r.sim_availability_verified,false);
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

test('native preflight keeps positive verdict separate from paused account and a SIM catalog match',async()=>{
 const {nativePreflight}=await import('./native-preflight.mjs');
 const market_id='11111111-1111-1111-1111-111111111111';
 const r=await nativePreflight({market_id},async()=>({_meta:{result:{venue:'sim',ok_to_trade:true,reads_complete:true,blockers:[],agent_id:'redact'}}}),
  async(op,args)=>{
   if(op==='status')return {trading_paused:true,sdk_real_trading_enabled:false};
   assert.equal(op,'catalog');assert.deepEqual(args,{market_id,limit:1,tradeable_only:true});
   return {venue:'sim',rows:[{market_id,sim_tradeable:true}]};
  });
 assert.equal(r.native_status,'READS_COMPLETE');assert.equal(r.ok_to_trade,true);assert.equal(r.trading_paused,true);
 assert.equal(r.market.provider_sim_tradeable,true);assert.equal(r.execution_authorized,false);
 assert.equal(r.provider_write_authorization_verified,false);assert.equal(JSON.stringify(r).includes('redact'),false);
});
test('native preflight never interprets missing reads or out-of-scope output as authorization',async()=>{
 const {nativePreflight}=await import('./native-preflight.mjs');
 const r=await nativePreflight({},async()=>({_meta:{result:{venue:'sim',ok_to_trade:true,reads_complete:false,blockers:[]}}}),
  async()=>{throw Error('provider read failed');});
 assert.equal(r.native_status,'READS_INCOMPLETE');assert.equal(r.trading_paused,null);
 assert.equal(r.ok_to_trade,null);
 assert.equal(describe({id:'mcp:simmer_preflight',surface:'mcp'}).proof,'INCOMPLETE_BY_POLICY');
 const s=await nativePreflight({},async()=>({_meta:{result:{venue:'polymarket',ok_to_trade:true,reads_complete:true,blockers:[]}}}),async()=>({}));
 assert.equal(s.native_status,'UNAVAILABLE');assert.equal(s.ok_to_trade,null);assert.equal(s.execution_authorized,false);
 await assert.rejects(nativePreflight({extra_args:['--live']},never,never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(call({mode:'LIVE',id:'mcp:simmer_preflight'},never),{code:'LIVE_DISABLED'});
});

test('bridge exposes only local public streaming bindings and does not infer a 24h pass from startup',async()=>{
 const {summarize}=await import('./stream-supervisor.mjs');
 const row={at:100000,session:'12345678-1234-1234-1234-123456789012',cache_stale:false,
  market:{state:'OPEN',gaps:0},sports:{state:'OFF',gaps:0}};
 assert.equal(summarize([row],100020).market.window_observed_24h,false);
 const s=summarize([row,{...row,at:165000,market:{state:'OPEN',gaps:1}}],165000);
 assert.equal(s.market.observed_boundaries,1);assert.equal(s.market.open_samples,2);
 for(const name of ['status','snapshot','history','continuity','watch']) {
  const operation=localRows().find(x=>x.id==='local:polymarket_stream_'+name);
  assert.ok(operation);assert.deepEqual(describe(operation).modes,['SIM']);
  await assert.rejects(call({mode:'LIVE',id:operation.id},never),{code:'LIVE_DISABLED'});
 }
 await assert.rejects(call({mode:'SIM',id:'local:polymarket_stream_watch',args:{tokens:[],game_ids:[],endpoint:'ws://other'}},never),{code:'INVALID_ARGUMENTS'});
});

test('unqualified context is classified and blocked before any bridge transport',async()=>{
 const market_id='11111111-1111-1111-1111-111111111111';
 for(const id of ['mcp:simmer_get_market_context','rest:GET /api/sdk/context/{market_id}',
                  'sdk:simmer_sdk.client.SimmerClient.get_market_context']){
  const meta=describe({id,surface:id.split(':')[0],official:true});
  assert.equal(meta.classification,'BLOCKED_PROVIDER_CONTRACT');
  assert.equal(meta.bridge,'NOT_EXPOSED');
  assert.equal(meta.invocation,undefined);
  await assert.rejects(call({mode:'SIM',id,args:{market_id}},never),{code:'BLOCKED_PROVIDER_CONTRACT'});
  await assert.rejects(call({mode:'LIVE',id,args:{market_id}},never),{code:'LIVE_DISABLED'});
 }
 for(const id of ['rest:GET /api/sdk/markets','rest:GET /api/sdk/positions']){
  assert.equal(describe({id,surface:'rest',documented:true}).bridge,'READ');
  await call({mode:'SIM',id,args:{market_id}},(op,args)=>{
   assert.equal(op,id);assert.deepEqual(args,{market_id});
  });
 }
});

test('native preflight denies Node fetch even with obsolete context settings; Python excludes briefing',()=>{
 const env={PATH:process.env.PATH,SIMMER_CHAT_CONTEXT_ID:'11111111-1111-1111-1111-111111111111'};
 const guard=new URL('./preflight-node-get-only.mjs',import.meta.url).href;
 const result=execFileSync(process.execPath,['--input-type=module','-e',`
  let requests=0;
  globalThis.fetch=()=>{requests++};
  await import(${JSON.stringify(guard)});
  try{fetch('https://api.simmer.markets/api/sdk/context/'+process.env.SIMMER_CHAT_CONTEXT_ID+'?venue=sim')}
  catch(e){if(!e.message.startsWith('Denied:'))throw e}
  if(requests!==0)throw Error('fetch reached transport');
  process.stdout.write('0');
 `],{env,encoding:'utf8'});
 assert.equal(result,'0');
 const launcher=fileURLToPath(new URL('./preflight-python.py',import.meta.url));
 const resultPy=execFileSync('python3',['-I','-c',`
import runpy, sys
m = runpy.run_path(sys.argv[1])
origin = 'https://api.simmer.markets'
allowed = m['allowed']
assert allowed('GET', origin + '/api/sdk/positions', None)
assert allowed('GET', origin + '/api/sdk/agents/me', None)
for path in ('/api/sdk/briefing', '/api/sdk/context/11111111-1111-1111-1111-111111111111?venue=sim'):
    assert not allowed('GET', origin + path, None)
assert '/api/sdk/briefing' in m['REQUIRED_NATIVE_READS']
print('OK')
 `,launcher],{env,encoding:'utf8'});
 assert.equal(resultPy,'OK\n');
});

test('account pause has no resume request, requires exact expected state and is preview-only by default',async()=>{
 // PR #99 semantics (pause-only; SIM-only resumption not demonstrated) with the
 // PR #96 fail-closed default: without explicit flags the setter is never reached.
 const {accountPause,planAccountPause}=await import('./account-pause.mjs');
 const paused=async()=>({trading_paused:true,sdk_real_trading_enabled:false});
 const active=async()=>({trading_paused:false,sdk_real_trading_enabled:false});
 const state=await accountPause({trading_paused:true,expected_trading_paused:true},paused,never);
 assert.equal(state.outcome,'ALREADY_PAUSED');assert.equal(state.patch_attempted,false);
 assert.equal((await accountPause({trading_paused:false,expected_trading_paused:true},paused,never,false)).outcome,'RESUME_ISOLATION_UNVERIFIED');
 const args={trading_paused:true,expected_trading_paused:false};
 let attempts=0;
 const deniedByDefault=await accountPause(args,active,async()=>{attempts++;return 204;});
 assert.equal(deniedByDefault.outcome,'OPERATOR_APPROVAL_REQUIRED');assert.equal(deniedByDefault.patch_attempted,false);
 assert.equal(deniedByDefault.execution_authorized,false);assert.equal(attempts,0);
 const refused=await accountPause(args,active,async()=>{attempts++;return 400;},false);
 assert.equal(attempts,1);assert.equal(refused.outcome,'PROVIDER_REJECTED');assert.equal(refused.provider_http_status,400);
 assert.equal((await accountPause({trading_paused:true,expected_trading_paused:false},paused,never)).outcome,'STALE_EXPECTATION');
 await assert.rejects(accountPause({trading_paused:true,expected_trading_paused:true,sdk_real_trading_enabled:true},never,never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(call({mode:'LIVE',id:'local:account_pause_preview',args:{}},never),{code:'LIVE_DISABLED'});
 await assert.rejects(call({mode:'SIM',id:'rest:PATCH /api/sdk/user/settings',args:{}},never),{code:'OPERATION_NOT_EXPOSED'});
 assert.equal((await accountPause(args,active,never,true)).outcome,'OPERATOR_APPROVAL_REQUIRED');
 assert.equal(typeof planAccountPause,'function');
});
test('public account preview dispatch performs exactly one GET and never attempts a PATCH',async()=>{
 const {mkdtempSync,mkdirSync,writeFileSync,rmSync}=await import('node:fs');
 const {execFileSync}=await import('node:child_process');
 const {tmpdir}=await import('node:os');
 const {join}=await import('node:path');
 const home=mkdtempSync(join(tmpdir(),'simmer-preview-fixture-'));
 try{
  const dir=join(home,'.config','simmer');mkdirSync(dir,{recursive:true});
  writeFileSync(join(dir,'credentials.env'),'SIMMER_API_KEY=fixture-key-only\n',{mode:0o600});
  const url=JSON.stringify(new URL('./universal.mjs',import.meta.url).href);
  const script=`
   import assert from 'node:assert/strict';
   import {call} from ${url};
   const requests=[];
   globalThis.fetch=async (url,options)=>{
    requests.push([String(url),options.method]);
    assert.equal(options.method,'GET');
    return Response.json({trading_paused:false,sdk_real_trading_enabled:false});
   };
   const reply=await call({mode:'SIM',id:'local:account_pause_preview',
    args:{trading_paused:true,expected_trading_paused:false}});
   assert.deepEqual(requests,[['https://api.simmer.markets/api/sdk/user/settings','GET']]);
   assert.equal(reply.outcome,'OPERATOR_APPROVAL_REQUIRED');
   assert.equal(reply.patch_attempted,false);
   assert.equal(reply.execution_authorized,false);
   assert.equal(reply.provider_http_status,null);
  `;
  execFileSync(process.execPath,['--input-type=module','--eval',script],{
   env:{HOME:home,PATH:process.env.PATH,NODE_OPTIONS:process.env.NODE_OPTIONS??''},timeout:5000
  });
 }finally{rmSync(home,{recursive:true,force:true});}
});
test('account pause executes a single fixture mutation and requires independent readback',async()=>{
 const {accountPause}=await import('./account-pause.mjs');
 let reads=0,sends=0;
 const r=await accountPause({trading_paused:true,expected_trading_paused:false},async()=>({trading_paused:++reads>1}),async()=>{++sends;return 200;},false,true);
 assert.equal(r.outcome,'PAUSED_CONFIRMED');assert.equal(r.after,true);assert.equal(r.patch_attempted,true);assert.equal(sends,1);assert.equal(reads,2);
 reads=0;
 const s=await accountPause({trading_paused:true,expected_trading_paused:false},async()=>{++reads;return {trading_paused:false};},async()=>{throw Error('timeout');},false,true);
 assert.equal(s.outcome,'WRITE_UNCERTAIN');assert.equal(s.after,null);assert.equal(reads,1);
});

test('account pause transport is fixed to official PATCH with no redirect or additional settings',async()=>{
 const {transportPauseOnly}=await import('./account-pause.mjs');
 let calls=0;
 const code=await transportPauseOnly('fixture-credential',async(url,o)=>{
  calls++;assert.equal(url,'https://api.simmer.markets/api/sdk/user/settings');
  assert.equal(o.method,'PATCH');assert.equal(o.redirect,'error');
  assert.deepEqual(JSON.parse(o.body),{trading_paused:true});
  assert.equal(o.headers.Authorization,'Bearer fixture-credential');
  return {status:204};
 });
 assert.equal(calls,1);assert.equal(code,204);
});

test('SIM evidence snapshot uses official venue filtering and keeps exact original wire decimals',async()=>{
 const {run}=await import('./extended.mjs');
 const market_id='11111111-1111-1111-1111-111111111111',agent='22222222-2222-2222-2222-222222222222';
 let calls=[];
 const r=await run('snapshot',{market_id},async(url,o)=>{
  calls.push(url.pathname);assert.equal(url.origin,'https://api.simmer.markets');assert.equal(o.method,'GET');assert.equal(o.redirect,'error');
  if(url.pathname==='/api/sdk/agents/me')return Response.json({agent_id:agent});
  assert.equal(url.searchParams.get('venue'),'sim');
  if(url.pathname==='/api/sdk/portfolio')
   return new Response('{"sim":{"balance":9999.123456789012345678,"pnl":0,"positions_count":1},"polymarket":{"balance":999}}');
  assert.equal(url.searchParams.get('status'),'active');
  return new Response('{"agent_id":"'+agent+'","positions":[{"venue":"sim","market_id":"'+market_id+'","shares_yes":0.001234567890123456789,"shares_no":0}]}');
 },'fixture');
 assert.deepEqual(calls.sort(),['/api/sdk/agents/me','/api/sdk/portfolio','/api/sdk/positions']);
 assert.equal(r.portfolio.balance_sim,'9999.123456789012345678');
 assert.equal(r.position.shares_yes,'0.001234567890123456789');
 assert.equal(r.position.shares_no,'0');assert.equal(r.atomic,false);assert.equal(r.execution_certified,false);
});
test('SIM active position observes absence without fabricating zero and rejects mixed-scope rows',async()=>{
 const {run}=await import('./extended.mjs');
 const market_id='11111111-1111-1111-1111-111111111111',agent='22222222-2222-2222-2222-222222222222';
 const fake=positions=>async url=>url.pathname==='/api/sdk/agents/me'?Response.json({agent_id:agent}):Response.json({agent_id:agent,positions});
 const empty=await run('positions',{market_id},fake([]),'fixture');
 assert.equal(empty.state,'NOT_OBSERVED');assert.equal(empty.shares_yes,null);
 await assert.rejects(run('positions',{market_id},fake([{venue:'polymarket',market_id,shares_yes:0,shares_no:0}]),'fixture'),{code:'READ_INVALID_RESPONSE'});
 await assert.rejects(call({mode:'LIVE',id:'local:sim_evidence_snapshot',args:{market_id}},never),{code:'LIVE_DISABLED'});
});

test('SIM receipt lookup searches one bounded authenticated history page and requests failed rows and preserves wire amounts',async()=>{
 const {run}=await import('./extended.mjs');
 const market_id='11111111-1111-1111-1111-111111111111',agent='22222222-2222-2222-2222-222222222222',trade_id='33333333-3333-3333-3333-333333333333';
 const fake=filled=>async(url,o)=>{
  assert.equal(o.method,'GET');
  if(url.pathname==='/api/sdk/agents/me')return Response.json({agent_id:agent});
  assert.equal(url.pathname,'/api/sdk/trades');assert.equal(url.searchParams.get('include_failed'),'true');
  assert.equal(url.searchParams.get('agent_id'),agent);assert.equal(url.searchParams.get('market_id'),market_id);
  assert.equal(url.searchParams.get('venue'),'sim');assert.equal(url.searchParams.has('trade_id'),false);
  return new Response(filled?'{"total":2,"trades":[{"id":"'+trade_id+'","agent_id":"'+agent+'","market_id":"'+market_id+'","venue":"sim","action":"sell","fill_status":"partial","shares":0.001234567890123456789,"proceeds":0.0007,"price":"0.501","fee":0}]}':'{"total":0,"trades":[]}');
 };
 const r=await run('history_evidence',{market_id,trade_id,limit:1},fake(true),'fixture');
 assert.equal(r.state,'OBSERVED_IN_HISTORY');assert.equal(r.row.shares,'0.001234567890123456789');
 assert.equal(r.row.proceeds,'0.0007');assert.equal(r.row.fee,'0');assert.equal(r.execution_certified,false);assert.equal(r.next_offset,1);
 assert.equal(r.include_failed_requested,true);assert.equal(r.limit,1);
 const absent=await run('history_evidence',{market_id,trade_id},fake(false),'fixture');
 assert.equal(absent.state,'NOT_OBSERVED_IN_PAGE');assert.equal(absent.row,null);assert.equal(absent.execution_certified,false);
 const failed=await run('history_evidence',{market_id,trade_id},async(url,o)=>url.pathname==='/api/sdk/agents/me'?
  Response.json({agent_id:agent}):Response.json({trades:[{id:trade_id,market_id,agent_id:agent,venue:'sim',fill_status:'failed',failure_category:'fixture_denial'}]}),'fixture');
 assert.equal(failed.row.fill_status,'failed');assert.equal(failed.row.failure_category,'fixture_denial');assert.equal(failed.row.shares,null);
 const other='44444444-4444-4444-4444-444444444444';
 for(const row of [{trade_id},{id:trade_id,trade_id:other},{id:trade_id,trade_id:null}]){
  await assert.rejects(run('history_evidence',{market_id,trade_id},async(url)=>url.pathname==='/api/sdk/agents/me'?
   Response.json({agent_id:agent}):Response.json({total:1,trades:[{...row,market_id,agent_id:agent,venue:'sim'}]}),'fixture'),
   /outside requested scope/,JSON.stringify(row));
 }
 const same=await run('history_evidence',{market_id,trade_id},async(url)=>url.pathname==='/api/sdk/agents/me'?
  Response.json({agent_id:agent}):Response.json({total:1,trades:[{id:trade_id,trade_id,market_id,agent_id:agent,venue:'sim'}]}),'fixture');
 assert.equal(same.state,'OBSERVED_IN_HISTORY');
 await assert.rejects(run('history_evidence',{market_id,trade_id},async(url)=>url.pathname==='/api/sdk/agents/me'?
  Response.json({agent_id:agent}):Response.json({total:2,trades:[{id:trade_id,market_id,agent_id:agent,venue:'sim'},{id:trade_id,market_id,agent_id:agent,venue:'sim'}]}),'fixture'),
  /outside requested scope/);
});

test('invocable-only discovery excludes undispatched keys and names local watchlist effects',async()=>{
 const {listOperations}=await import('./universal.mjs');
 const snapshot={version:1,operations:[
  {id:'mcp:simmer_trade',surface:'mcp',official:true},
  {id:'mcp:simmer_get_markets',surface:'mcp',official:true},
  {id:'rest:PATCH /api/sdk/user/settings',surface:'rest',official:true}
 ]};
 const all=listOperations(snapshot,{surface:'mcp',limit:10});
 assert.equal(all.total,2);assert.equal(all.invocable_count,1);
 const live=listOperations(snapshot,{surface:'mcp',invocable_only:true,limit:10});
 assert.deepEqual(live.rows.map(x=>x.id),['mcp:simmer_get_markets']);
 assert.equal(live.rows[0].effect,'PROVIDER_READ');
 const [watch]=listOperations(snapshot,{q:'stream_watch',invocable_only:true}).rows;
 assert.equal(watch.effect,'LOCAL_CONFIG_WRITE');assert.deepEqual(watch.required_args,['tokens','game_ids']);
 assert.throws(()=>listOperations(snapshot,{invocable_only:'true'}),{code:'INVALID_ARGUMENTS'});
});
test('descriptions give a structured SIM template only for actually invocable operations',()=>{
 const trade=describe({id:'mcp:simmer_trade',surface:'mcp',official:true});
 assert.equal(trade.invocation,undefined);assert.equal(trade.effect,'NOT_EXPOSED');
 const history=describe(localRows().find(x=>x.id==='local:sim_trade_history_evidence'));
 assert.equal(history.invocation.runner,'node');assert.equal(history.invocation.verb,'call');
 assert.deepEqual(history.invocation.request_template,{mode:'SIM',id:'local:sim_trade_history_evidence',args:{}});
 assert.deepEqual(history.invocation.required_args,['market_id','trade_id']);
});

test('command catalog lists exactly-one inputs and validates choices before dispatch',async()=>{
 const market=describe(localRows().find(x=>x.id==='local:polymarket_market'));
 assert.deepEqual(market.invocation.required_one_of,['slug','gamma_market_id']);
 await assert.rejects(call({mode:'SIM',id:market.id,args:{slug:'fixture',gamma_market_id:'123'}},never),{code:'INVALID_ARGUMENTS'});
 await assert.rejects(call({mode:'SIM',id:market.id,args:{}},never),{code:'INVALID_ARGUMENTS'});
 assert.equal(await call({mode:'SIM',id:market.id,args:{gamma_market_id:'123'}},async()=>true),true);
});
