from pathlib import Path
import tempfile
import unittest

from simmer_master.ops.replay_worker import Job, manifest


class PlanTests(unittest.TestCase):
    def test_strict_offline_manifest_no_dynamic_executable(self):
        plan = Path("ops/replay.example.json")
        sha, jobs = manifest(plan)
        self.assertRegex(sha, r"^[0-9a-f]{64}$")
        self.assertEqual(jobs, {"alpha":Job(600,"pr14-synthetic-v1"),"beta":Job(900,"pr17-synthetic-v2")})
        good = plan.read_text(encoding="utf-8")
        for text in (good.replace("offline_replay","live"),
                     good.replace("beta","alpha"),
                     good.replace("600","0"),
                     good.replace("pr14-synthetic-v1","./dataset"),
                     good.replace('"version":1','"version":1,"version":1'),
                     good.replace('"jobs":','"credential":"fixture","jobs":'),
                     good + " "*17000):
            with tempfile.TemporaryDirectory() as d:
                fixture = Path(d,"plan.json")
                fixture.write_text(text,encoding="utf-8")
                with self.assertRaises(ValueError):
                    manifest(fixture)
