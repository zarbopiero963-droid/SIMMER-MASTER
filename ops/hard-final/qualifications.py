"""Generate/check U40 release triage without promoting historical HARD REAL evidence."""
import argparse
from collections import Counter
import csv
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E = ROOT / "evidence" / "total-reconciliation-20261218"
INPUT = E / "HARD_REAL_24_CURRENT_CANDIDATE_CROSSWALK.csv"
HISTORICAL = ROOT / "evidence" / "provider-coverage-20261209" / "HARD_REAL_24_QUALIFICATION.csv"
OUT = E / "HARD_FINAL_U40_PROFILE_MATRIX.csv"
BASE = "b8d803eb6dc3b91d0f2f5a588db863c72d7ce03e"
SCOPES = {
    "01": "Fresh installed Python artifact in isolated Linux namespace, no Simmer SDK",
    "07": "Private exact PAPER tool list and empty core without Simmer",
    "14": "Two isolated local PAPER accounts; second owner of same asset in same account denied",
    "15": "Forced child exit inside local matching, reopen database and verify atomicity",
    "21": "Local crash/reopen only; #124 host transfer is older independent offline evidence",
    "24": "No routes/egress, explicit denial under private fixture profiles; no LIVE requests",
}
BLOCKS = {
    "05": "No owner-approved remote MCP configuration; owner Plus capability is confirmed",
    "11": "Specific current 102-C SIM_WRITE approval and evidence required",
    "13": "Specific current 102-C SIM_WRITE approval and authentic replay evidence required",
}
LIMITED_PRIOR = {
    "08": "Prior authenticated read evidence #102 comment 7908320554 only",
    "09": "Prior authenticated Piero Agent read #102 comment 7908320554 only",
    "10": "Prior read parity sample #102 comment 7908320554 only",
    "17": "Private synthetic OAuth revocation, not a real client #77 comment 7909858271",
    "18": "Private synthetic OAuth and sampled public WS reconnect, not client TLS #151",
    "20": "Short sampled public WebSocket observations #146 and #151, not a 24h soak",
    "23": "Short isolated OAuth capacity sample #77 comment 7910117102, not candidate H24 sizing",
}
def records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))

def generate():
    data = records(INPUT)
    historical = records(HISTORICAL)
    ids = [f"HRM-{n:02}" for n in range(1, 25)]
    if [r["id"] for r in data] != ids or [r["id"] for r in historical] != ids:
        raise ValueError("HISTORICAL_GATE_IDS_DRIFT")
    if Counter(r["esito_storico"] for r in data) != {"PASS":9,"BLOCKED":2,"NOT_RUN":13}:
        raise ValueError("HISTORICAL_COUNTS_DRIFT")
    result = io.StringIO(newline="")
    fields = ("id","function","historical_status","historical_sha","historical_receipt",
              "historical_independent_review","base_sha","authentic_candidate_status",
              "fixture_scope_u40","limited_prior_evidence","blocker_if_any","roadmap",
              "required_for_requalification")
    writer = csv.DictWriter(result, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for r,h in zip(data,historical):
        if (r["esito_storico"],r["sha_storico"],r["ricevuta_archiviata"],
                r["verifica_indipendente_archiviata"]) != (
                    h["result"],h["candidate"],h["receipt"],h["independent_review"]):
            raise ValueError("HISTORICAL_EVIDENCE_DRIFT")
        n = r["id"][-2:]
        writer.writerow(dict(id=r["id"],function=h["function"],historical_status=h["result"],
            historical_sha=h["candidate"],historical_receipt=h["receipt"],
            historical_independent_review=h["independent_review"],base_sha=BASE,
            authentic_candidate_status="BLOCKED" if n in BLOCKS else "NOT_RUN",
            fixture_scope_u40=SCOPES.get(n,""),limited_prior_evidence=LIMITED_PRIOR.get(n,""),
            blocker_if_any=BLOCKS.get(n,""),roadmap=r["piano_E"],
            required_for_requalification=r["criterio_di_riqualifica"]))
    return result.getvalue()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rendered = generate()
    if args.check:
        if OUT.read_bytes() != rendered.encode("utf-8"):
            raise SystemExit("U40_PROFILE_MATRIX_DRIFT")
        print("U40_MATRIX_OK: 24 rows; historical 9 PASS, 2 BLOCKED, 13 NOT_RUN; 0 candidate authentic PASS")
    else:
        print(rendered, end="")

if __name__ == "__main__":
    main()
