"""Static checks of proposals, no service calls or runtime imports."""
import csv
import json
import re
from collections import Counter
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
def rows(name):
    with (ROOT / name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))

def main():
    rl = rows('FULL_COVERAGE_MATRIX.csv')
    matrix = {r['id']: r for r in rl}
    assert len(rl) == len(matrix) == 545
    scope = {k for k, r in matrix.items() if r['record_kind']=='INVENTORY'}
    assert len(scope)==367
    future = rows('FUTURE_CAPABILITY_ASSIGNMENTS.csv')
    local = rows('LOCAL_CLASSIFICATION_REVIEW.csv')
    assert len(future) == len({r['id'] for r in future}) == 115
    assert len(local) == len({r['id'] for r in local}) == 94
    assert all(matrix[r['id']]['roadmap_pr']==r['pr'] and 'capability_status' not in r['tool'] for r in future)
    assert all(r['id'] in scope and r['rationale'] and r['evidence'] for r in local)
    canon = rows('CANONICAL_CAPABILITIES.csv')
    assert len(canon) == len({r['capability_id'] for r in canon}) == 137
    assert Counter(c['classe'] for c in canon)=={'FUNCTIONAL_CANDIDATE':116,'SUPPORT_ONLY':16,'CONTROL_PLANE':5}
    assert {matrix[k]['capability_canonica'] for k in scope}=={r['capability_id'] for r in canon}
    assert {k for r in canon for k in r['evidenze'].split(' | ')}==scope
    contracts = [t for p in (ROOT/'contracts/mcp').glob('tools-*.json') for t in json.loads(p.read_bytes())]
    assert len({c['name'] for c in contracts}) == len(contracts)==137
    assert {c['name'] for c in contracts}=={r['tool_canonico'] for r in canon}
    for t in contracts:
        for x in ('inputSchema','outputSchema'):
            Draft202012Validator.check_schema(t[x])
        iv=Draft202012Validator(t['inputSchema']); ov=Draft202012Validator(t['outputSchema'])
        iv.validate(t['examples']['call']['params']['arguments'])
        ov.validate(t['examples']['success'])
        ov.validate(t['examples']['error'])
    t=next(c for c in contracts if c['name']=='sm_sim_order')
    base=t['examples']['call']['params']['arguments']
    iv=Draft202012Validator(t['inputSchema'])
    for invalid in [dict(base,venue='polymarket'),dict(base,shares=1),{k:v for k,v in base.items() if k!='dry_run'}]:
        assert not iv.is_valid(invalid)
    atlas=json.loads((ROOT/'tests/openclaw/atlas-evidence.schema.json').read_bytes())
    Draft202012Validator.check_schema(atlas)
    cards=list((ROOT/'roadmap/pr_specs').glob('PR*.md'))
    assert {f.stem for f in cards}=={f'PR{i:02}' for i in range(1,27)}
    for f in cards:
        s=f.read_text()
        assert 'NOT_RUN' in s and 'governance' in s and 'Rollback' in s and 'OpenClaw' in s
    gate=(ROOT/'tests/openclaw/GITHUB_HANDOFF_SPEC.md').read_text()
    assert len(set(re.findall(r'(?<=`)(?:ATLAS_(?:TESTING|PASS|FAIL|BLOCKED)|READY_FOR_(?:ATLAS|AUDIT)|AUDIT_(?:PASS|FAIL)|READY_TO_MERGE)(?=`)',gate)))==9
    print('PASS static: 545 traces; 115 future/94 local reviews; 137 groups; 26 cards.')
    print('PASS schema: 411 illustrative examples, 3 SIM rejection cases, Atlas evidence schema.')
    print('Provider, Atlas H24, real clients, deployment and operational certification: NOT_RUN.')

if __name__=='__main__':
    main()
