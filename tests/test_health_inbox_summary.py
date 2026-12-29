import os, json, stat, tempfile, unittest, hashlib
from pathlib import Path
from simmer_master.ops import health_inbox as candidate

@unittest.skipUnless(os.name=='posix' and hasattr(os,'O_NOFOLLOW') and hasattr(os,'O_DIRECTORY') and hasattr(os,'geteuid'), 'health inbox is POSIX-only')
class TestSummary(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)
        os.chmod(self.d,0o700)
        self.p=self.d/'health-inbox.json'
        candidate.initialize(self.d)
    def digest(self):
        info=self.p.stat()
        return (hashlib.sha256(self.p.read_bytes()).hexdigest(),info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,stat.S_IMODE(info.st_mode),sorted(os.listdir(self.d)))
    def check_counts(self, expected):
        before=self.digest()
        before_report=candidate.report(self.d)
        out=candidate.summary(self.d)
        self.assertEqual(self.digest(), before)
        self.assertEqual(candidate.report(self.d),before_report)
        self.assertEqual(out['totals'],expected)
        self.assertFalse(out['timestamps_present'])
        self.assertEqual(out['schema'],1)
        self.assertEqual(set(out['by_kind']),candidate._KINDS)
        for key in expected:
            self.assertEqual(sum(row[key] for row in out['by_kind'].values()),expected[key])
        self.assertEqual(out['capacity'],{'max_records':512,'remaining':512-expected['retained'],'full':expected['retained']==512})
        return out
    def counts(self,r,o,z,a,u,ou):
        return dict(retained=r,open=o,resolved=z,acknowledged=a,unacknowledged=u,open_unacknowledged=ou)
    def test_empty(self):
        self.check_counts(self.counts(0,0,0,0,0,0))
    def test_open(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE')
        self.check_counts(self.counts(1,1,0,0,1,1))
    def test_ack_and_resolve_partitions(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE');candidate.acknowledge(self.d,1)
        candidate.record(self.d,'OBSERVATION_GAP');candidate.resolve(self.d,2)
        candidate.record(self.d,'RESOURCE_BELOW_THRESHOLD');candidate.acknowledge(self.d,3);candidate.resolve(self.d,3)
        candidate.record(self.d,'DIAGNOSTIC_UNAVAILABLE')
        self.check_counts(self.counts(4,2,2,2,2,1))
    def test_repeated_kind_different_episode(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE');candidate.resolve(self.d,1)
        candidate.record(self.d,'SERVICE_UNAVAILABLE');candidate.record(self.d,'SERVICE_UNAVAILABLE')
        out=self.check_counts(self.counts(2,1,1,0,2,1))
        self.assertEqual(out['by_kind']['SERVICE_UNAVAILABLE']['retained'],2)
    def fill(self,n):
        rows=[dict(incident_id=i+1,kind='OBSERVATION_GAP',acknowledged=i%2==0,resolved=True) for i in range(n)]
        self.p.write_text(json.dumps({'schema':1,'records':rows}));os.chmod(self.p,0o600)
    def test_capacity_full(self):
        self.fill(512);self.check_counts(self.counts(512,0,512,256,256,0))
    def test_capacity_near_full(self):
        self.fill(511);self.check_counts(self.counts(511,0,511,256,255,0))
    def test_corrupt_no_write(self):
        self.p.write_text('{"schema":1,"records":[],"records":[]}')
        before=self.digest()
        with self.assertRaisesRegex(candidate.HealthInboxError,'HEALTH_INBOX_INVALID'):candidate.summary(self.d)
        self.assertEqual(before,self.digest())
    def test_not_initialized(self):
        self.p.unlink()
        with self.assertRaisesRegex(candidate.HealthInboxError,'HEALTH_INBOX_NOT_INITIALIZED'):candidate.summary(self.d)
        self.assertFalse(self.p.exists())
    def test_unsafe_permissions(self):
        os.chmod(self.p,0o644)
        with self.assertRaisesRegex(candidate.HealthInboxError,'HEALTH_INBOX_FILE'):candidate.summary(self.d)
        self.assertEqual(stat.S_IMODE(self.p.stat().st_mode),0o644)
    def test_symlink(self):
        target=self.d/'unrelated'
        self.p.rename(target)
        self.p.symlink_to(target)
        before=target.read_bytes()
        with self.assertRaises(candidate.HealthInboxError):candidate.summary(self.d)
        self.assertEqual(target.read_bytes(),before)
        self.assertTrue(self.p.is_symlink())
    def test_independent_results(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE')
        a=candidate.summary(self.d);a['totals']['open']=99;a['by_kind']['SERVICE_UNAVAILABLE']['open']=99
        self.check_counts(self.counts(1,1,0,0,1,1))

if __name__=='__main__':unittest.main(verbosity=2)
