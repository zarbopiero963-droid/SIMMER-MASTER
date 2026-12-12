import test from 'node:test';
import assert from 'node:assert/strict';
import {prepareNativeSimFixture,nativeSimFixture} from './native-sim-trade-fixture.mjs';

const market_id='11111111-1111-1111-1111-111111111111';
const buy={mode:'SIM',venue:'sim',market_id,side:'yes',action:'buy',quantity:'1.250'};
const sell={...buy,side:'no',action:'sell',quantity:'0.125'};
const envelope=r=>({content:[{type:'text',text:'Trade result:\n'+JSON.stringify(r)}]});
const receipt=(x,changes={})=>envelope({success:true,trade_id:'fixture-id',market_id:x.market_id,
  venue:x.venue,side:x.side,action:x.action,fill_status:'filled',
  [x.action==='buy'?'shares_bought':'shares_sold']:'0.125',...changes});

test('native BUY and SELL wire fields are exact and mutually exclusive',()=>{
 const b=prepareNativeSimFixture(buy),s=prepareNativeSimFixture(sell);
 assert.deepEqual(b.args,{market_id,venue:'sim',side:'yes',action:'buy',dry_run:false,amount:1.25});
 assert.deepEqual(s.args,{market_id,venue:'sim',side:'no',action:'sell',dry_run:false,shares:.125});
 assert.equal(s.execution,'NOT_EXECUTABLE');
 assert.equal(s.reason,'NATIVE_IDEMPOTENCY_NOT_FORWARDED');
 assert.equal(Object.hasOwn(s.args,'idempotency_key'),false);
});
test('wire JSON exponent notation is compared as decimal',()=>{
 assert.equal(JSON.stringify(prepareNativeSimFixture({...buy,quantity:'0.0000001'}).args.amount),'1e-7');
 assert.equal(JSON.stringify(prepareNativeSimFixture({...buy,quantity:'1000000000000000000000'}).args.amount),'1e+21');
 for(const v of ['0.10000000000000001','9007199254740993'])
  assert.throws(()=>prepareNativeSimFixture({...buy,quantity:v}),{code:'WIRE_PRECISION_LOSS'});
});
test('wrong venue or extra parameters never dispatch',()=>{
 const f=nativeSimFixture();
 for(const x of [{...buy,mode:'LIVE'},{...buy,venue:'polymarket'},
   {...buy,dry_run:true},{...buy,idempotency_key:'sample'},{...buy,quantity:1.25},{...buy,quantity:'0'}])
   assert.throws(()=>f.dispatch(x));
 assert.equal(f.dispatches,0);
});
test('a matched fill remains unreconciled and cannot be replayed',()=>{
 const f=nativeSimFixture(receipt(sell));
 const r=f.dispatch(sell);
 assert.equal(r.state,'FILLED_UNRECONCILED');assert.equal(r.shares,'0.125');
 assert.equal(r.order_sent,false);assert.equal(r.provider_attested,false);
 assert.equal(f.dispatches,1);
 assert.throws(()=>f.dispatch(sell),{code:'FIXTURE_REPLAY_BLOCKED'});
 assert.equal(f.dispatches,1);
});
test('partial sell and incorrect filled/partial bounds',()=>{
 assert.equal(nativeSimFixture(receipt(sell,{fill_status:'partial',shares_sold:'0.075'})).dispatch(sell).state,
  'PARTIAL_UNRECONCILED');
 for(const changes of [{fill_status:'partial',shares_sold:'0.125'},{shares_sold:'0.13'},
   {shares_sold:'0.124'},{shares_sold:.125},{shares_sold:undefined}])
   assert.equal(nativeSimFixture(receipt(sell,changes)).dispatch(sell).state,'AMBIGUOUS_NO_RETRY');
});
test('scope mismatch or missing scope is ambiguous despite native success',()=>{
 for(const changes of [{market_id:'different'},{venue:'polymarket'},{venue:undefined},{side:'yes'},{action:'buy'}])
   assert.equal(nativeSimFixture(receipt(sell,changes)).dispatch(sell).state,'AMBIGUOUS_NO_RETRY');
});
test('pending is not a fill; transport error and malformed response never retry',()=>{
 assert.equal(nativeSimFixture(receipt(buy,{fill_status:'submitted'})).dispatch(buy).state,'PENDING_UNRECONCILED');
 for(const reply of [undefined,{isError:true},{content:[{type:'text',text:'Trade result:\n{' }]}]){
  const f=nativeSimFixture(reply);
  assert.equal(f.dispatch(buy).state,'AMBIGUOUS_NO_RETRY');
  assert.throws(()=>f.dispatch(buy),{code:'FIXTURE_REPLAY_BLOCKED'});
  assert.equal(f.dispatches,1);
 }
});
