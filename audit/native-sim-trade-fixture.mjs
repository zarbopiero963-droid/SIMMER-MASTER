// Audit-only fixture boundary for official Simmer MCP 3.5.13.
// No imports, credentials, real transport, live runtime registration or retry.
const decimal = /^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const plain = x => !!x && Object.getPrototypeOf(x) === Object.prototype;
const fail = code => { throw Object.assign(new Error(code), { code }); };
const canonical = s => s.includes('.') ? s.replace(/0+$/, '').replace(/\.$/, '') : s;
function expandedNumeral(n) {
  const serialized = JSON.stringify(n);
  const [mantissa, exponent] = serialized.toLowerCase().split('e');
  if (exponent === undefined) return canonical(mantissa);
  const [whole, fraction=''] = mantissa.split('.');
  const digits=whole+fraction, point=whole.length+Number(exponent);
  return canonical(point<=0?'0.'+'0'.repeat(-point)+digits:
    point>=digits.length?digits+'0'.repeat(point-digits.length):digits.slice(0,point)+'.'+digits.slice(point));
}
function quantity(s) {
  if(typeof s!=='string'||s.length>100||!decimal.test(s)||canonical(s)==='0')fail('INVALID_DECIMAL');
  const wire=Number(s);
  // Compare exact JSON wire values, not the floating-point binary representation.
  if(!Number.isFinite(wire)||wire<=0||expandedNumeral(wire)!==canonical(s))fail('WIRE_PRECISION_LOSS');
  return wire;
}
function compare(a,b) {
  const [ai,af='']=canonical(a).split('.');
  const [bi,bf='']=canonical(b).split('.');
  if(ai.length!==bi.length)return Math.sign(ai.length-bi.length);
  if(ai!==bi)return ai<bi?-1:1;
  const scale=Math.max(af.length,bf.length), ax=af.padEnd(scale,'0'), bx=bf.padEnd(scale,'0');
  return ax===bx?0:ax<bx?-1:1;
}
export function prepareNativeSimFixture(input) {
  if(!plain(input)||Object.keys(input).length!==6||!['mode','venue','market_id','side','action','quantity']
    .every(k=>Object.hasOwn(input,k))||input.mode!=='SIM'||input.venue!=='sim'||
    typeof input.market_id!=='string'||!uuid.test(input.market_id)||
    !['yes','no'].includes(input.side)||!['buy','sell'].includes(input.action))fail('INVALID_SIM_INTENT');
  const key=input.action==='buy'?'amount':'shares';
  const args=Object.freeze({market_id:input.market_id,side:input.side,action:input.action,
    venue:'sim',dry_run:false,[key]:quantity(input.quantity)});
  return Object.freeze({tool:'simmer_trade',args,requested:canonical(input.quantity),
    execution:'NOT_EXECUTABLE',reason:'NATIVE_IDEMPOTENCY_NOT_FORWARDED'});
}
function ambiguous(reason) { return {state:'AMBIGUOUS_NO_RETRY', reason}; }
function parseReceipt(plan,reply) {
  if (!plain(reply)||reply.isError!==undefined&&reply.isError!==false||!Array.isArray(reply.content)||
    reply.content.length!==1||reply.content[0]?.type!=='text'||
    typeof reply.content[0].text!=='string'||reply.content[0].text.length>16384||
    !reply.content[0].text.startsWith('Trade result:\n'))return ambiguous('UNATTESTED_NATIVE_REPLY');
  let r;
  try { r=JSON.parse(reply.content[0].text.slice('Trade result:\n'.length)); }
  catch { return ambiguous('INVALID_RECEIPT_JSON'); }
  const a=plan.args;
  if(!plain(r)||r.success!==true||typeof r.trade_id!=='string'||!r.trade_id||
    r.venue!==a.venue||r.market_id!==a.market_id||r.side!==a.side||r.action!==a.action)
    return ambiguous('RECEIPT_SCOPE_OR_SUCCESS_UNATTESTED');
  if(r.fill_status==='submitted'||r.fill_status==='pending')return {state:'PENDING_UNRECONCILED'};
  if(!['partial','filled'].includes(r.fill_status))return ambiguous('UNKNOWN_FILL_STATUS');
  // Refuse to infer executed shares from alternate fields or from the request.
  const share=r[a.action==='sell'?'shares_sold':'shares_bought'];
  if(typeof share!=='string'||share.length>100||!decimal.test(share)||canonical(share)==='0')
    return ambiguous('EXECUTED_SHARES_UNATTESTED');
  if(a.action==='sell'){
    const c=compare(share,plan.requested);
    if((r.fill_status==='partial'&&c>=0)||(r.fill_status==='filled'&&c!==0))
      return ambiguous('SELL_SHARE_MISMATCH');
  }
  return {state:r.fill_status==='partial'?'PARTIAL_UNRECONCILED':'FILLED_UNRECONCILED',
    shares:canonical(share)};
}
export function nativeSimFixture(reply) {
  // Plain JSON copy: the harness has no callable transport parameter.
  const snapshot=reply===undefined?undefined:structuredClone(reply);
  let dispatches=0;
  return Object.freeze({
    get dispatches(){return dispatches;},
    dispatch(input){
      if(dispatches!==0)fail('FIXTURE_REPLAY_BLOCKED');
      const plan=prepareNativeSimFixture(input);
      dispatches++;
      return Object.freeze({...parseReceipt(plan,snapshot),dispatches,
        wire:plan.args,execution:plan.execution,reason_if_enabled:plan.reason,
        order_sent:false,provider_attested:false});
    },
  });
}
