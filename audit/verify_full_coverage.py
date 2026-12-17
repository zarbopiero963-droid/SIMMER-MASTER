"""Static check only. No imports from clients, network, credentials or integration runtime."""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def read(name):
    with (ROOT / name).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))

def index(rows):
    by_id = {r['id']: r for r in rows}
    assert len(by_id) == len(rows)
    return by_id

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-csv', type=Path, help='optional CSV from pinned V1')
    args = parser.parse_args()
    full = index(read('FULL_COVERAGE_MATRIX.csv'))
    mcp = index(read('MCP_EXTENSION_MATRIX.csv'))
    plans = index(read('PLAN_REQUIREMENTS_MATRIX.csv'))
    for table in (mcp, plans):
        assert len(table) == 367
    kinds = Counter(r['record_kind'] for r in full.values())
    assert kinds == {'INVENTORY': 367, 'OFFICIAL_PAGE': 92, 'OPENAPI_SCHEMA': 82, 'PLANNED_REQUIREMENT': 4}
    keys = {k for k, r in full.items() if r['record_kind'] == 'INVENTORY'}
    assert keys == mcp.keys() == plans.keys()
    if args.baseline_csv:
        with args.baseline_csv.open(encoding='utf-8', newline='') as stream:
            assert keys == index(list(csv.DictReader(stream))).keys()
    pages = read('DOCUMENTATION_PAGES.csv')
    assert {r['url'] for r in pages} == {r['fonte'] for r in full.values() if r['record_kind']=='OFFICIAL_PAGE'}
    inventory = json.loads((ROOT / 'API_INVENTORY.json').read_text(encoding='utf-8'))
    assert {k.removeprefix('SCHEMA-') for k, r in full.items() if r['record_kind']=='OPENAPI_SCHEMA'} == inventory['components']['schemas'].keys()
    assert {x['id'] for x in inventory['operations']} <= keys
    assert {f"SDK-{x['id']}" for prop in ['methods','top_level_functions'] for x in inventory['sdk'][prop]} <= keys
    assert {f"MCP-{x['tool']}" for x in inventory['mcp']['tools']} <= keys
    groups = {f'PR{i:02}' for i in range(1,27)}
    roadmap = (ROOT / 'MASTER_ROADMAP.md').read_text(encoding='utf-8')
    assert set(re.findall(r'^\| (PR\d\d) ·',roadmap,re.M)) == groups
    assert {r['roadmap_pr'] for r in full.values()} == groups-{'PR13'}
    for k,r in full.items():
        required = ('fonte','descrizione','tool_simmer_master','roadmap_pr','piano_minimo',
                    'costi','rate_limits','parametri','schema_risposta','test_FAST','test_HARD',
                    'SIM','dry_run','LIVE','integrazione_prevista','certificazione_v2','gate_v2')
        assert all(r.get(name,'').strip() for name in required), (k,[n for n in required if not r.get(n,'').strip()])
        assert not r['certificazione_v2'].startswith('PASS'), k
        if r['gate_v2'].startswith(('BLOCKED_', 'FUTURE_')):
            assert r['esclusione_o_condizione'], k
        if k in keys:
            for field in ('roadmap_pr','tool_simmer_master','delivery_v2','certificazione_v2','gate_v2'):
                assert r[field] == mcp[k][field] == plans[k][field], (k,field)
    profile_path = 'docs/SIM_GATEWAY_PREVIEW_VERIFICATION.md'
    profile_anchor = 'schede-monetarie-per-operazione'
    pointer = f'Scheda: {profile_path}#{profile_anchor}'
    section = (ROOT / profile_path).read_text(encoding='utf-8')
    assert '## Schede monetarie per operazione' in section
    listed = re.findall(r'^\| `((?:REST|SDK|MCP)-[^`]+)` \|', section, re.M)
    linked = {k for k in keys if pointer in full[k]['prove_v2']}
    assert listed and len(set(listed)) == len(listed) and set(listed) == linked
    print(f'Collegamenti alle schede monetarie: {len(linked)}/{len(linked)}.')
    print(f'PASS statico: {len(keys)}/367 voci baseline, {len(full)} righe totali, {len(groups)} PR.')
    print('Non costituisce PASS di implementazione, provider, test HARD o SIM.')

if __name__ == '__main__':
    main()
