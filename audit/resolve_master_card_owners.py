import csv,json,re,sys
from collections import Counter,defaultdict
from pathlib import Path
src, rest, sdk, out=map(Path,sys.argv[1:5])
def read(path):
 with path.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def write(path,rows):
 with path.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f, fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
baseline={r['feature_id']:r for r in read(src/'MASTER_CAPABILITY_MATRIX.csv')}
seed={r['feature_id']:r for r in read(src/'MASTER_CARDS_SEED.csv')}
expected={k for k,r in baseline.items() if r['owner_status']=='CONFLICT_REVIEW'}
manual={
 'CAP-ALERT-CREATE':('PR-17','Provider alert lifecycle is an advanced integration; not equivalent to a Reactor signal.'),
 'CAP-ALERT-LIST':('PR-17','Provider alert lifecycle and authenticated list scope.'),
 'CAP-BRIEFING':('PR-22','Operational heartbeat briefing and schedule; effecting GET remains denied; risk and entitlement are contributors.'),
 'CAP-DELETE-ALERTS-ALERT-ID':('PR-17','Provider alert lifecycle; destructive capabilities remain review-only under existing rules.'),
 'CAP-DELETE-WEBHOOKS-WEBHOOK-ID':('PR-17','Advanced provider webhook lifecycle, separate from Reactor; deletion not authorized here.'),
 'CAP-GET-ALERTS-TRIGGERED':('PR-17','Provider-triggered alert queries; no equivalence with Reactor ACK.'),
 'CAP-POST-TROUBLESHOOT':('PR-19','Gateway diagnostic boundary and distinct native unsupported provider dispatch; PR-04 and 17 contribute.'),
 'CAP-POST-WEBHOOKS-TEST':('PR-17','Provider webhook lifecycle test may contact configured destination; do not invoke.'),
 'CAP-WEBHOOK-LIST':('PR-17','Provider webhook read lifecycle; never infer permission from a local adapter.'),
 'CAP-WEBHOOK-REGISTER':('PR-17','Provider webhook lifecycle, including destination consent; no live registration.')
}
decisions={}
def add(id,card,reason,origin):
 if id in decisions or id not in expected or not re.fullmatch(r'PR-(0[1-9]|1[0-9]|2[0-6])',card):
  raise ValueError(f'Bad/duplicate conflict disposition: {id}, {card}')
 decisions[id]={'feature_id':id,'owner_card':card,'rationale':reason,'decision_source':origin,
                'scope':'ACCOUNTABILITY_ONLY_NO_SEMANTIC_OR_CERTIFICATION_PROMOTION'}
for r in read(rest):
 add(r['id'],r['owner_card'],r['rationale'],'REST_CONFLICT_OWNERS')
for r in read(sdk):
 add(r['legacy_id'],r['owner_pr88'],r['semantic_title']+'; '+r['remaining_limitation'],'SDK_MCP_OWNER_DISPOSITION')
for k,(card,reason) in manual.items():add(k,card,reason,'MASTER_CARD_SCOPE_REVIEW')
if set(decisions)!=expected or len(seed)!=13 or set(seed)&set(decisions):
 raise ValueError('incomplete conflict coverage or conflicting seed')
write(out/'MASTER_OWNER_DECISIONS.csv',[decisions[k] for k in sorted(decisions)])
owners={**seed,**{k:{'feature_id':k,'owner_card':v['owner_card'],'scope':v['scope']} for k,v in decisions.items()}}
write(out/'MASTER_CARDS_SEED.csv',[owners[k] for k in sorted(owners)])
by=defaultdict(lambda:{'confirmed':[],'proposed':[]})
for k,r in baseline.items():
 if k in owners:
  by[owners[k]['owner_card']]['confirmed'].append(k)
 else:
  c=r['proposed_owner_cards']
  if not re.fullmatch(r'PR-(0[1-9]|1[0-9]|2[0-6])',c):
   raise ValueError(f'Group without single owner candidate: {k}')
  by[c]['proposed'].append(k)
lines=['# Assegnazioni per scheda #88','',
       '137 gruppi di partenza: 65 assegnazioni di governo e 72 proprietari unici ancora proposti.',
       'Nessuna capacità nuova o certificazione viene registrata con questa tabella. Una scheda senza ID',
       'diretto resta responsabile del proprio lavoro trasversale. Le scissioni semantiche restano proposte.','']
for i in range(1,27):
 card=f'PR-{i:02}';d=by[card]
 lines.extend([f'### {card}','',
               '**Assegnati:** '+(' · '.join(sorted(d['confirmed'])) or 'nessun gruppo diretto')+'.','',
               '**Proposti:** '+(' · '.join(sorted(d['proposed'])) or 'nessun gruppo diretto')+'.',''])
(out/'MASTER_CARD_ASSIGNMENTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
(out/'counts.json').write_text(json.dumps({k:{a:len(v) for a,v in x.items()} for k,x in sorted(by.items())})+'\n')
print(json.dumps({'resolved_owner_conflicts':len(decisions),'ownerless_before':11,'ownerless_after':0,'confirmed_routing':len(owners),'proposed_single_owner':len(baseline)-len(owners),'groups':len(baseline),'card_sections':26}))
