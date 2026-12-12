"""Attest a development candidate's exact bytes; never authorize promotion."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from audit.operational_matrix_seed import load
from audit.release_evidence import assert_report, require_promotion
from audit.r19_hard_suites import SUITES

TRACE = "5488d03d9a2cb7e44617a4d229f8196761e3bf82"
R19 = "022569e16c2037e72684aa876f26f1bc86e5e94c"
DOSSIER = "evidence/reconciliation-0010/dossier/"
FROZEN = (
    "FULL_COVERAGE_MATRIX.csv", "contracts/mcp", "MASTER_CERTIFICATION_MATRIX.csv",
    "MASTER_TEST_COVERAGE.csv", "MASTER_GAP_REGISTER.csv",
    DOSSIER + "RESIDUAL_WORK.tsv", DOSSIER + "GAP_OWNERS.tsv",
    DOSSIER + "master_dossier_summary.json", DOSSIER + "generated.sha256",
)
DENY = ("src/simmer_master/financial-deny-v1.json", "src/simmer_master/financial_policy.py",
        "src/simmer_master/policy.py", "src/simmer_master/mcp/oauth.py")
HRM = tuple(f"HRM-{i:02}" for i in range(1, 25))


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def require(pred, message):
    if not pred:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def wheel_proof(root, commit, file):
    require(file.suffix == ".whl" and 0 < file.stat().st_size <= 10_000_000, "Invalid wheel file")
    listing = git(root, "ls-tree", "-r", "--name-only", "-z", commit, "--", "src/simmer_master")
    tracked = [path.decode("utf-8") for path in listing.split(b"\0") if path]
    expected = {p.removeprefix("src/"): p for p in tracked}
    with ZipFile(file) as wheel:
        all_names = wheel.namelist()
        require(len(all_names) == len(set(all_names)) and len(all_names) <= 1024, "Duplicate or excessive wheel files")
        names = {name for name in all_names if name.startswith("simmer_master/")}
        require(names == set(expected), "Wheel source members disagree with candidate tree")
        require(all(name in names or re.fullmatch(r"simmer_master-[0-9.]+\.dist-info/[A-Za-z0-9_.-]+", name)
                    for name in all_names), "Unexpected wheel member")
        for name, path in expected.items():
            raw = git(root, "show", f"{commit}:{path}")
            require(wheel.getinfo(name).file_size == len(raw) and wheel.read(name) == raw,
                    f"Wheel member differs: {name}")
        entry_points = [n for n in all_names if n.endswith("/entry_points.txt")]
        require(len(entry_points) == 1, "Entry-points metadata absent")
        raw = wheel.read(entry_points[0]).decode("utf-8")
        require(all(line in raw.splitlines() for line in
                    ("simmer-master-mcp = simmer_master.mcp_stdio:main",
                     "simmer-master-http = simmer_master.mcp.http:main",
                     "simmer-master-offline = simmer_master.ops.cli:main")),
                "Missing wheel entry point")
    return {"name": file.name, "sha256": digest(file), "bytes": file.stat().st_size,
            "source_members": len(expected)}


def qualify(root, commit, wheel, evidence):
    require(re.fullmatch(r"[a-f0-9]{40}", commit) and
            git(root, "rev-parse", "HEAD").decode("ascii").strip() == commit and
            not git(root, "status", "--porcelain", "--untracked-files=no"), "Checkout is dirty or mismatched")
    require(not git(root, "diff", "--name-only", TRACE, commit, "--", *FROZEN), "Frozen traceability was modified")
    require(not git(root, "diff", "--name-only", R19, commit, "--", *DENY), "Policy should not change in R20")
    inv, contracts = load(root)
    with (root / "MASTER_CERTIFICATION_MATRIX.csv").open(newline="", encoding="utf-8") as file:
        matrix = list(csv.DictReader(file))
    require(tuple(row["id"] for row in matrix) == HRM and all(row["status"] == "NOT_RUN" for row in matrix),
            "Authentic certification matrix changed")
    summary = json.loads((root / (DOSSIER + "master_dossier_summary.json")).read_bytes())
    require(summary["audited_keys"] == len(inv) + len(contracts) + 1 == 505 and summary["certification_pass"] == 0,
            "Historical denominator differs")
    assert_report(json.loads((evidence / "v31.json").read_bytes()))
    log = (evidence / "tests.log").read_text(encoding="utf-8")
    runs = [int(x) for x in re.findall(r"^Ran ([1-9][0-9]*) tests? in ", log, re.M)]
    require(len(runs) == 3 and log.splitlines().count("OK") == 3 and
            not re.search(r"\.\.\. (?:skipped|expected failure|unexpected success)|^FAILED", log, re.M),
            "A test suite is missing, failed or skipped")
    hard = json.loads((evidence / "hard" / "suite_report.json").read_bytes())
    require(hard["commit"] == commit and hard["authentic_provider"] == "NOT_RUN" and
            hard["authentic_hard_real_mcp"] == "0/24" and set(hard["suites"]) == set(SUITES),
            "Wrong-commit or non-offline HARD report")
    for suite, row in hard["suites"].items():
        require(row["local_status"] == "PASS" and row["authentic"] == "NOT_RUN", "Missing HARD result")
        if SUITES[suite]:
            require(row["local_cases"] and set(row["local_cases"].values()) == {"PASS"} and
                    row["log_sha256"] == digest(evidence / "hard" / (suite + ".log")), "HARD log differs")
        else:
            require(set(row["corpora"]) == {"historical_dutching_settlement", "maximin_preview"},
                    "Both historical corpora are required")
            for label, item in row["corpora"].items():
                require(item["distinct"] == 100000 and
                        item["sha256"] == digest(evidence / "hard" / (label + ".json")),
                        "Historical corpus evidence differs")
    return {"candidate_commit": commit,
            "candidate_tree": git(root, "rev-parse", "HEAD^{tree}").decode("ascii").strip(),
            "trace_baseline": TRACE, "audited_keys": 505, "runtime_coverage": "NOT_CERTIFIED",
            "qualification": "DEVELOPMENT_ONLY", "wheel": wheel_proof(root, commit, wheel),
            "local_tests": dict(zip(("fast", "hard", "root"), runs)),
            "tests_log_sha256": digest(evidence / "tests.log"),
            "hard_report_sha256": digest(evidence / "hard" / "suite_report.json"),
            "authentic": dict.fromkeys(HRM, "NOT_RUN"),
            "hosted_chatgpt": "NOT_RUN", "openclaw_external": "NOT_RUN",
            "release_state": "BLOCKED_EXTERNAL_CERTIFICATION", "promotion_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--require-promotion", action="store_true")
    args = parser.parse_args()
    report = qualify(Path.cwd(), args.commit, args.wheel, args.evidence)
    if args.require_promotion:
        try:
            require_promotion(report)
        except PermissionError:
            parser.exit(3, "Promotion blocked; no trusted external evidence configured.\n")
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
