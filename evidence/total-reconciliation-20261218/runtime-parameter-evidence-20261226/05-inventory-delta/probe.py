import importlib.util, pathlib, hashlib, json, os, sys, tempfile
from unittest.mock import patch
source=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('portable_inventory_candidate',source); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
results=[]
def check(name, cond):
    if not cond: raise AssertionError(name)
    results.append({'scenario':name,'result':'PASS'})
def fails(name, fn, msg):
    try:fn()
    except ValueError as e:check(name,msg in str(e))
    else: raise AssertionError(name+': no refusal')
def put(path, data):
    path.write_bytes(data);path.chmod(0o600)
def scan(release):
    with m._release_root(release) as (fd,mount):
        return m._scan_inventory(fd,mount,with_hash=False)
check('fixed_default_bounds', (m._INVENTORY_LIMIT,m._INVENTORY_ENTRIES,m._INVENTORY_FILE,m._INVENTORY_TOTAL,m._INVENTORY_DEPTH)==(16777216,20000,268435456,2147483648,64))
with tempfile.TemporaryDirectory(prefix='inventory-bounds-') as name:
 root=pathlib.Path(name)
 def release(name):
    r=root/name;r.mkdir(mode=0o700);(r/'venv').mkdir(mode=0o700);return r
 r=release('count');v=r/'venv';put(v/'a',b'');put(v/'b',b'')
 with patch.object(m,'_INVENTORY_ENTRIES',3),patch.object(m,'_hash_regular',side_effect=AssertionError('unexpected content hash')) as spy:
    check('entry_mock_exact',len(scan(r))==3)
    put(v/'c',b'')
    fails('entry_mock_over',lambda:scan(r),'entry limit')
    check('entry_no_content',not spy.called)
 r=release('depth');v=r/'venv'; p=v
 for _ in range(63):p=p/'d';p.mkdir(mode=0o700)
 check('depth_default_exact',len(scan(r))==64)
 (p/'d').mkdir(mode=0o700)
 fails('depth_default_over',lambda:scan(r),'inventory bound')
 r=release('total');v=r/'venv';put(v/'a',b'12345');put(v/'b',b'67890')
 with patch.object(m,'_INVENTORY_TOTAL',10),patch.object(m,'_hash_regular',side_effect=AssertionError('unexpected content hash')) as spy:
    check('total_mock_exact',len(scan(r))==3)
    put(v/'c',b'x')
    fails('total_mock_over',lambda:scan(r),'byte limit')
    check('total_no_content',not spy.called)
 r=release('sidecar');v=r/'venv';put(v/'fixture',b'empty test only'); receipt=b'{"fixture":true}\n'
 pin=m._mint_inventory(r,receipt); f=r/m._INVENTORY; raw=f.read_bytes(); limit=len(raw)
 f.unlink() # Delete only the newly created synthetic fixture file.
 with patch.object(m,'_INVENTORY_LIMIT',limit):
    check('sidecar_mock_exact',m._mint_inventory(r,receipt)==pin and f.read_bytes()==raw)
 f.unlink()
 with patch.object(m,'_INVENTORY_LIMIT',limit-1):
    fails('sidecar_mock_over',lambda:m._mint_inventory(r,receipt),'sidecar limit')
    check('sidecar_failure_no_ready',not f.exists() and not (r/m._RECEIPT).exists())
 r=release('receipt');f=r/m._RECEIPT
 put(f,b'x'*16384)
 with m._release_root(r) as (fd,mount):
    check('receipt_actual_exact',len(m._read_known(fd,m._RECEIPT,16384,mount))==16384)
    put(f,b'x'*16385)
    fails('receipt_actual_over',lambda:m._read_known(fd,m._RECEIPT,16384,mount),'metadata file not private')
 r=release('file');v=r/'venv';put(v/'f',b'x'*64)
 with patch.object(m,'_INVENTORY_FILE',64):
    check('file_mock_exact',len(scan(r))==2)
print(json.dumps({'candidate':'d6163afe6aa9545e891b2988a7959683702e5428','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'python':sys.version.split()[0],'scenarios':results,'count':len(results),'network':'NOT_RUN','financial':'NOT_RUN','service':'NOT_RUN','h24':'NOT_RUN'},indent=2))
