"""Verify manual source-review evidence without inferring test coverage."""
import csv
import re
from pathlib import Path

from reconciliation_rest import BASE, ROOT

EVIDENCE = ROOT/"evidence/reconciliation-0010/mcp-handlers"


def rows(path, separator=","):
    with path.open(newline="",encoding="utf-8") as file:
        return list(csv.DictReader(file,delimiter=separator))


def run():
    baseline={r["id"] for r in rows(ROOT/"FULL_COVERAGE_MATRIX.csv") if r["record_kind"]=="INVENTORY"}
    expected = {key for key in baseline if not key.startswith(("REST-","SDK-"))}
    extra=rows(EVIDENCE/"OTHER_INVENTORY_REVIEW.tsv","\t")
    if len(baseline)!=367 or len(extra)!=56 or {x["id"] for x in extra}!=expected:
        raise ValueError("Non-REST/SDK exact key reconciliation drift")
    for x in extra:
        if x["audited_sha"]!=BASE or any(not v for v in x.values()):
            raise ValueError("Empty review field or unexpected subject tree")
        for field in ("related_path_symbol","evidence_or_test"):
            for ref in x[field].split("; "):
                path = ref.split(":",1)[0].split("#",1)[0].strip()
                if path.startswith(("src/","tests/","audit/","docs_acquired/","evidence/","roadmap/")):
                    p=(ROOT/path).resolve()
                    if not p.is_relative_to(ROOT) or not p.is_file():
                        raise ValueError(f"Unresolved source evidence: {path}")
    plan=(ROOT/"roadmap/HARD_MATH_QA.md").read_text(encoding="utf-8")
    ids=set(re.findall(r"^\| (HARD_\w+) \|",plan,re.M))
    reviewed=rows(EVIDENCE/"HARD_SUITE_REVIEW.tsv","\t")
    matrix=rows(ROOT/"MASTER_TEST_COVERAGE.csv")
    if len(matrix)!=21 or len(reviewed)!=10 or {r["suite"] for r in reviewed}!=ids:
        raise ValueError("Suite denominator drift")
    states={r["suite"]:r["coverage_review"] for r in matrix}
    for r in reviewed:
        if (r["position_at_static_review"]!=states[r["suite"]] or
                not r["exact_sources"] or not r["objective_closure"] or not r["remaining_gap"]):
            raise ValueError(f"Incomplete or inconsistent suite review: {r['suite']}")
    if any(states[s]!="NOT_RUN" for s in ("HARD_REAL_MCP","H24 ≥24h","Audit finale indipendente")):
        raise ValueError("Unwarranted change to authentic gates")


if __name__=="__main__":
    run()
