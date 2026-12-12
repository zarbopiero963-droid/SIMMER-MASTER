"""Cross-check source-page coverage across the guide, REST, and SDK/MCP audits."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

def read(path):
 with path.open(encoding='utf-8',newline='') as f:
  return list(csv.DictReader(f))

def merge(root, guides, rest, sdk):
 base=read(root/'MASTER_DOCUMENT_SOURCES.csv')
 ids={r['source_url']:r for r in base}
 if len(ids)!=len(base):raise ValueError('duplicate archived source URL')
 grouped=defaultdict(list)
 pending=set()
 for r in read(guides/'GENERAL_GUIDE_CLAIMS.csv'):
  row=(r['source_index_page'],r['claim_id'],r['provenance'])
  if r['disposition']=='REVIEW_REQUIRED':pending.add(r['claim_id']);continue
  grouped[row[0]].append(('GENERAL_GUIDES',row[1],row[2]))
 delta=read(guides/'GENERAL_GUIDE_REVIEW_87_DELTA.csv')
 if {r['supersedes_claim_id'] for r in delta}!=pending:
  raise ValueError('guide pending set differs from precise reviewed delta')
 for r in delta+read(guides/'GENERAL_GUIDE_ADDITIONAL_PAGES.csv'):
  grouped[r['source_index_page']].append(('GENERAL_GUIDES',r['claim_id'],r['provenance']))
 for r in read(rest):
  grouped[r['doc_url']].append(('API_REFERENCE',r['primary_id'] or 'SUPPORT_DOC',r['relation']))
 for r in read(sdk):
  grouped[r['official_url']].append(('SDK_MCP',r['section_id'],r['review_state']))
 if set(grouped)!=set(ids):
  raise ValueError('page sets differ: missing '+str(sorted(set(ids)-set(grouped)))+
                   ' extra '+str(sorted(set(grouped)-set(ids))))
 out=[]
 for url,r in sorted(ids.items()):
  claims=grouped[url]
  kind={k for k,_,_ in claims}
  if len(kind)!=1:raise ValueError(f'overlapping page owners: {url}')
  states=sorted({s for _,_,s in claims if s})
  limit='SELECTED_CHANGELOG_SCOPE' if url.endswith('/changelog.md') else (
   'COLLISION_RECOVERED_OFFICIAL_PAGE_AND_BUNDLE_REFERENCE' if r['archive_mode'].startswith('VERIFIED_SNAPSHOT') else (
    'DOCUMENTARY_MAPPINGS_ONLY_NOT_RUNTIME' ))
  out.append({'document_id':r['source_id'],'source_url':url,'source_surface':next(iter(kind)),
              'source_digest':r['original_page_sha256'],'claim_rows':len(claims),
              'claim_scope':limit,'classification_values':' | '.join(states),
              'raw_reference_ids':' | '.join(sorted({ref for _,ref,_ in claims if ref})),
              'implementation_or_certification_claim':'NONE'})
 summary={'archived_pages_covered':len(out),'page_lanes':dict(Counter(x['source_surface'] for x in out)),
          'claim_rows_by_lane':dict(Counter(k for v in grouped.values() for k,_,_ in v)),
          'cross_lane_page_duplicates':0,'uncovered_pages':0,'ecosystem_unique_feature_total':None}
 return out,summary

def main():
 p=argparse.ArgumentParser(description=__doc__)
 d=Path('evidence/provider-coverage-20261209')
 p.add_argument('--evidence',type=Path,default=d)
 p.add_argument('--guides',type=Path)
 p.add_argument('--rest',type=Path)
 p.add_argument('--sdk',type=Path)
 p.add_argument('--summary',action='store_true')
 a=p.parse_args()
 rows,summary=merge(a.evidence,a.guides or a.evidence,
       a.rest or a.evidence/'API_REFERENCE_PAGE_CROSSWALK.csv',
       a.sdk or a.evidence/'SDK_MCP_DOCUMENT_SECTIONS_56.csv')
 if a.summary: print(json.dumps(summary,sort_keys=True));return
 w=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)

if __name__=='__main__':main()
