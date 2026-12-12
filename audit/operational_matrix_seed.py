"""Generate a deterministic review queue; rows are not certified by presence."""
import csv
import json
from pathlib import Path
import sys


def load(root):
    root = Path(root)
    with (root / "FULL_COVERAGE_MATRIX.csv").open(newline="", encoding="utf-8") as f:
        inventory = [r for r in csv.DictReader(f) if r["record_kind"]=="INVENTORY"]
    contracts=[r for path in sorted((root/"contracts/mcp").glob("tools-0*.json"))
               for r in json.loads(path.read_text(encoding="utf-8"))]
    for rows,key,expected in ((inventory,"id",367),(contracts,"name",137)):
        if len(rows)!=expected or len({r[key] for r in rows})!=expected or any(not r[key] for r in rows):
            raise ValueError(f"Frozen {key} denominator does not match expected exact count")
    return inventory,contracts


def rows_for(root):
    inventory,contracts=load(root)
    sources={}
    for row in inventory:
        source=row["fonte"]
        if row["tool_canonico_proposto"] and source:
            sources.setdefault(row["tool_canonico_proposto"],set()).add(source)
        yield ("INVENTORY",row["id"],row["fonte"],row["endpoint_rest"],row["metodo_sdk"],
               row["tool_canonico_proposto"],row["roadmap_pr"])
    for row in contracts:
        yield ("CONTRACT",row["name"]," | ".join(sorted(sources.get(row["name"],{""}))),
               "","",row["name"],row.get("owner",""))


def write(root, out):
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow(("kind","id","baseline_source","baseline_route","baseline_sdk_method","planned_mcp_tool",
                     "roadmap_pr","review_status","implementation_status","source_file","symbol",
                     "free","pro","elite","sim","live","wallet","synthetic_test","authentic_test","evidence","limitation"))
    for row in rows_for(root):
        writer.writerow((*row,"TO_REVIEW",*("" for _ in range(10)),"NOT_RUN","",""))


if __name__=="__main__":
    write(Path(__file__).resolve().parents[1],sys.stdout)
