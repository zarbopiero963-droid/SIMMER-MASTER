"""Generate exact-source per-test evidence and conservative review crosswalk."""
import argparse
import ast
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess

from operational_matrix_seed import load

BASE="5f618579e6e2670e592dca27076f9e8cb75700db"
LEDGER="evidence/reconciliation-0010/runtime/job-145174156070-methods.csv"
SEM_FIELDS=("function","positive","negative","provenance","gap","next_test")
PROVENANCE={"SYNTHETIC_FIXTURE","VERSIONED_FIXTURE","MOCK_HTTP","MOCK_REST","LOCAL_SQLITE",
            "LOCAL_MCP_STDIO","LOCAL_PROCESS","PINNED_SDK","STATIC_SCHEMA"}


def source(root,path):
    if not re.fullmatch(r"tests/[a-zA-Z0-9_/.]+\.py",path) or ".." in Path(path).parts:
        raise ValueError(f"Untrusted test census path: {path}")
    return subprocess.check_output(["git","-C",str(root),"show",f"{BASE}:{path}"])


def test_methods(node):
    for child in node.body:
        if isinstance(child,ast.ClassDef):
            for m in child.body:
                if isinstance(m,(ast.FunctionDef,ast.AsyncFunctionDef)) and m.name.startswith("test_"):
                    yield f"{child.name}.{m.name}",m
        elif isinstance(child,(ast.FunctionDef,ast.AsyncFunctionDef)) and child.name.startswith("test_"):
            yield child.name,child


def linked_keys(root):
    inventory,contracts=load(root)
    overlay=json.loads((root/"contracts/mcp/operational/atlas-v32.json").read_text())
    expected={"I:"+r["id"]:("INVENTORY",r["id"]) for r in inventory}
    expected.update({"C:"+r["name"]:("CANONICAL_MCP",r["name"]) for r in contracts})
    expected.update({"S:"+name:("OPERATIONAL_SUPPLEMENT",name) for name,r in overlay.items()
                     if r["kind"]=="local_supplement"})
    if len(expected)!=505:
        raise ValueError("Unexpected baseline or supplement census; review change explicitly.")
    return expected


def build(root,target):
    root=root.resolve()
    target.mkdir(parents=True,exist_ok=True)
    expected=linked_keys(root)
    with (root/"MASTER_CERTIFICATION_MATRIX.csv").open(encoding="utf-8",newline="") as f:
        authentic_cases={r["id"]:r["status"] for r in csv.DictReader(f)}
    if set(authentic_cases)!={f"HRM-{n:02}" for n in range(1,25)} or set(authentic_cases.values())!={"NOT_RUN"}:
        raise ValueError("Update the renderer only with separately verified authentic evidence.")
    valid_links=set(expected)|{"H:"+case for case in authentic_cases}
    reviewed={}
    fields=("test",*SEM_FIELDS,"links")
    for p in sorted((root/"audit/test_semantics").glob("*.tsv")):
        with p.open(encoding="utf-8",newline="") as f:
            dr=csv.DictReader(f,delimiter="\t")
            if tuple(dr.fieldnames or ())!=fields:
                raise ValueError(f"Invalid semantic fields: {p.name}")
            for row in dr:
                if (set(row)!=set(fields) or row["test"] in reviewed
                        or any(type(v) is not str or v!=v.strip() or not v for v in row.values())
                        or not set(row["provenance"].split("+"))<=PROVENANCE):
                    raise ValueError("Invalid review, duplicate, or unsupported authenticity claim")
                links=row["links"].split(";")
                if len(set(links))!=len(links) or not set(links)<=valid_links:
                    raise ValueError(f"Invalid semantic key(s) for {row['test']}")
                reviewed[row["test"]]=(row,links)

    with (root/LEDGER).open(encoding="utf-8",newline="") as f:
        ledger=list(csv.DictReader(f))
    if len(ledger)!=258 or len({(r["test_path"],r["class_method"]) for r in ledger})!=258:
        raise ValueError("Software test ledger does not match the fixed denominator.")

    methods={}
    for path in sorted({r["test_path"] for r in ledger}):
        body=source(root,path)
        methods[path]=(hashlib.sha256(body).hexdigest(),dict(test_methods(ast.parse(body,filename=path))))

    joined={key:[] for key in valid_links}
    claimed=set()
    with (target/"TEST_ASSERTION_REVIEW.csv").open("w",encoding="utf-8",newline="") as f:
        header=("audit_sha","test_path","test","start_line","end_line","source_sha256","observed_ci",
                "assertion_hints","rejection_hints","direct_contract_literals","semantic_status",*SEM_FIELDS)
        w=csv.writer(f,lineterminator="\n"); w.writerow(header)
        for test in ledger:
            path,t=test["test_path"],test["class_method"]
            sha,group=methods[path]
            fn=group[t]
            if str(fn.lineno)!=test["source_line"]:
                raise ValueError(f"Ledger line drift: {path}:{t}")
            assertion=[]
            rejection=[]
            literals=set()
            for node in ast.walk(fn):
                if isinstance(node,ast.Assert):
                    assertion.append((node.lineno,"assert"))
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and (
                        node.func.attr.startswith("assert") or node.func.attr in {"raises","fail"}):
                    dest=rejection if node.func.attr.startswith("assertRaises") or node.func.attr=="raises" else assertion
                    dest.append((node.lineno,node.func.attr))
                if isinstance(node,ast.Constant) and type(node.value) is str and (
                        "C:"+node.value in expected or "S:"+node.value in expected):
                    literals.add(node.value)
            record,links=reviewed.get(t,({},[]))
            if record:
                if t in claimed:
                    raise ValueError(f"Ambiguous curated review key: {t}")
                claimed.add(t)
                for key in links:
                    joined[key].append(f"{path}#{t}")
            w.writerow((BASE,path,t,fn.lineno,fn.end_lineno,sha,test["observed_all_suites"],
                       ";".join(f"{line}:{name}" for line,name in sorted(set(assertion))),
                       ";".join(f"{line}:{name}" for line,name in sorted(set(rejection))),
                       ";".join(sorted(literals)),"REVIEWED_SYNTHETIC" if record else "TO_REVIEW",
                       *(record.get(k,"") for k in SEM_FIELDS)))
    if claimed!=reviewed.keys():
        raise ValueError("Curated review references a method absent from exact source or CI ledger.")

    with (target/"INVENTORY_TEST_CROSSWALK.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(("audit_sha","kind","key","explicit_link_count","tests","audit_state","authenticated_evidence"))
        for key,(kind,id_) in expected.items():
            tests=joined[key]
            w.writerow((BASE,kind,id_,len(tests),";".join(tests),"LINKED_SYNTHETIC_PARTIAL" if tests else "TO_REVIEW","NOT_RUN"))

    with (target/"CERTIFICATION_SOFTWARE_PREREQUISITES.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(("audit_sha","hard_real_case","software_precursor_count","software_precursors","authentic_state"))
        for case in sorted(authentic_cases):
            tests=joined["H:"+case]
            w.writerow((BASE,case,len(tests),";".join(tests),authentic_cases[case]))
    summary=dict(audit_sha=BASE,methods_indexed=258,reviewed_synthetic=len(claimed),tests_to_review=258-len(claimed),
                 linked_keys={k:sum(bool(joined[j]) for j,v in expected.items() if v[0]==k)
                              for k in ("INVENTORY","CANONICAL_MCP","OPERATIONAL_SUPPLEMENT")},
                 inventory=367,canonical=137,supplements=1,authentic=0,
                 hard_real_total=24,hard_real_with_software_precursors=sum(bool(joined["H:"+c]) for c in authentic_cases))
    (target/"assertion_review_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(summary,sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    build(Path(__file__).resolve().parents[1],args.out)
