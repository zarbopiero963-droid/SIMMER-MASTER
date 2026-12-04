"""Build SHA-bound software evidence. Never promote or attest independent checks."""
import argparse
import hashlib
from importlib.metadata import version
import json
from io import BytesIO
import math
from pathlib import Path
import platform
import re
import subprocess
from zipfile import BadZipFile, ZipFile

from .drift_report import canonical, pairs, read, reject_constant, sha

SHA1 = re.compile(r"[a-f0-9]{40}\Z")
FROZEN = "8e0078ab90310c6bcb4ac3f9d722b2bad818f95b"
CONTEXTS = ("ci/fast","ci/hard","atlas/mcp-integration","atlas/authentic-sim",
            "atlas/recovery","audit/independent","coverage/validation","security/validation")
FILES = ("DOCUMENTATION_MANIFEST.csv","FULL_COVERAGE_MATRIX.csv","PLAN_REQUIREMENTS_MATRIX.csv",
         "audit/verify_v31.py","MERGE_PROTECTION_PR02.md","roadmap/GOVERNANCE.md","pyproject.toml")
EXPECTED = {
    "core": "local_fixture", "stdio": "local_mcp_stdio_no_egress",
    "http": "loopback_http_pinned_mcp_sdk_health_fixture", "offline": "local_offline_replay",
}


def assert_report(d):
    required = {"cards":26, "contracts":137, "edges":102, "inventory":367,
                "protocol":"2025-11-25","runtime":"NOT_RUN","findings":{}}
    if type(d) is not dict or set(d) != (set(required)|{"checks"}) or any(d[k]!=v for k,v in required.items()):
        raise ValueError("Frozen schema audit is incomplete or invalid")
    checks = d["checks"]
    expected = {"schemas":274, "payload_examples":411,"result_envelopes":274,
                "wire_negative":960,"negative_schema_cases":108}
    if type(checks) is not dict or any(type(checks.get(k)) is not int or checks[k]!=v for k,v in expected.items()):
        raise ValueError("Frozen audit checks are incomplete")


def value(x):
    return type(x) in (int,float) and 0 <= x <= 10**8 and math.isfinite(x)


def series(rows):
    if type(rows) is not list or len(rows)!=3:
        raise ValueError("Benchmark requires three complete series")
    safe = []
    for r in rows:
        names = ("p50_ms","p95_ms","p99_ms")
        if (type(r) is not dict or r.get("n")!=1000 or any(not value(r.get(k)) for k in names)
                or not r["p50_ms"] <= r["p95_ms"] <= r["p99_ms"]
                or r["p95_ms"]>100 or r["p99_ms"]>250):
            raise ValueError("Invalid benchmark series or budget")
        safe.append({"n":1000, **{k:r[k] for k in names}})
    return safe


def load_json(p):
    return json.loads(read(p),object_pairs_hook=pairs,parse_constant=reject_constant)


def benchmarks(paths):
    if set(paths)!=set(EXPECTED):
        raise ValueError("Missing or repeated benchmark family")
    output = {}
    for family, label in EXPECTED.items():
        p = paths[family]
        d = load_json(p)
        if type(d) is not dict or d.get("scope") != label:
            raise ValueError("Fixture proof has incorrect scope")
        if family=="core":
            fixed = {"drift_compare_fixture","rest_read_fixture","sdk_pinned_source_fixture"}
            if d.get("warmup") != 50 or type(d.get("cases")) is not dict or set(d["cases"]) != fixed:
                raise ValueError("Missing core cases or warm-up")
            normalized = {k:series(d["cases"][k]) for k in sorted(fixed)}
            rss = d.get("rss_kib")
        else:
            normalized = {"fixture":series(d.get("series"))}
            rss = d.get({"stdio":"rss_upper_bound_kib_linux","http":"peak_rss_kib_linux",
                         "offline":"peak_rss_linux_kib"}[family])
        if not value(rss) or rss <= 0 or rss>512*1024:
            raise ValueError("Invalid or excessive local RSS")
        extra = {}
        if family in {"stdio","http"}:
            h = d.get("cold_handshake" if family=="stdio" else "handshake")
            keys = ("p50_ms","p95_ms","p99_ms")
            if (type(h) is not dict or h.get("n")!=3 or any(not value(h.get(k)) for k in keys)
                    or not h["p50_ms"]<=h["p95_ms"]<=h["p99_ms"]<=12000):
                raise ValueError("Invalid handshake sample")
            extra["handshake"] = {"n":3, **{k:h[k] for k in keys}, "p95_target_ms":1000,
                                  "target_met":h["p95_ms"]<=1000}
            if family=="http" and not extra["handshake"]["target_met"]:
                raise ValueError("HTTP handshake missed its budget")
        if family=="offline":
            restore = d.get("verified_restore_ms")
            if type(restore) is not list or len(restore)!=3 or any(not value(n) or n>60000 for n in restore):
                raise ValueError("Restore exceeded its budget or was not observed")
            extra["verified_restore_ms"] = restore
        output[family] = {"scope":label,"samples":normalized,"warmup_per_series":50,
                          "rss_kib":rss,"input_sha256":sha(read(p)),**extra}
    return output


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL).decode("ascii").strip()


def build(root, candidate, wheel, schema, metrics):
    if type(candidate) is not str or not SHA1.fullmatch(candidate):
        raise ValueError("An exact candidate SHA is required")
    if git(root,"rev-parse","HEAD")!=candidate or git(root,"status","--short","--untracked-files=no"):
        raise ValueError("Checkout does not match the candidate")
    scored = benchmarks(metrics)
    audited = load_json(schema)
    assert_report(audited)
    if wheel.suffix!=".whl":
        raise ValueError("Expected the built wheel")
    data = read(wheel)
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.namelist()
            if (len(members) != len(set(members))
                    or "simmer_master/mcp_stdio.py" not in members
                    or not any(re.fullmatch(r"simmer_master-[0-9.]+\.dist-info/WHEEL",name) for name in members)):
                raise ValueError("Wheel does not contain the expected distribution")
    except BadZipFile as exc:
        raise ValueError("Invalid wheel archive") from exc
    frozen = git(root,"rev-parse",FROZEN+"^{commit}")
    return {"schema_version":1,"candidate_sha":candidate,"candidate_tree":git(root,"rev-parse","HEAD^{tree}"),
            "documentary_baseline_sha":frozen,"lane":"DEVELOPMENT_SOFTWARE_EVIDENCE",
            "runtime_versions":{"mcp":version("mcp"),"python":platform.python_version(),"os":platform.system()},
            "wheel":{"size_bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()},
            "files":{path:sha(read(root/path)) for path in FILES},
            "frozen_audit":{"scope":"static_contracts_only", "input_sha256":sha(read(schema)),
                            "cards":audited["cards"],"inventory":audited["inventory"],"contracts":audited["contracts"]},
            "benchmark":scored,
            "coverage":{"documented_inventory":audited["inventory"],"planned_contracts":audited["contracts"],
                        "authentic_provider_denominator":"NOT_ESTABLISHED","operational_pass_count":None},
            "protection":{"verification":"DEFERRED","required_contexts":{k:"NOT_VERIFIED" for k in CONTEXTS}},
            "external":{"openclaw":"DEFERRED","provider":"DEFERRED","independent_audit":"DEFERRED"},
            "provider_entitlement":"NOT_VERIFIED","release_state":"BLOCKED_EXTERNAL_CERTIFICATION",
            "promotion_authorized":False}


def require_promotion(_):
    # This command can never accept a JSON label, local fixture or its own
    # manifest as an attestation from an independent authorized producer.
    raise PermissionError("Promotion remains blocked: trusted external checks are not configured")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("."))
    parser.add_argument("--candidate-sha",required=True)
    parser.add_argument("--wheel",type=Path,required=True)
    parser.add_argument("--schema-audit",type=Path,required=True)
    for k in EXPECTED:
        parser.add_argument("--" + k,type=Path,required=True)
    parser.add_argument("--require-promotion",action="store_true")
    args = parser.parse_args()
    try:
        report = build(args.root,args.candidate_sha,args.wheel,args.schema_audit,{k:getattr(args,k) for k in EXPECTED})
        if args.require_promotion:
            require_promotion(report)
        print(canonical(report).decode("ascii"))
    except PermissionError:
        parser.exit(3,"Promotion blocked; no trusted external attestations verified.\n")
    except (ValueError,OSError,TypeError,subprocess.CalledProcessError):
        parser.exit(2,"Evidence refused; candidate, file integrity or observation budget did not pass.\n")


if __name__=="__main__":
    main()
