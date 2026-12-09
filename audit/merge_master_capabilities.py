"""Roll parallel documentary traces into a single conservative semantic registry."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys

EVIDENCE = Path('evidence/provider-coverage-20261209')
CARD = re.compile(r'PR-[0-9]{2,3}')

def read(path, separator=','):
    with path.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream, delimiter=separator))

def index(rows, column):
    out = {}
    for entry in rows:
        key = entry[column]
        if not key or key in out:
            raise ValueError(f'empty or duplicate {column}: {key!r}')
        out[key] = entry
    return out

def merge(root, artifact_dir):
    base = index(read(root/'CANONICAL_CAPABILITIES.csv'), 'capability_id')
    rest = index(read(artifact_dir/'REST_88_CAP_TRACE.csv'), 'inventory_id')
    sdk_mcp = index(read(artifact_dir/'SDK_MCP_INVENTORY_249.tsv', '\t'), 'inventory_id')
    sdk_claims = index(read(artifact_dir/'SDK_MCP_PRIORITY_DOCUMENT_CLAIMS.tsv', '\t'), 'claim_id')
    guides = index(read(artifact_dir/'GENERAL_GUIDE_CLAIMS.csv'), 'claim_id')
    seeds = index(read(artifact_dir/'MASTER_CARDS_SEED.csv'), 'feature_id')
    if set(rest).intersection(sdk_mcp):
        raise ValueError('REST, SDK and MCP inventories share a raw ID')
    backlinks = defaultdict(lambda: defaultdict(set))
    owner_candidates = defaultdict(set)
    proposed = set()
    def link(key, kind, ref, owner=None, allow_proposed=False):
        if not key:
            return
        if key not in base:
            if allow_proposed:
                proposed.add(key)
                return
            raise ValueError(f'unregistered capability: {key}')
        backlinks[key][kind].add(ref)
        if owner and CARD.fullmatch(owner):
            owner_candidates[key].add(owner)
    for k,r in rest.items():
        link(r['cap_id'],'rest',k,r['proposed_master_control_functional_card'])
    for k,r in sdk_mcp.items():
        s=r['surface'].upper()
        if s not in {'SDK','MCP'}:
            raise ValueError(f'unknown grouped surface: {s}')
        link(r['canonical_id'],s.lower(),k,r['assigned_pr88_card'])
    for k,r in sdk_claims.items():
        if r['inventory_id'] not in sdk_mcp:
            raise ValueError(f'unknown evidence reference: {k}')
        link(r['canonical_id'],'sdk_claims',k,r['assigned_pr88_card'])
    for k,r in guides.items():
        link(r['capability_id'],'guide_claims',k,r['roadmap_card'],allow_proposed=True)
    if set(seeds)-set(base):
        raise ValueError('unregistered seed owner')
    out = []
    joined = lambda seq: ' | '.join(sorted(seq))
    for k,r in sorted(base.items()):
        related = backlinks[k]
        suggest = owner_candidates[k]
        owner = seeds[k]['owner_card'] if k in seeds else ''
        triage = 'PINNED_SEED_OWNER' if owner else 'CONFLICT_REVIEW' if len(suggest)>1 else (
            'PROPOSED_NOT_CONFIRMED' if suggest else 'UNASSIGNED')
        out.append({'feature_id':k,'semantic_label':r['operazione_semantica'],'baseline_kind':r['classe'],
                    'official_rest_records':joined(related['rest']),'official_sdk_records':joined(related['sdk']),
                    'official_mcp_records':joined(related['mcp']),'guide_claim_ids':joined(related['guide_claims']),
                    'sdk_guide_claim_ids':joined(related['sdk_claims']),'confirmed_seed_owner':owner,
                    'proposed_owner_cards':joined(suggest),'owner_status':triage,
                    'semantic_state':'LEGACY_GROUP_REQUIRES_REVIEW','code_and_certification':'SEE_INDIVIDUAL_SURFACE_EVIDENCE'})
    summary={'provisional_registry_rows':len(out),'rest_evidence_rows':len(rest),'sdk_mcp_evidence_rows':len(sdk_mcp),
             'guide_claim_rows':len(guides),'sdk_priority_claim_rows':len(sdk_claims),
             'new_provisional_ids_not_counted':len(proposed),'guide_dispositions':dict(Counter(r['disposition'] for r in guides.values())),
             'owner_states':dict(Counter(r['owner_status'] for r in out)),'ecosystem_unique_feature_total':None}
    return out,summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('.'))
    parser.add_argument('--artifacts',type=Path)
    parser.add_argument('--summary',action='store_true')
    args=parser.parse_args()
    out,summary=merge(args.root,args.artifacts or args.root/EVIDENCE)
    if args.summary:
        print(json.dumps(summary,ensure_ascii=False,sort_keys=True))
    else:
        writer=csv.DictWriter(sys.stdout,fieldnames=out[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(out)

if __name__=='__main__':
    main()
