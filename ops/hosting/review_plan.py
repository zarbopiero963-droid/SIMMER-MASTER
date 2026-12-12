"""Generate a non-deployable hosting review for the offline replay candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

PROFILE_FILE = Path(__file__).with_name("profiles.json")
PROFILES = {"linux-vps", "windows-vps", "compose", "render", "railway", "fly", "koyeb",
            "digitalocean", "primeclaws"}
CLOUD = {"render", "railway", "fly", "koyeb", "digitalocean", "primeclaws"}
PIN = re.compile(r"[a-f0-9]{64}")
COMMIT = re.compile(r"[a-f0-9]{40}")
QUALIFICATIONS = {"R26_LOCAL_ONLY", "R26_HOSTED_CI_ONLY", "DOCUMENTED_NOT_DEPLOYED",
                  "ACCOUNT_HOST_NOT_RECHECKED"}
WORKLOADS = {"manual_native_replay", "compose_offline_replay", "worker_no_listener", "machine_no_services"}
DOC_HOSTS = {"www.freedesktop.org", "learn.microsoft.com", "docs.docker.com", "render.com",
             "docs.railway.com", "fly.io", "docs.fly.io", "www.koyeb.com", "docs.digitalocean.com"}
NEEDS = {"cost_approval", "host_identity", "capacity", "private_state", "restore_probe",
         "no_public_route", "residual_billing_check", "private_registry", "persistent_storage"}


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Duplicate hosting profile field")
        out[key] = value
    return out


def load(raw):
    obj = json.loads(raw, object_pairs_hook=unique)
    if type(obj) is not dict or set(obj) != {"schema", "profiles"} or type(obj["schema"]) is not int or obj["schema"] != 1:
        raise ValueError("Unknown hosting profile schema")
    rows = obj["profiles"]
    if type(rows) is not dict or rows.keys() != PROFILES:
        raise ValueError("Incomplete hosting profiles")
    for profile, row in rows.items():
        fields = {"reference", "workload", "storage_proof", "qualification", "stop_policy", "needs"}
        if type(row) is not dict or row.keys() != fields:
            raise ValueError("Unsupported profile field")
        ref = row["reference"]
        if ref is None and profile != "primeclaws":
            raise ValueError("Provider documentation is missing")
        if ref is not None:
            url = urlsplit(ref)
            if url.scheme != "https" or url.netloc not in DOC_HOSTS or url.query or url.fragment:
                raise ValueError("Reference must be an official documentation URL")
        if row["workload"] not in WORKLOADS or row["qualification"] not in QUALIFICATIONS:
            raise ValueError("Unsupported workload or qualification")
        if type(row["storage_proof"]) is not str or not re.fullmatch(r"[a-z_]{8,100}", row["storage_proof"]):
            raise ValueError("Invalid storage prerequisite")
        needed = row["needs"]
        if type(needed) is not list or not set(needed) <= NEEDS or len(set(needed)) != len(needed):
            raise ValueError("Unsupported prerequisite")
        if profile in CLOUD:
            if row["qualification"] not in {"DOCUMENTED_NOT_DEPLOYED", "ACCOUNT_HOST_NOT_RECHECKED"}:
                raise ValueError("Cloud profile has no qualifying deployment evidence")
            if row["stop_policy"] != "BILLING_RECHECK_REQUIRED" or not {
                "cost_approval", "no_public_route", "restore_probe", "residual_billing_check",
            } <= set(needed):
                raise ValueError("Cloud profile removed a mandatory approval gate")
        elif row["stop_policy"] != "MANUAL_STOP":
            raise ValueError("Unsupported local stop policy")
    return rows


def review(profile, commit, wheelhouse, raw=None):
    if not COMMIT.fullmatch(commit) or not PIN.fullmatch(wheelhouse):
        raise ValueError("An exact candidate commit and trusted wheelhouse manifest SHA-256 are required")
    raw = PROFILE_FILE.read_bytes() if raw is None else raw
    profiles = load(raw)
    if profile not in profiles:
        raise ValueError("Unknown hosting profile")
    row = profiles[profile]
    return {
        "profile": profile,
        "mode": "OFFLINE_REVIEW_ONLY",
        "scope": "synthetic_replay",
        "deployable": False,
        "live_enabled": False,
        "public_ingress": False,
        "provider_credentials": False,
        "provider_calls": 0,
        "running_services": 0,
        "replicas_requested": 0,
        "writers_max_in_future_qualification": 1,
        "cost_approved": False,
        "operational_state_transfer": False,
        "candidate_sha": commit,
        "wheelhouse_manifest_sha256": wheelhouse,
        "profiles_sha256": hashlib.sha256(raw).hexdigest(),
        "reference": row["reference"],
        "workload": row["workload"],
        "qualification": row["qualification"],
        "storage_proof_required": row["storage_proof"],
        "stop_policy": row["stop_policy"],
        "unmet_prerequisites": sorted(row["needs"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, choices=sorted(PROFILES))
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--wheelhouse-sha256", required=True)
    opt = parser.parse_args()
    print(json.dumps(review(opt.profile, opt.candidate_sha, opt.wheelhouse_sha256), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
