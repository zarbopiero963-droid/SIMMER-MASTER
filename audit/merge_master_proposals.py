"""Consolidate proposed feature identities without promoting candidates."""
import argparse
from collections import defaultdict, Counter
import csv
import json
from pathlib import Path
import sys

EVIDENCE = Path('evidence/provider-coverage-20261209')
def read(path):
 with path.open(encoding='utf-8',newline='') as f:
  return list(csv.DictReader(f))

def merge(root, d):
 guide_names=['GENERAL_GUIDE_ORIGINAL_21_SEMANTIC_REVIEW.csv','GENERAL_GUIDE_ADDED_3_SEMANTIC_REVIEW.csv']
 guide=[(name,r) for name in guide_names for r in read(d/name)]
 candidate=defaultdict(list)
 legacy={r['capability_id'] for r in read(root/'CANONICAL_CAPABILITIES.csv')}
 for n,r in guide:
  candidate[r['proposed_id']].append((n,r['decision'],r['canonical_alias_if_evidenced'],r['owner_card'],r['scope_state']))
 sdk='SDK_SEMANTIC_SPLIT_REVIEW.csv'
 for r in read(d/sdk):
  if r['disposition']=='NEW_SEMANTIC_CANDIDATE':
   candidate[r['proposed_semantic_id']].append((sdk,'RETAIN_AS_DISTINCT','',r['owner_pr88'],r['evidence_state']))
 rest='REST_CAP_CONFLICT_DECISIONS.csv'
 for r in read(d/rest):
  if r['proposed_stable_id'] and r['proposed_stable_id']!=r['legacy_cap_id'] and r['proposed_stable_id'] not in legacy:
   candidate[r['proposed_stable_id']].append((rest,'RETAIN_AS_DISTINCT','',r['functional_owner_88'],r['evidence_relation']))
 out=[]
 for key,rows in sorted(candidate.items()):
  states={r[1] for r in rows}
  aliases={r[2] for r in rows if r[2]}
  owners={r[3] for r in rows}
  if 'FOLD' in states and (len(aliases)!=1 or not aliases <= (set(candidate)|legacy)):
   raise ValueError(f'Unresolved fold target {key}: {aliases}')
  if len(states)>1 or len(owners)>1:
   verdict='CROSS_SOURCE_REVIEW_REQUIRED'
  else:
   verdict=next(iter(states))
  out.append({'candidate_id':key,'decision':verdict,'proposed_owner_cards':' | '.join(sorted(owners)),
              'fold_target':' | '.join(sorted(aliases)),'evidence_files':' | '.join(sorted({r[0] for r in rows})),
              'status_detail':' | '.join(sorted({r[4] for r in rows if r[4]})),
              'included_in_final_total':'NO','implementation_or_certification_claim':'NONE'})
 summary={'original_guides':dict(Counter(r['decision'] for n,r in guide if n==guide_names[0])),
          'additional_guides':dict(Counter(r['decision'] for n,r in guide if n==guide_names[1])),
          'consolidated_dispositions':dict(Counter(r['decision'] for r in out)),
          'final_ecosystem_unique_total':None}
 return out,summary

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--root',type=Path,default=Path('.'))
 parser.add_argument('--artifacts',type=Path)
 parser.add_argument('--summary',action='store_true')
 a=parser.parse_args()
 out,stats=merge(a.root,a.artifacts or a.root/EVIDENCE)
 if a.summary: print(json.dumps(stats,sort_keys=True));return
 w=csv.DictWriter(sys.stdout,fieldnames=list(out[0]),lineterminator='\n');w.writeheader();w.writerows(out)

if __name__=='__main__':main()
