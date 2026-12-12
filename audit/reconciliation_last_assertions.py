"""Reconcile per-key desk review to exact historical software test IDs."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess

from reconciliation_rest import BASE, ROOT
from reconciliation_mcp_handlers import read

EVIDENCE=ROOT/"evidence/reconciliation-0010/assertion-disposition"


def table():
    baseline={r["id"] for r in read(ROOT/"FULL_COVERAGE_MATRIX.csv") if r["record_kind"]=="INVENTORY"}
    expected={
        "SDK_FAMILY":{i for i in baseline if i.startswith("SDK-") and not i.startswith("SDK-simmer_sdk/client.py:SimmerClient.")},
        "OTHER":{i for i in baseline if not i.startswith(("REST-","SDK-"))},
    }
    methods=read(ROOT/"evidence/reconciliation-0010/runtime/job-145174156070-methods.csv")
    known={r["test_path"]+":"+r["class_method"] for r in methods}
    data={}
    for category,file in (("SDK_FAMILY","SDK_FAMILY_ASSERTIONS.tsv"),("OTHER","OTHER_INVENTORY_ASSERTIONS.tsv")):
        rows=read(EVIDENCE/file,"\t")
        keys={x["inventory_id"] for x in rows}
        if len(rows)!=len(expected[category]) or keys!=expected[category]:
            raise ValueError(f"{category} no longer matches the frozen inventory")
        for r in rows:
            if r["audited_sha"]!=BASE or r["authentic_status"]!="NOT_RUN" or not all(r.values()):
                raise ValueError("Incomplete assertion review or unwarranted authentic claim")
            for ref in r["test_reference"].split(";"):
                ref=ref.strip()
                match=re.match(r"^(tests/[^:]+\.py:[A-Za-z0-9_]+\.test_[A-Za-z0-9_]+)",ref)
                if ref.startswith("tests/") and (not match or match.group(1) not in known):
                    raise ValueError(f"Unknown software evidence reference: {ref}")
            data[r["inventory_id"]]=(category,r)
    return data


def main(out):
    subprocess.run(["git","diff","--exit-code",BASE,"HEAD","--",
                    "src","tests","contracts/mcp","FULL_COVERAGE_MATRIX.csv"],cwd=ROOT,check=True)
    data=table()
    counts=Counter()
    hist=Counter()
    out.mkdir(parents=True,exist_ok=True)
    with (out/"LAST_INVENTORY_ASSERTIONS.csv").open("w",newline="",encoding="utf-8") as file:
        w=csv.writer(file,lineterminator="\n")
        w.writerow(("audited_sha","group","inventory_id","test_disposition","test_reference","positive_scope",
                    "negative_scope","required_evidence","authentic_status"))
        for key,(group,r) in sorted(data.items()):
            w.writerow((BASE,group,key,r["test_disposition"],r["test_reference"],r["positive_scope"],
                        r["negative_scope"],r["required_evidence"],"NOT_RUN"))
            counts[group]+=1
            hist[group+"|"+r["test_disposition"]]+=1
    summary={"audited_sha":BASE,"rows":len(data),"groups":dict(counts),"evidence_classes":dict(hist),
             "authentic_pass":0,"claim":"local assertion disposition, not compliance, test sufficiency or provider certification"}
    (out/"last_assertion_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    main(p.parse_args().out)
