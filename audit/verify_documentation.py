"""Read-only evidence verifier; not a SIMMER module and does not call trading APIs."""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
ATLAS_COMMIT = '36eb9e487d5d57803a9992f663820072ce5fc231'
ATLAS_MANIFEST_SHA256 = '5f542b1f25fe4ba4e12dd4b88cf30e028da1a228c8d22ddb860417147b7b0410'
ATLAS_ARCHIVE = ROOT / 'evidence' / 'atlas-historical' / (ATLAS_COMMIT + '.zip')
VERBS = {'get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'}
UPSTREAM_HOSTS = {'docs.simmer.markets', 'simmer.markets', 'www.simmer.markets', 'registry.npmjs.org',
                  'files.pythonhosted.org', 'codeload.github.com'}

def records(name):
    with (ROOT / name).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)

def resolve(root, pointer):
    assert pointer.startswith('#/'), pointer
    for part in pointer[2:].split('/'):
        key = part.replace('~1', '/').replace('~0', '~')
        root = root[int(key)] if isinstance(root, list) else root[key]
    return root

def verify_content(row, data):
    assert len(data) == int(row['bytes']) and digest(data) == row['sha256'], row['url']

def verify_atlas_blob(row, archive):
    # A shallow checkout can lack inherited objects for files revised since Atlas.
    # Preserve those historical bytes separately to keep the check offline.
    path = row['path']
    expected_bytes = int(row['bytes'])
    if path in archive.namelist():
        entry = archive.getinfo(path)
        if entry.file_size != expected_bytes:
            raise ValueError(f'Atlas archive entry has the wrong length for {path}')
        data = archive.read(entry)
    else:
        blob = subprocess.run(
            ['git', '--no-replace-objects', 'cat-file', 'blob', row['git_blob_sha1']],
            cwd=ROOT, env={**os.environ, 'GIT_NO_LAZY_FETCH': '1'},
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        )
        if blob.returncode:
            raise ValueError(f'Atlas blob is missing for {path}')
        data = blob.stdout
    header = f'blob {len(data)}\0'.encode('ascii')
    if (len(data) != expected_bytes or digest(data) != row['sha256']
            or hashlib.sha1(header + data).hexdigest() != row['git_blob_sha1']):
        raise ValueError(f'Atlas blob checksum mismatch for {path}')


def verify_upstream(row):
    # The published manifest is the allowlist. Reject other hosts even on redirect.
    from urllib.request import HTTPRedirectHandler, build_opener
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            uri = urlparse(newurl)
            if uri.scheme != 'https' or uri.hostname not in UPSTREAM_HOSTS:
                raise ValueError(f'disallowed redirect: {newurl}')
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    uri = urlparse(row['url'])
    assert uri.scheme == 'https' and uri.hostname in UPSTREAM_HOSTS, row['url']
    with build_opener(Redirect()).open(row['url'], timeout=30) as reply:
        data = reply.read(int(row['bytes']) + 1)
    verify_content(row, data)
    return row['url'], data if uri.path in ('/llms.txt', '/llms-full.txt') else None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', action='store_true')
    args = parser.parse_args()
    dr = records('DOCUMENTATION_MANIFEST.csv')
    pages = records('DOCUMENTATION_PAGES.csv')
    mapped = [r for r in dr if r['verified_repo_path']]
    src = json.loads((ROOT / 'API_INVENTORY.json').read_text(encoding='utf-8'))
    rawbytes = (ROOT / src['exact_original_repo_path']).read_bytes()
    origin = json.loads(rawbytes)
    matrix = records('MCP_EXTENSION_MATRIX.csv')
    plans = records('PLAN_REQUIREMENTS_MATRIX.csv')
    manifest = 'ATLAS_TREE_INTEGRITY.csv'
    if digest((ROOT / manifest).read_bytes()) != ATLAS_MANIFEST_SHA256:
        raise ValueError(f'Atlas tree manifest checksum mismatch for {ATLAS_COMMIT}')
    atlas = records(manifest)
    assert len(dr) == len({r['url'] for r in dr}) == 99
    assert len({r['verified_repo_path'] for r in mapped}) == len(mapped) == 92
    assert len(pages) == len(set(r['url'] for r in pages)) == 92
    assert {r['url'] for r in pages} <= {r['url'] for r in dr}
    assert all(r['provenance_sha256'] == {x['url']: x['sha256'] for x in dr}[r['url']] for r in pages)
    assert len(atlas) == len({r['path'] for r in atlas}) == 156
    for row in mapped:
        verify_content(row, (ROOT / row['verified_repo_path']).read_bytes())
    with ZipFile(ATLAS_ARCHIVE) as archive:
        archived = archive.namelist()
        if len(archived) != len(set(archived)) or not set(archived) <= {r['path'] for r in atlas}:
            raise ValueError('Atlas archive contains an unexpected entry')
        for row in atlas:
            verify_atlas_blob(row, archive)
    assert digest(rawbytes) == src['sha256']
    items = {(p, verb.upper()): op for p, path in origin['paths'].items()
             for verb, op in path.items() if verb in VERBS}
    ops = {(r['path'], r['method']): r for r in src['operations']}
    assert len(src['operations']) == len(ops) == len(items) == 88 and items.keys() == ops.keys()
    for key, row in ops.items():
        assert resolve(origin, row['source_pointer']) == items[key]
        for ref in row['referenced_schema_pointers']:
            resolve(origin, ref)
    refs = [node['$ref'] for node in walk(origin) if '$ref' in node]
    assert len(refs) == 163 and len(set(refs)) == 82
    for ref in refs:
        resolve(origin, ref)
    assert len(src['sdk']['methods']) == len({x['id'] for x in src['sdk']['methods']}) == 135
    assert len(src['sdk']['top_level_functions']) == 88
    assert len(src['mcp']['tools']) == len({x['tool'] for x in src['mcp']['tools']}) == 24
    assert len(matrix) == len({x['id'] for x in matrix}) == 367
    assert len(plans) == len(matrix) and {x['id'] for x in plans} == {x['id'] for x in matrix}
    roadmap = (ROOT / 'MASTER_ROADMAP.md').read_text(encoding='utf-8')
    assert re.findall(r'^\| PR(\d{2}) ·', roadmap, re.M) == [f'{n:02d}' for n in range(1, 27)]
    print(f'PASS local: {len(mapped)} mapped sources, {len(atlas)} historical blob records, '
          f'{len(ops)} OpenAPI operations, {len(refs)} resolved refs, '
          f'{len(matrix)} capability rows, 26 roadmap steps.')
    if args.upstream:
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = dict(pool.map(verify_upstream, dr))
        idx = result['https://docs.simmer.markets/llms.txt'].decode()
        full = result['https://docs.simmer.markets/llms-full.txt'].decode()
        urls = re.findall(r'\]\((https://docs\.simmer\.markets/[^)]+\.md)\)', idx)
        def normalized(u):
            path = urlparse(u).path.removesuffix('.md').rstrip('/')
            return '/' if path in ('', '/index') else path
        sections = re.findall(r'^Source: (https://docs\.simmer\.markets[^\n]*)$', full, re.M)
        assert len(urls) == len(sections) == 92
        assert set(urls) == {r['url'] for r in pages}
        assert set(map(normalized, urls)) == set(map(normalized, sections))
        print(f'PASS public-document checksums: {len(dr)} pinned sources, {len(pages)}/92 official pages.')
    print('No authenticated, SIM execution or live verification performed.')

if __name__ == '__main__':
    main()
