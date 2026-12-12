"""Non-attesting, exact-candidate preparation for R21. No external connection."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from audit.r20_candidate import HRM
from audit.release_evidence import require_promotion

R20 = {
    "artifact_id": 15922070347,
    "artifact_sha256": "4b5310db1c1c80fda7d6d2e0125604ed413828f8563763e3e0f394f272951a71",
    "commit": "a522229cea57d8ab6b10c91b06ace4ce6eb9d99b",
    "development_merge": "46d01ef2939a5833b62c0965190d9325471de623",
    "tree": "33bf33f09d482b4b3abaabd3f985256721a9db47",
    "wheel_sha256": "e326cd3a5e6cc45c7eec05dc5eed94c1ad288495c764c909e60b7920e316dc71",
    "workflow_run_id": 47493877366,
}
LOCK = "evidence/residual-r21/candidate.json"
MATRIX = "MASTER_CERTIFICATION_MATRIX.csv"
PLAN = "evidence/reconciliation-0010/closure-plan/HARD_REAL_CASE_PLAN.tsv"
BLOCKERS = {
    "STAGING_INSTALL": "HOST_AND_INSTALL_CONSENT",
    "STAGING_SERVICE": "PRIVATE_SERVICE_CONSENT",
    "STAGING_NETWORK": "AUTHORIZED_PRIVATE_REACHABILITY_AND_TLS",
    "AUTH_SCOPE": "AUTHORIZED_IDENTITY_AND_SCOPES",
    "CLIENT_CHATGPT": "SITE_OR_CONNECTOR_AND_AUTHORIZED_PRIVATE_ROUTE",
    "CLIENT_OPENCLAW": "AUTHORIZED_OPENCLAW_CLIENT_AND_ROUTE",
    "CLIENT_DISCOVERY": "AUTHORIZED_CLIENTS_AND_SCOPES",
    "CLIENT_READ": "AUTHORIZED_CLIENT_AND_READ_SURFACE",
    "PROVIDER_READ": "PROVIDER_READ_SCOPE_AND_ACCOUNT",
    "PROVIDER_READ_PARITY": "AUTHORIZED_PROVIDER_READ_AND_CONTRACT_PARITY",
    "SIM_SEPARATE_OWNER_APPROVAL": "SEPARATE_OWNER_SIM_AUTHORIZATION",
    "STAGING_MULTI_CLIENT": "AUTHORIZED_CLIENTS_AND_SCOPE_ISOLATION",
    "STAGING_ISOLATION": "AUTHORIZED_PRIVATE_ENVIRONMENT_AND_TEST_IDENTITIES",
    "STAGING_DISRUPTIVE": "AUTHORIZED_FAULT_WINDOW_AND_RESTORE",
    "AUTH_SCOPE_REVOCATION": "AUTHORIZED_GRANT_REVOCATION_TEST",
    "CLIENT_RECONNECT": "AUTHORIZED_CLIENTS_AND_GRANT",
    "STAGING_H24_SEPARATE": "AUTHORIZED_PRIVATE_24H_WINDOW",
    "STAGING_ROLLBACK_SEPARATE": "AUTHORIZED_UPDATE_AND_ROLLBACK_WINDOW",
    "STAGING_PERFORMANCE_SEPARATE": "AUTHORIZED_LOAD_AND_LATENCY_BUDGET",
    "STAGING_TELEMETRY_SEPARATE": "AUTHORIZED_TELEMETRY_AND_RESOURCE_BUDGET",
    "STAGING_NEGATIVE_NO_REAL_EFFECT": "AUTHORIZED_PRIVATE_ENVIRONMENT_NO_LIVE_PATH",
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args]).decode("utf-8").strip()


def records(path, delimiter):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file, delimiter=delimiter))


def check_artifact(path, expected):
    with path.open("rb") as stream:
        if sha256_stream(stream) != expected:
            raise ValueError("Artifact bytes differ from the recorded R20 evidence")


def sha256_stream(stream):
    h = sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def prepare(root, *, archive=None, wheel=None):
    lock = json.loads((root / LOCK).read_bytes())
    if lock != R20:
        raise ValueError("R20 candidate lock does not match the reviewed CI metadata")
    head = git(root, "rev-parse", "HEAD")
    if git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Review preparation requires a clean tracked tree")
    if (git(root, "rev-parse", lock["commit"] + "^{tree}") != lock["tree"] or
            git(root, "rev-parse", lock["development_merge"] + "^{tree}") != lock["tree"] or
            git(root, "rev-parse", lock["development_merge"] + "^2") != lock["commit"] or
            git(root, "diff", "--name-only", lock["development_merge"], head, "--",
                "src", "pyproject.toml", "ops", "Dockerfile", MATRIX, PLAN)):
        raise ValueError("Candidate ancestry, runtime or immutable criteria differ")
    git(root, "merge-base", "--is-ancestor", lock["development_merge"], head)
    if archive is not None:
        check_artifact(archive, lock["artifact_sha256"])
    if wheel is not None:
        check_artifact(wheel, lock["wheel_sha256"])
    criteria = records(root / MATRIX, ",")
    plan = records(root / PLAN, "\t")
    if (tuple(row["case_id"] for row in plan) != HRM or tuple(row["id"] for row in criteria) != HRM
            or any(row["status"] != "NOT_RUN" for row in criteria)):
        raise ValueError("Expected the frozen 24-case matrix in NOT_RUN")
    cases = {}
    for baseline, row in zip(criteria, plan, strict=True):
        if row["authentic_status_at_static_review"] != "NOT_RUN" or row["lane"] not in BLOCKERS:
            raise ValueError("A case lacks an explicit unverified prerequisite")
        for field in ("authorization_and_prerequisites", "objective_evidence_required"):
            if not row[field].strip():
                raise ValueError("A case lacks evidence requirements")
        cases[row["case_id"]] = {
            "status": "NOT_RUN",
            "authorization": "NOT_VERIFIED",
            "prerequisite": BLOCKERS[row["lane"]],
            "objective_evidence": row["objective_evidence_required"],
            "acceptance": baseline["acceptance"],
            "candidate_commit": lock["commit"],
        }
    cases["HRM-05"]["additional_acceptance"] = (
        "Genuine ChatGPT chat -> authorized plugin -> exact private Python gateway -> "
        "official Simmer health -> same request_id in chat and authentic server trace; "
        "record Android separately; no fixture, Python replacement or disconnected Site"
    )
    return {
        "stage": "R21_OFFLINE_PREPARATION_ONLY", "records_commit": head, "candidate": lock,
        "byte_verification": {"zip": "PASS_DIGEST_ONLY" if archive is not None else "NOT_READ",
                              "wheel": "PASS_DIGEST_ONLY" if wheel is not None else "NOT_READ"},
        "cases": cases, "authentic_pass": 0, "required_cases": 24,
        "independent_review": "NOT_RUN", "release_state": "BLOCKED_EXTERNAL_CERTIFICATION",
        "promotion_authorized": False, "live_enabled": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--require-promotion", action="store_true")
    args = parser.parse_args()
    evidence = prepare(Path.cwd(), archive=args.archive, wheel=args.wheel)
    if args.require_promotion:
        try:
            require_promotion(evidence)
        except PermissionError:
            parser.exit(3, "R21 promotion blocked pending authentic certification.\n")
    print(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
