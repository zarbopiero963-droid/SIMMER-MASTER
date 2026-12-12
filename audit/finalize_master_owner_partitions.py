"""Apply two reviewed #88 owner partitions without changing capability semantics."""
import argparse,csv,json,re,sys
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path

MATRIX_DIGEST='a912ad0a187ab5a14d5f1fc7c7f24efedb24e50e6b9795729af46c3ccf79fa03'
OWNER_A_DIGEST='220c6ffd3bb420eac5fa4a29b6a0c6270e2666c47d12ddf7b1d94c4e7929cc28'
OWNER_B_DIGEST='3a6e0775a89c3556fe5066bb4223d515912cc3356735ad87a1d95d23b7be8ee9'
def load(path,digest=None):
 if digest and sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError(f'wrong input bytes: {path.name}')
 with path.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def indexed(rows,k):
 result={}
 for row in rows:
  if not row[k] or row[k] in result:raise ValueError('empty or duplicate ID '+row[k])
  result[row[k]]=row
 return result
def write(p,rows):
 with p.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for flag in ('matrix','seed','first','second','output'):p.add_argument('--'+flag,type=Path,required=True)
 a=p.parse_args()
 m=indexed(load(a.matrix,MATRIX_DIGEST),'feature_id')
 seeds=indexed(load(a.seed),'feature_id')
 first=indexed(load(a.first,OWNER_A_DIGEST),'id')
 second=indexed(load(a.second,OWNER_B_DIGEST),'id')
 pending=sorted(k for k,r in m.items() if r['owner_status']=='PROPOSED_NOT_CONFIRMED')
 if len(pending)!=72 or sorted(first)!=pending[:36] or sorted(second)!=pending[36:]:
  raise ValueError('partition coverage does not match exact 36/36 slices')
 if set(seeds)!={k for k,r in m.items() if r['owner_status']=='PINNED_SEED_OWNER'}:
  raise ValueError('prior owner set mismatch')
 decisions={**first,**second}
 by=defaultdict(list)
 changes=0
 for k,row in sorted(m.items()):
  if k in decisions:
   rev=decisions[k]
   owner=rev['final_owner']
   if rev['old_candidate_owner']!=row['proposed_owner_cards'] or not rev['rationale'].strip() or not rev['evidence'].strip():
    raise ValueError('owner evidence insufficient: '+k)
   changes += owner!=rev['old_candidate_owner']
   seeds[k]={'feature_id':k,'owner_card':owner,'scope':'REVIEWED_ACCOUNTABILITY_ONLY'}
   row['confirmed_seed_owner']=owner
   row['owner_status']='PINNED_SEED_OWNER'
  else:
   owner=seeds[k]['owner_card']
   if owner!=row['confirmed_seed_owner']:raise ValueError('prior owner changed: '+k)
  if not re.fullmatch(r'PR-(0[1-9]|1\d|2[0-6])',owner):raise ValueError('invalid owner card')
  by[owner].append(k)
 a.output.mkdir(parents=True,exist_ok=True)
 write(a.output/'MASTER_CARDS_SEED.csv',[seeds[k] for k in sorted(seeds)])
 write(a.output/'MASTER_CAPABILITY_MATRIX.csv',[m[k] for k in sorted(m)])
 lines=['# Responsabilità per scheda #88','',
  '137 gruppi di partenza, 137 responsabili. Si tratta di assegnazioni di governo;',
  'non risolvono equivalenze semantiche, non includono nuovi candidati e non promuovono prove.','']
 by_card={}
 for i in range(1,27):
  c=f'PR-{i:02}';by_card[c]=len(by[c])
  lines.extend([f'### {c}','', '**Assegnati:** '+(' · '.join(sorted(by[c])) or 'nessun gruppo diretto / scheda trasversale')+'.',''])
 (a.output/'MASTER_CARD_ASSIGNMENTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 print(json.dumps({'existing_groups_assigned':len(seeds),'reviewed_this_pass':len(decisions),'owner_changed':changes,
   'owner_kept':len(decisions)-changes,'ownerless_existing_groups':0,'unresolved_owner_conflicts':0,
   'final_unique_feature_total':None,'by_card':by_card},sort_keys=True))
if __name__=='__main__':main()
