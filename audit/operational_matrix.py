"""Combine frozen denominators with evidence-backed reviewed rows, never by inference."""
import argparse
import ast
import csv
import hashlib
import json
from pathlib import Path
import sys

from operational_matrix_seed import rows_for

STATUS = {"IMPLEMENTED_PROVIDER", "IMPLEMENTED_LOCAL", "FIXTURE_ONLY", "PARTIAL", "NOT_IMPLEMENTED",
          "BLOCKED_AUTHORIZATION", "BLOCKED_PLAN", "BLOCKED_PROVIDER_CONTRACT", "NOT_SUPPORTED"}
VERIFY = {"NOT_RUN", "BLOCKED_AUTHORIZATION", "BLOCKED_PLAN", "BLOCKED_PROVIDER_CONTRACT", "NOT_APPLICABLE"}
EXTRA = ("implementation_status","source_file","symbol","official_snapshot","official_sha256","free","pro","elite",
         "sim","live","wallet","synthetic_test","authentic_test","evidence","limitation","next_action")
HEAD = ("kind","id","baseline_source","baseline_route","baseline_sdk_method","planned_mcp_tool","roadmap_pr","review_status",*EXTRA)


def safe_file(root, name):
    candidate=(root/name).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise ValueError(f"Unresolved tracked evidence path: {name}")
    return candidate


def checked_review(root, records, baseline):
    result={}
    for entry in records:
        if set(entry)!={"keys",*EXTRA}:
            raise ValueError("Unexpected review evidence fields")
        row = {k:entry[k] for k in EXTRA}
        if (any(type(v) is not str or not v.strip() for v in row.values())
                or row["implementation_status"] not in STATUS or row["authentic_test"] not in VERIFY):
            raise ValueError("Unverified or invalid review classification")
        if row["live"]!="OFF":
            raise ValueError("Unsupported production state")
        files=[safe_file(root,row[k]) for k in ("source_file","official_snapshot","synthetic_test","evidence")]
        if hashlib.sha256(files[1].read_bytes()).hexdigest()!=row["official_sha256"]:
            raise ValueError("Official archived snapshot hash drift")
        tree=ast.parse(files[0].read_text(encoding="utf-8"))
        scope=tree
        for symbol in row["symbol"].split("."):
            scope=next((x for x in getattr(scope,"body",[]) if isinstance(x,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))
                        and x.name==symbol),None)
            if scope is None:
                raise ValueError(f"Unknown code symbol: {row['symbol']}")
        keys=entry["keys"]
        if type(keys) is not list or not keys:
            raise ValueError("Reviewed evidence must be explicitly assigned")
        linked=set()
        for key in keys:
            if type(key) is not list or len(key)!=2 or any(type(v) is not str for v in key):
                raise ValueError("Unexpected review key shape")
            k=tuple(key)
            if k not in baseline or k in result:
                raise ValueError(f"Duplicate or unknown review key: {k}")
            linked.add(baseline[k][5])
            result[k]=row
        if len(linked)!=1 or not next(iter(linked)):
            raise ValueError("Evidence cannot implicitly certify related tools")
    return result


def build(root, out, *, records=None):
    root=Path(root).resolve()
    rows=list(rows_for(root))
    baseline={line[:2]:line for line in rows}
    if records is None:
        records=json.loads((root/"audit/parity/priority-01.json").read_text(encoding="utf-8"))
    review=checked_review(root,records,baseline)
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow(HEAD)
    pending={"authentic_test":"NOT_RUN","next_action":"Review source, runtime and provenance before classification"}
    for row in rows:
        meta=review.get(row[:2])
        writer.writerow((*row,"REVIEWED_STATIC" if meta else "TO_REVIEW",*((meta or pending).get(k,"") for k in EXTRA)))
    totals={k:{"reviewed_static":sum(x[0]==k for x in review),
               "total":sum(x[0]==k for x in baseline)} for k in ("INVENTORY","CONTRACT")}
    return {"counts":totals,"authentic_verified":0,"basis":"exact-key static review; no provider certification"}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    p.add_argument("--check",type=Path,help="Verify generated CSV is byte-identical to this tracked artifact")
    args=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    if args.check:
        import io
        buf=io.StringIO()
        stats=build(root,buf)
        if buf.getvalue().encode("utf-8")!=args.check.read_bytes():
            raise SystemExit("Generated operational matrix differs from the checked-in artifact")
    elif args.out:
        with args.out.open("w",newline="",encoding="utf-8") as f:
            stats=build(root,f)
    else:
        stats=build(root,sys.stdout)
    print(json.dumps(stats,sort_keys=True),file=sys.stderr)
