"""Static contract/lint and executable policy model, never a gateway/runtime test."""
import argparse,csv,json,re
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from jsonschema import Draft202012Validator
V=Draft202012Validator
CHECKER=V.FORMAT_CHECKER
VERSION="2025-11-25"
def rows(p):
    with p.open(encoding="utf-8") as f:return list(csv.DictReader(f))
def read(p):return json.loads(p.read_bytes())
def valid(s,x):return V(s,format_checker=CHECKER).is_valid(x)
def wire(w,expected_id,output):
    if set(w)!={"jsonrpc","id","result"} or w["jsonrpc"]!="2.0" or type(w["id"]) not in (int,str) or w["id"]!=expected_id:return False
    r=w["result"]
    return (set(r)=={"content","structuredContent","isError"} and type(r["isError"]) is bool
            and isinstance(r["structuredContent"],dict) and valid(output,r["structuredContent"])
            and isinstance(r["content"],list) and bool(r["content"])
            and all(isinstance(c,dict) and set(c)=={"type","text"} and c["type"]=="text" and isinstance(c["text"],str) for c in r["content"])
            and (r["isError"]==("error" in r["structuredContent"])))
def call(w,name,schema):
    return (set(w)=={"jsonrpc","id","method","params"} and w["jsonrpc"]=="2.0" and type(w["id"]) in (int,str)
            and w["method"]=="tools/call" and set(w["params"])=={"name","arguments"} and w["params"]["name"]==name
            and isinstance(w["params"]["arguments"],dict) and valid(schema,w["params"]["arguments"]))
def protocol_error(w):
    return (set(w)=={"jsonrpc","id","error"} and w["jsonrpc"]=="2.0" and type(w["id"]) in (int,str,type(None))
            and set(w["error"])=={"code","message"} and type(w["error"]["code"]) is int and isinstance(w["error"]["message"],str))
def model(policy,context,event):
    """Test oracle only: context facts are hypothetical preverified inputs, never requested arguments."""
    if not all(context.get(key) is True for key in policy["mandatory_verified_predicates"]):return "DENY"
    if event=="same_key_different_intent":return "DENY_IDEMPOTENCY_CONFLICT"
    if event=="same_intent_replayed":return "RETURN_STORED_RECEIPT"
    if event=="ambiguous_commit":return "RECONCILE_READ_ONLY_NO_RETRY"
    if event=="new":return "RECORD_BEFORE_SEND"
    return "DENY"
def typed_semantic(v):
    cols={c["field_id"]:(c["kind"],c["unit"]) for c in v["columns"]}
    if len(cols)!=len(v["columns"]):return False
    if v["page"]["mode"]=="none" and v["page"]["next_cursor"] is not None:return False
    rs=v["records"]; ids={r["record_id"] for r in rs}
    if len(ids)!=len(rs):return False
    for r in rs:
        fs=r["fields"]; k={f["field_id"] for f in fs}
        if len(k)!=len(fs):return False
        for f in fs:
            if cols.get(f["field_id"])!=(f["kind"],f["unit"]):return False
    return True
def run(root,baseline):
    T={}
    for p in (root/"contracts/mcp").glob("tools-*.json"):
        for t in read(p):
            assert t["name"] not in T
            T[t["name"]]=t
    assert len(T)==137
    full=rows(root/"FULL_COVERAGE_MATRIX.csv"); canonical={r["capability_id"]:r for r in rows(root/"CANONICAL_CAPABILITIES.csv")}
    assert len(full)==545 and len(canonical)==137
    inventory=[r for r in full if r["record_kind"]=="INVENTORY"]
    assert len(inventory)==len({r["id"] for r in inventory})==367
    plans={r["id"]:r for r in rows(root/'PLAN_REQUIREMENTS_MATRIX.csv')}
    ext={r["id"]:r for r in rows(root/'MCP_EXTENSION_MATRIX.csv')}
    assert {r['id'] for r in inventory}==plans.keys()==ext.keys()
    cards=sorted((root/'roadmap/pr_specs').glob('PR*.md'))
    assert len(cards)==26
    deps={}; dep_text={}
    for ln in (root/"MASTER_ROADMAP.md").read_text().splitlines():
        p=re.match(r"^\| PR([0-9]+) · ([^|]+)",ln)
        if p:
            n=int(p[1]); nums=set(); dep_text[n]=p[2].strip()
            for item in p[2].strip().split('/'):
                q=re.search(r'(\d+)(?:[–-](\d+))?',item)
                if q: nums.update(range(int(q[1]),int(q[2] or q[1])+1))
            deps[n]=nums
    assert set(deps)==set(range(1,27)) and sum(map(len,deps.values()))==102
    assert all(all(k<n for k in q) for n,q in deps.items())
    for f in cards:
        n=int(f.stem[2:])
        assert f'- Dipendenze: {dep_text[n]}.' in f.read_text(), f.name
    cat=Counter(); findings=[]; totals=Counter()
    for name,t in T.items():
        key=t["capability_id"]; c=canonical[key]
        for k in ('inputSchema','outputSchema'):
            V.check_schema(t[k]); totals['schemas']+=1
        if t["outputSchema"].get("type")!="object":cat['MCP_ROOT_OBJECT']+=1
        if t["inputSchema"].get("type")!="object":cat['MCP_ROOT_INPUT']+=1
        assert t["owner"]==c["owner"] and c["tool_canonico"]==name
        ex=t["examples"]; args=ex["call"]["params"]["arguments"]
        assert call(ex["call"],name,t["inputSchema"])
        for x in ('success','error'):assert valid(t["outputSchema"],ex[x])
        totals['payload_examples']+=3
        if not all(x in ex and wire(ex[x],ex["call"]["id"],t["outputSchema"]) for x in ('wire_success','wire_error')):
            cat['CALL_TOOL_RESULT_ENVELOPE']+=1
        else: totals['result_envelopes']+=2
        q=t.get("execution_class")
        if not q:cat['EXECUTION_LANE_UNCLASSIFIED']+=1
        if q in {'REVIEW_NOT_EXECUTABLE','INTERNAL_NON_INVOKABLE'}:
            assert t['registration']=='DENY'
        if q=='LOCAL_NO_EGRESS':
            assert name=='sm_post_troubleshoot' and t['owner']=='PR14'
        if q=='READ_ONLY':
            assert all(x["method"] in {"GET","HEAD"} for x in t["upstream_contract"])
        if t["owner"]=="PR02" and t.get("pr02_discovery")=="PROPOSED_ALLOW":
            assert q=="READ_ONLY" and all(x["method"] in {"GET","HEAD"} for x in t["upstream_contract"])
        if t['owner']=='PR02' and name=='sm_post_troubleshoot':
            cat['POST_IN_READONLY_PR02']+=1
        broken=deepcopy(ex['success']);broken.update(source="local_fixture",provenance="provider")
        if valid(t['outputSchema'],broken):cat['FALSE_PROVIDER_PROVENANCE']+=1
        if not baseline:
            for change in ('wrong_id','error_bit','no_content','no_structured','wrong_version','result_and_error'):
                w=deepcopy(ex['wire_success'])
                if change=='wrong_id': w['id']='other'
                if change=='error_bit': w['result']['isError']=True
                if change=='no_content': del w['result']['content']
                if change=='no_structured': del w['result']['structuredContent']
                if change=='wrong_version':w['jsonrpc']='1.0'
                if change=='result_and_error':w['error']={"code":-32601,"message":"fixture"}
                assert not wire(w,ex['call']['id'],t['outputSchema']),name
                totals['wire_negative']+=1
            q0=deepcopy(ex['call']);q0['params']['name']='not_'+name
            assert not call(q0,name,t["inputSchema"]);totals['wire_negative']+=1
    for row in inventory:
        key=row["capability_canonica"]; oid=row["roadmap_pr"]
        if oid!=canonical[key]["owner"]: cat['OWNER_DRIFT']+=1
        assert plans[row['id']]['roadmap_pr']==ext[row['id']]['roadmap_pr']==oid
        doc=(root/'roadmap/pr_specs'/f'{oid}.md').read_text()
        assert row['id'] in doc, row['id']
    def should_reject(name,args,key):
        if valid(T[name]["inputSchema"],args):cat[key]+=1
        totals["negative_schema_cases"]+=1
    probes=[
      ('sm_sim_batch',{'payload':{'venue':'polymarket','trades':[]}},'LIVE_VENUE_OR_EMPTY_BATCH'),
      ('sm_post_positions_market_id_monitor',{'market_id':'fixture','payload':{'side':'yes'}},'MONITOR_IMPLICIT_LIVE'),
      ('sm_delete_positions_market_id_monitor',{'market_id':'fixture','side':'fixture'},'MONITOR_IMPLICIT_LIVE'),
      ('sm_patch_user_settings',{'payload':{'sdk_real_trading_enabled':True}},'REAL_SETTINGS'),
      ('sm_post_settings',{'payload':{'user_email':'fixture','sdk_real_trading_enabled':True}},'REAL_SETTINGS'),
      ('sm_delete_orders',{},'GLOBAL_CANCEL'),
      ('sm_sim_dutch_order',{'market_ids':['a','b'],'budget_sim':1,'venue':'sim','dry_run':False},'DUTCHING_NO_IDEMPOTENCY'),
      ('sm_sim_close_position',{'market_id':'a','side':'yes','shares':1,'close_all':False,'dry_run':False,'idempotency_key':'a'},'CASHOUT_NO_SIM_FENCE'),
      ('sm_post_troubleshoot',{'payload':{'conversation':[{'key':'sensitive_fixture'}]}},'RAW_DIAGNOSTIC_BODY'),
      ('sm_webhook_register',{'payload':{'url':'https://example.invalid','events':[]}},'RAW_WEBHOOK_DESTINATION'),
      ('sm_alert_create',{'payload':{'market_id':'fixture','side':'yes','condition':'above','threshold':1,'webhook_url':'https://example.invalid'}},'RAW_WEBHOOK_DESTINATION'),
      ('sm_post_webhooks_test',{},'UNSCOPED_WEBHOOK_BROADCAST'),
      ('sm_post_copytrading_execute',{'payload':{'wallets':[]}},'COPYTRADING_RELAY'),
      ('sm_delete_markets_market_id_orders',{'market_id':'fixture'},'UNSCOPED_MARKET_CANCEL'),
      ('sm_get_trades',{'venue':'all'},'CROSS_VENUE_READ'),
    ]
    for p in probes: should_reject(*p)
    order=T['sm_sim_order']; bogus=deepcopy(order['examples']['success'])
    bogus.update(status='ok',complete=True)
    if baseline:
        bogus['data'].update(state='unknown',reconciliation='mismatch',trade_id=None)
    else:
        bogus['data'].update(state='preview',reconciliation='not_applicable',receipt_ref=None)
    if valid(order['outputSchema'],bogus):cat['SIM_RESPONSE_CONTRADICTION']+=1
    for n in ('sm_briefing','sm_portfolio'):
        x=deepcopy(T[n]['examples']['success']);x.update(status='ok',complete=True)
        if n=='sm_portfolio': x['data']['sim']=None
        if valid(T[n]['outputSchema'],x):cat['INCOMPLETE_PROJECTION_AS_COMPLETE']+=1
        totals['negative_schema_cases']+=1
    h=read(root/"contracts/mcp/result-reader.proposal.json")
    if baseline:
        if h["outputSchema"].get("oneOf") is None:cat['TYPED_READER_NO_ERROR']+=1
    if not baseline:
        policy=read(root/'contracts/mcp/EXECUTION_POLICY_V31.json')
        assert policy['default']=='DENY' and policy['currency']=='SIM' and not policy['pr02']['allow_any_mutation']
        assert set(policy['pr02']['discovery']) == {n for n,t in T.items() if t.get('pr02_discovery')=='PROPOSED_ALLOW'}
        assert all(T[n]['execution_class']=='READ_ONLY' and T[n]['owner']=='PR02' for n in policy['pr02']['discovery'])
        assert set(policy['sim_write_dispatch'])==set(policy['sim_write_tools'])
        assert not {r for v in policy['sim_write_dispatch'].values() for r in v['eligible_routes']} & set(policy['never_relay'])
        live={t['name'] for t in T.values() if t.get('execution_class')=='SIM_WRITE_AUTH_GATED'}
        assert live==set(policy['sim_write_tools'])
        for name in live:
            case=T[name]['examples']['call']['params']['arguments']
            for field in ('venue','idempotency_key','dry_run'):
                x=deepcopy(case);del x[field];should_reject(name,x,'SIM_REQUIRED_FIELD_MISSING')
            for venue in policy['denied_modes']:
                should_reject(name,dict(case,venue=venue),'SIM_ROUTE_ACCEPTS_REAL')
            for key in ('wallet','owner','provider_url'):
                should_reject(name,dict(case,**{key:'fixture'}),'SIM_UNKNOWN_FIELD')
        for tool,field in [('sm_sim_order','amount'),('sm_sim_dutch_order','budget_sim'),('sm_sim_close_position','shares')]:
            case=T[tool]['examples']['call']['params']['arguments']
            for x in (0,-1,'0','-1','1e-6','NaN','Infinity','1,25'):
                should_reject(tool,dict(case,**{field:x}),'BAD_UNIT_OR_PRECISION')
            assert Decimal(case[field])>0
        batch=deepcopy(T['sm_sim_batch']['examples']['call']['params']['arguments'])
        for i in [[],[dict(batch['trades'][0],venue='live')]]:
            should_reject('sm_sim_batch',dict(batch,trades=i),'INVALID_BATCH')
        # Synthetic semantic results: wire-valid fills have receipts and matching units.
        good=deepcopy(order['examples']['success'])
        good.update(status='ok',complete=True)
        gd=good['data'];gd.update(state='filled',receipt_ref='fixture-receipt',reconciliation='confirmed')
        gd['legs'][0].update(state='filled',receipt_ref='fixture-leg-receipt',filled_shares='1.25',fill_price='0.8')
        assert valid(order['outputSchema'],good);totals['semantic_positive']+=1
        for bad in ('wrong_currency','bad_price','zero_fill','no_receipt','unreconciled'):
            x=deepcopy(good)
            if bad=='wrong_currency':x['data']['currency']='USD'
            if bad=='bad_price':x['data']['legs'][0]['fill_price']='1.1'
            if bad=='zero_fill':x['data']['legs'][0]['filled_shares']='0'
            if bad=='no_receipt':x['data']['receipt_ref']=None
            if bad=='unreconciled':x['data']['reconciliation']='pending'
            assert not valid(order['outputSchema'],x),bad
            totals['negative_schema_cases']+=1
        yes={key:True for key in policy['mandatory_verified_predicates']}
        for key in yes:
            assert model(policy,dict(yes,**{key:False}),'new')=='DENY'
            assert model(policy,{k:v for k,v in yes.items() if k!=key},'new')=='DENY'
            totals['policy_denials']+=2
        for event,expected in policy['states'].items():
            if event in ('new','same_intent_replayed','same_key_different_intent','ambiguous_commit'):
                assert model(policy,yes,event)==expected
                totals['policy_transitions']+=1
        assert protocol_error({'jsonrpc':'2.0','id':1,'error':{'code':-32601,'message':'fixture'}})
        assert not protocol_error({'jsonrpc':'2.0','id':1,'error':{'code':-32601,'message':'fixture'},'result':{}})
        totals['wire_negative']+=1
        assert h['outputSchema']['type']=='object'
        for key in ('output','error'):assert valid(h['outputSchema'],h['examples'][key])
        assert all(wire(h['examples'][key],1,h['outputSchema']) for key in ('wire_output','wire_error'))
        hf=h['examples']['output'];assert typed_semantic(hf)
        for violation in ('unknown_field','duplicate_field','wrong_kind','wrong_unit','impossible_cursor','duplicate_row'):
            v=deepcopy(hf);fields=v['records'][0]['fields'];f=fields[0]
            if violation=='unknown_field':f['field_id']='unlisted'
            if violation=='duplicate_field':fields.append(deepcopy(f))
            if violation=='wrong_kind':f['kind']='string'
            if violation=='wrong_unit':f['unit']='USD'
            if violation=='impossible_cursor':v['page']['next_cursor']='stale-cursor'
            if violation=='duplicate_row':v['records'].append(deepcopy(v['records'][0]))
            assert not typed_semantic(v)
            totals['typed_semantic_negative']+=1
    print(json.dumps({'protocol':VERSION,'contracts':len(T),'cards':len(cards),'edges':sum(map(len,deps.values())),
      'inventory':len(inventory),'findings':dict(cat),'checks':dict(totals),'runtime':'NOT_RUN'},ensure_ascii=False,sort_keys=True))
    return cat
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--expect-defects',action='store_true');a=p.parse_args()
    f=run(a.root,a.expect_defects)
    if a.expect_defects:
        mandatory={'MCP_ROOT_OBJECT','CALL_TOOL_RESULT_ENVELOPE','POST_IN_READONLY_PR02','FALSE_PROVIDER_PROVENANCE','OWNER_DRIFT','LIVE_VENUE_OR_EMPTY_BATCH','REAL_SETTINGS','GLOBAL_CANCEL','DUTCHING_NO_IDEMPOTENCY','CASHOUT_NO_SIM_FENCE','TYPED_READER_NO_ERROR','RAW_WEBHOOK_DESTINATION','UNSCOPED_WEBHOOK_BROADCAST','COPYTRADING_RELAY'}
        assert mandatory<=f.keys(), mandatory-f.keys()
    else:assert not f,f
if __name__=='__main__':main()
