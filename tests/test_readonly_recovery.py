"""Offline recovery assessment, no service or provider control."""
from copy import deepcopy
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

from simmer_master.ops import readonly_recovery as recovery, product_ops
from simmer_master.ops.product_setup import SetupError

NS = 10**9
MIB = 1024**2


def sample(start, end=None, ram=1800, disk=1400):
    return {"start_ns": start*NS, "end_ns": (start if end is None else end)*NS,
            "ram_available_bytes": None if ram is None else ram*MIB,
            "disk_free_bytes": None if disk is None else disk*MIB}


def evidence():
    return {"schema": 1, "same_clock_generation": True, "stop_confirmed_ns": 10*NS,
            "now_ns": 75*NS, "attempts_used": 0,
            "policy": {"min_ram_mib":1536,"min_disk_mib":1024,
                       "recovery_ram_mib":1800,"recovery_disk_mib":1400,
                       "stable_seconds":60,"cooldown_seconds":60,"max_gap_seconds":30,
                       "minimum_samples":3,"max_attempts":2},
            "samples": [sample(10),sample(30),sample(50),sample(70)]}


class RecoveryAssessmentTest(unittest.TestCase):
    def assert_blocked(self, e, reason):
        result = recovery.assess_recovery(e)
        self.assertEqual(result["assessment"],"RECOVERY_NOT_SATISFIED")
        self.assertEqual(result["reason"],reason)
        self.assertFalse(result["launch_authorized"])
        self.assertFalse(result["automatic_restart"])
        return result

    def test_satisfied_is_evidence_only(self):
        r=recovery.assess_recovery(evidence())
        self.assertEqual(r["assessment"],"RECOVERY_WINDOW_SATISFIED")
        self.assertEqual(r["guaranteed_span_ns"],60*NS)
        self.assertEqual(r["stable_samples"],4)
        self.assertFalse(r["automatic_restart"])
        self.assertFalse(r["launch_authorized"])
        self.assertEqual(r["source_provenance"],"NOT_ATTESTED")
        self.assertEqual(r["h24"],"NOT_RUN")
        self.assertEqual(r["retry_history"],"NOT_ATTESTED")

    def test_higher_recovery_threshold_and_bounce(self):
        for ram,disk in [(1536,1400),(1800,1399),(1799,1400),(1800,1024),(None,1400)]:
            e=evidence()
            e["samples"][2]=sample(50,ram=ram,disk=disk)
            r=self.assert_blocked(e,"RECOVERY_WINDOW_TOO_SHORT")
            self.assertEqual(r["stable_samples"],1)
        e=evidence()
        e["samples"][-1]=sample(70,ram=1799)
        self.assert_blocked(e,"RECOVERY_THRESHOLD_NOT_MET")
        e["samples"][-1]=sample(70,disk=None)
        self.assert_blocked(e,"COUNTER_UNAVAILABLE")

    def test_gap_and_window_not_false_early(self):
        e=evidence()
        e["samples"]=[sample(10,12),sample(30),sample(50),sample(70)]
        r=self.assert_blocked(e,"RECOVERY_WINDOW_TOO_SHORT")
        self.assertEqual(r["guaranteed_span_ns"],58*NS)
        e=evidence()
        e["samples"]=[sample(10),sample(30),sample(62),sample(70)]
        r=self.assert_blocked(e,"RECOVERY_WINDOW_TOO_SHORT")
        self.assertEqual(r["stable_samples"],2)
        e=evidence()
        e["samples"]=[sample(10),sample(30),sample(70,101)]
        e["now_ns"]=101*NS
        self.assert_blocked(e,"STALE_SAMPLE")

    def test_freshness_boundary_and_cooldown(self):
        e=evidence()
        e["now_ns"]=100*NS
        self.assertEqual(recovery.assess_recovery(e)["assessment"],"RECOVERY_WINDOW_SATISFIED")
        e["now_ns"]+=1
        self.assert_blocked(e,"STALE_SAMPLE")
        e=evidence()
        e["policy"]["cooldown_seconds"]=90
        self.assert_blocked(e,"COOLDOWN_NOT_ELAPSED")

    def test_missing_history_and_retry_limit(self):
        for key,value in [("same_clock_generation",False),("stop_confirmed_ns",None),("attempts_used",None)]:
            e=evidence();e[key]=value
            self.assert_blocked(e,"STOP_OR_HISTORY_NOT_ESTABLISHED")
        e=evidence();e["attempts_used"]=2
        self.assert_blocked(e,"RETRY_LIMIT_REACHED")
        e["attempts_used"]=1
        self.assertEqual(recovery.assess_recovery(e)["assessment"],"RECOVERY_WINDOW_SATISFIED")
        e["samples"]=[]
        self.assert_blocked(e,"NO_SAMPLES")

    def test_no_timer_only_or_few_samples(self):
        e=evidence();e["samples"]=[sample(70)]
        self.assert_blocked(e,"RECOVERY_WINDOW_TOO_SHORT")
        e=evidence();e["policy"]["minimum_samples"]=5
        self.assert_blocked(e,"RECOVERY_WINDOW_TOO_SHORT")

    def test_new_stable_suffix_after_gap(self):
        e=evidence()
        e["samples"]=[sample(10),sample(60),sample(80),sample(100),sample(120)]
        e["now_ns"]=123*NS
        r=recovery.assess_recovery(e)
        self.assertEqual(r["assessment"],"RECOVERY_WINDOW_SATISFIED")
        self.assertEqual(r["stable_samples"],4)
        self.assertEqual(r["guaranteed_span_ns"],60*NS)

    def test_pure_assessment_no_io_or_process(self):
        with patch("socket.socket",side_effect=AssertionError("network")),patch("subprocess.Popen",side_effect=AssertionError("process")),patch("builtins.open",side_effect=AssertionError("file")),patch.object(recovery.os,"open",side_effect=AssertionError("file")):
            r=recovery.assess_recovery(evidence())
        self.assertEqual(r["assessment"],"RECOVERY_WINDOW_SATISFIED")
        self.assertFalse(r["launch_authorized"])

    def test_strict_invalid_policy(self):
        for key,value in [("min_ram_mib",1535),("min_disk_mib",1023),("recovery_ram_mib",1536),
                          ("recovery_disk_mib",1024),("max_gap_seconds",91),("minimum_samples",2),
                          ("stable_seconds",0),("cooldown_seconds",0),("max_attempts",6),
                          ("max_attempts",True),("stable_seconds",60.0)]:
            e=evidence();e["policy"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(SetupError):
                recovery.assess_recovery(e)

    def test_invalid_clock_or_values(self):
        for samples in [
            [sample(9)], [sample(10,9)], [sample(80)],
            [sample(10),sample(10)], [sample(10,30),sample(25)],
            [sample(11),sample(10)], [sample(10,ram=-1)],
            [{"start_ns":0}], [sample(10)]*(recovery._MAX_SAMPLES+1)
        ]:
            e=evidence();e["samples"]=samples
            with self.subTest(length=len(samples)),self.assertRaises(SetupError):
                recovery.assess_recovery(e)
        for key,val in [("same_clock_generation",1),("attempts_used",True),("now_ns",-1),
                        ("stop_confirmed_ns",76*NS),("schema",True)]:
            e=evidence();e[key]=val
            with self.assertRaises(SetupError):recovery.assess_recovery(e)

    def test_guard_before_operations(self):
        with patch.object(recovery.setup,"_financial_guard",side_effect=SetupError("DENIED")),patch.object(recovery.setup,"_directory") as directory:
            with self.assertRaises(SetupError):recovery.assess_pinned_evidence("/private","0"*64)
            directory.assert_not_called()

    @unittest.skipUnless(sys.platform=="linux", "private Linux file evidence")
    def test_pinned_cli_and_redaction(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d,0o700)
            path=Path(d)/recovery._FILE
            raw=json.dumps(evidence()).encode()
            path.write_bytes(raw);path.chmod(0o600)
            digest=hashlib.sha256(raw).hexdigest()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc=product_ops.main(["assess-readonly-recovery","--evidence-dir",d,"--expected-sha256",digest])
            self.assertEqual(rc,0)
            report=json.loads(out.getvalue())
            self.assertEqual(report["evidence_pin"],"MATCHED_EXACT_BYTES")
            self.assertFalse(report["service_started"])
            self.assertFalse(report["live_enabled"])
            self.assertEqual(report["provider_calls"],0)
            self.assertFalse(report["launch_authorized"])
            self.assertNotIn(d,json.dumps(report))
            with contextlib.redirect_stderr(io.StringIO()) as err:
                rc=product_ops.main(["assess-readonly-recovery","--evidence-dir",d,"--expected-sha256","0"*64])
            self.assertEqual(rc,2)
            self.assertNotIn(d,err.getvalue())
            path.chmod(0o644)
            with self.assertRaises(SetupError):recovery.assess_pinned_evidence(d,digest)

    @unittest.skipUnless(sys.platform=="linux", "private Linux file evidence")
    def test_duplicate_keys_and_blocked_cli(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d,0o700)
            path=Path(d)/recovery._FILE
            raw=b'{"schema":1,"schema":1}'
            path.write_bytes(raw);path.chmod(0o600)
            with self.assertRaisesRegex(SetupError,"CONFIG_DUPLICATE_KEY"):
                recovery.assess_pinned_evidence(d,hashlib.sha256(raw).hexdigest())
            e=evidence();e["attempts_used"]=2
            raw=json.dumps(e).encode();path.write_bytes(raw)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc=product_ops.main(["assess-readonly-recovery","--evidence-dir",d,"--expected-sha256",hashlib.sha256(raw).hexdigest()])
            self.assertEqual(rc,2)
            self.assertEqual(json.loads(out.getvalue())["reason"],"RETRY_LIMIT_REACHED")


if __name__=="__main__":
    unittest.main()
