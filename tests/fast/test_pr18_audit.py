import json
from pathlib import Path
import tempfile
import unittest

from audit.drift_report import Source, canonical, diff, sha, snapshot
from audit.release_evidence import assert_report, require_promotion, series


def source(raw, kind="json"):
    return {"api":Source("api",kind,raw)}


class AuditTests(unittest.TestCase):
    def test_exact_typed_redacted_drift_distinguishes_added_removed_and_reformatted(self):
        before = source(b'{"a/b":{"x":[1,2],"secret-node":"fixture-data","drop":0}}')
        after = source(b'{"a/b":{"x":[1,false],"secret-node":"other","new":3}}')
        report = diff(before,after)
        self.assertEqual(report["sources_observed"],1)
        states = {c["pointer_sha256"]:c["classification"] for c in report["sources"][0]["nodes"]}
        self.assertEqual(states,{sha(p.encode()):kind for p,kind in [
            ("/a~1b/drop","removed"),("/a~1b/new","added"),("/a~1b/x/1","type_changed"),
            ("/a~1b/secret-node","value_changed")]})
        self.assertNotIn(b"secret-node",canonical(report))
        self.assertNotIn(b"fixture-data",canonical(report))
        self.assertFalse(report["upstream_current_certified"])
        self.assertEqual(diff(source(b'{"a":1}'),source(b'{  "a":1}'))["sources"][0]["classification"],
                         "representation_only")
        self.assertEqual(diff({}, after)["sources"][0]["classification"],"added_source")
        self.assertEqual(diff(before, {})["sources"][0]["classification"],"removed_source")

    def test_malformed_and_changed_numbers_cannot_pass_silently(self):
        for raw in (b'{"v":4,"v":6}',b'{"v":NaN}'):
            with self.assertRaises(ValueError):
                diff(source(raw),source(raw))
        a=source(b'{"n":9007199254740993}')
        b=source(b'{"n":9007199254740992}')
        self.assertEqual(diff(a,b)["sources"][0]["nodes"][0]["classification"],"value_changed")

    def test_integrity_manifest_no_path_escape_duplicate_or_tampered_content(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            raw=b'{"spec":"fixture"}'
            (root/"api.json").write_bytes(raw)
            manifest=root/"manifest.json"
            row={"id":"openapi","file":"api.json","sha256":sha(raw),"kind":"json"}
            write=lambda rows:manifest.write_text(json.dumps({"version":1,"sources":rows}),encoding="utf-8")
            write([row])
            self.assertEqual(snapshot(manifest)["openapi"].data,raw)
            for rows in ([dict(row,sha256="0"*64)], [row,dict(row,id="second")],
                         [dict(row,file="../api.json")], [row,row]):
                write(rows)
                with self.assertRaises(ValueError):
                    snapshot(manifest)

    def test_software_report_cannot_self_promote_and_rejects_bad_benchmarks(self):
        frozen=Path("audit/V31_AFTER.json")
        assert_report(json.loads(frozen.read_text()))
        with self.assertRaises(PermissionError):
            require_promotion({"release_state":"PASS","promotion_authorized":True,
                               "audit/independent":{"conclusion":"success"}})
        good={"n":1000,"p50_ms":1,"p95_ms":2,"p99_ms":3}
        self.assertEqual(series([good]*3),[good]*3)
        for invalid in ([good]*2, [good,good,{**good,"n":1}], [good,good,{**good,"p95_ms":500}],
                        [{**good,"p99_ms":float("inf")}]*3):
            with self.assertRaises(ValueError):
                series(invalid)
