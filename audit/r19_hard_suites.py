"""Record separate executable HARD suites without promoting local evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
ISOLATED = "hard.test_r19_isolated.IsolatedHard."
SUITES = {
    "HARD_MATHEMATICAL": ("hard.test_dutching_optimal", "hard.test_dutching_reprice",
                          "hard.test_venue_fee_review"),
    "HARD_ADVERSARIAL": ("hard.test_r17_mcp_scope", "hard.test_pr26_review_receipts",
                         "pr06_sim_order_runtime_test.SimOrderTests.test_fail_closed_scope_mode_size_and_fields"),
    "HARD_REGRESSION": ("pr02_review_regression_test", "hard.test_dutching_maximin_mcp", "pr09_orders_test"),
    "HARD_TIMEOUT": (ISOLATED + "test_transport_timeout_phase_dns_tls_and_total_deadline",
                     ISOLATED + "test_http_status_retry_after_without_retry",
                     ISOLATED + "test_mock_write_timeout_or_unavailability_retains_ambiguous_intent"),
    "HARD_CONCURRENCY": ("r06_managed_accounting_test.ManagedAccounting.test_concurrent_sim_holds_never_overcommit_shared_cap",
                         "pr06_sim_order_runtime_test.SimOrderTests.test_concurrent_one_shot",
                         "hard.test_pr26_review_receipts.DurableReview.test_one_receipt_under_32_concurrent_attempts"),
    "HARD_RECOVERY": ("hard.test_r18_qualification", "r05_journal_fence_test",
                      ISOLATED + "test_replay_durable_state_after_locked_db_and_injected_enospc"),
    "HARD_PROVIDER_PARITY": ("r02_sdk_routes_test",),
    "HARD_PROPERTY_BASED": (),
    "HARD_FUZZING": (ISOLATED + "test_seeded_json_grammar",),
    "HARD_STRESS": (ISOLATED + "test_bounded_journal_load_keeps_exactly_one_claim_per_key",),
}
CORPORA = {
    "historical_dutching_settlement": (
        "tests/mathematical/run_corpus.py", "evidence/math-qa/synthetic_corpus_v1.json", "total_distinct",
    ),
    "maximin_preview": (
        "tests/mathematical/run_maximin_preview.py", "evidence/maximin-mcp/corpus_v1.json", "distinct",
    ),
}


class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes[test.id()] = "PASS"


def unit(selection):
    sys.path[:0] = [str(ROOT / path) for path in ("tests", "tests/hard", "tests/fast", "src")]
    tests = unittest.defaultTestLoader.loadTestsFromNames(selection)
    result = unittest.TextTestRunner(resultclass=Result, verbosity=2).run(tests)
    print("R19_CASES=" + json.dumps(result.outcomes, sort_keys=True))
    return int(not result.wasSuccessful() or bool(result.skipped)
               or not result.testsRun or len(result.outcomes) != result.testsRun)


def child(args, output):
    result = subprocess.run([sys.executable, *args], cwd=ROOT, timeout=360,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    output.write_bytes(result.stdout)
    if result.returncode:
        print(result.stdout.decode("utf-8", errors="replace"), file=sys.stderr)
        raise RuntimeError(f"Local evidence failed: {output.name}")
    return hashlib.sha256(result.stdout).hexdigest()


def run(output, commit):
    output.mkdir(parents=True, exist_ok=False)
    report = {"commit": commit, "schema": 1, "authentic_provider": "NOT_RUN",
              "authentic_hard_real_mcp": "0/24", "suites": {}}
    for name, selection in SUITES.items():
        entry = {"mode": "fixture_only", "authentic": "NOT_RUN"}
        report["suites"][name] = entry
        if selection:
            log = output / (name + ".log")
            entry["log_sha256"] = child([__file__, "--unit", *selection], log)
            records = [line.removeprefix("R19_CASES=") for line in log.read_text(encoding="utf-8").splitlines()
                       if line.startswith("R19_CASES=")]
            cases, = records
            entry["local_cases"] = json.loads(cases)
            entry["local_status"] = "PASS"
        else:
            entry["mode"] = "offline_mathematical"
            entry["corpora"] = {}
            for label, (runner, manifest, count_field) in CORPORA.items():
                log = output / (label + ".json")
                digest = child([runner, "--expect", manifest], log)
                report_data = json.loads(log.read_bytes())
                if report_data[count_field] != 100000:
                    raise ValueError(f"Unexpected distinct count: {label}")
                entry["corpora"][label] = {
                    "distinct": report_data[count_field], "sha256": digest, "manifest": manifest,
                }
            entry["local_status"] = "PASS"
            entry["count_interpretation"] = "distinct within each corpus; not a cross-corpus union"
        if name == "HARD_PROVIDER_PARITY":
            entry["authentic_blocker"] = "Requires authorized provider and exact-candidate evidence; offline SDK is not it"
        print(f"{name}: {entry['local_status']} ({entry['mode']}); authentic NOT_RUN", flush=True)
    (output / "suite_report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                              encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", nargs="+")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--commit")
    args = parser.parse_args()
    if args.unit:
        sys.exit(unit(args.unit))
    if args.out is None or args.commit is None:
        parser.error("--out and --commit required")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if args.commit != commit:
        parser.error("commit does not match local checkout")
    if os.environ.get("SIMMER_SDK_RUNTIME_TEST") != "1":
        parser.error("pinned SDK fixture test must be enabled")
    run(args.out, commit)
