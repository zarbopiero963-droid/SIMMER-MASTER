import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from audit.release_evidence import build


class ReleaseEvidenceTests(unittest.TestCase):
    def test_sanitized_exact_sha_manifest_and_scope_disallows_authentic_claims(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            axis = {"n":1000,"p50_ms":1,"p95_ms":2,"p99_ms":3}
            handshake = {**axis,"n":3}
            fixed = {"drift_compare_fixture":[axis]*3,"rest_read_fixture":[axis]*3,"sdk_pinned_source_fixture":[axis]*3}
            series = [axis]*3
            metrics={
                "core":{"scope":"local_fixture","warmup":50,"cases":fixed,"rss_kib":50000},
                "stdio":{"scope":"local_mcp_stdio_no_egress","series": series,"cold_handshake":handshake,
                         "rss_upper_bound_kib_linux":50000},
                "http":{"scope":"loopback_http_pinned_mcp_sdk_health_fixture","series":series,"handshake":handshake,
                        "peak_rss_kib_linux":50000},
                "offline":{"scope":"local_offline_replay","series":series,"verified_restore_ms":[4,5,6],
                           "peak_rss_linux_kib":50000}}
            paths={k:root/f"{k}.json" for k in metrics}
            for k,raw in metrics.items():
                paths[k].write_text(json.dumps(raw),encoding="utf-8")
            wheel=root/"candidate.whl"
            with ZipFile(wheel,"w") as archive:
                archive.writestr("simmer_master/mcp_stdio.py","pass")
                archive.writestr("simmer_master-0.2.0.dist-info/WHEEL","Wheel-Version: 1.0")
            candidate = "1"*40
            def git(where,*args):
                if args[-1]=="HEAD":
                    return candidate
                if args[-1]=="--untracked-files=no":
                    return ""
                return "2"*40
            with patch("audit.release_evidence.git",side_effect=git):
                trial = build(Path("."),candidate,wheel,Path("audit/V31_AFTER.json"),paths)
                self.assertEqual(trial["candidate_sha"],candidate)
                self.assertFalse(trial["promotion_authorized"])
                self.assertEqual(trial["external"]["independent_audit"],"DEFERRED")
                self.assertEqual(set(trial["protection"]["required_contexts"].values()),{"NOT_VERIFIED"})
                self.assertNotIn("candidate.whl",json.dumps(trial))
                with self.assertRaisesRegex(ValueError,"candidate"):
                    build(Path("."),"3"*40,wheel,Path("audit/V31_AFTER.json"),paths)
                metrics["http"]["scope"]="authentic_provider"
                paths["http"].write_text(json.dumps(metrics["http"]))
                with self.assertRaisesRegex(ValueError,"scope"):
                    build(Path("."),candidate,wheel,Path("audit/V31_AFTER.json"),paths)
