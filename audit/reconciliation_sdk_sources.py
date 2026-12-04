"""Resolve the 223 frozen SDK keys in the pinned source; never import the SDK."""
import argparse
import ast
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import tarfile

from reconciliation_rest import BASE, ROOT

SDK_SHA = "28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0"
ARCHIVE_PREFIX = "simmer_sdk-0.27.3/"


def run(sdist, out):
    if not sdist.is_file() or sdist.stat().st_size>1_000_000 or sha256(sdist.read_bytes()).hexdigest()!=SDK_SHA:
        raise ValueError("Pinned SDK archive hash or size mismatch")
    with (ROOT/"FULL_COVERAGE_MATRIX.csv").open(newline="",encoding="utf-8") as f:
        rows=[r for r in csv.DictReader(f) if r["record_kind"]=="INVENTORY" and r["id"].startswith("SDK-")]
    if len(rows)!=223 or len({r["id"] for r in rows})!=223:
        raise ValueError("SDK inventory denominator drift")
    out.mkdir(parents=True,exist_ok=True)
    parsed={}
    kinds=Counter()
    with tarfile.open(sdist,"r:gz") as archive, (out/"SDK_SOURCE_TRACE.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(("audited_sha","inventory_id","archive_member","archive_member_sha256","symbol","ast_kind",
                    "source_line","end_line","baseline_planned_tool","evidence","project_parity"))
        for r in rows:
            path, dotted = r["id"][4:].split(":",1)
            if path not in parsed:
                member=archive.getmember(ARCHIVE_PREFIX+path)
                if not member.isfile() or not 1<=member.size<=1_000_000:
                    raise ValueError("Not a bounded regular SDK source member")
                with archive.extractfile(member) as stream:
                    raw=stream.read()
                parsed[path]=(ast.parse(raw),sha256(raw).hexdigest())
            node,digest=parsed[path]
            parts=dotted.split(".")
            for i,part in enumerate(parts):
                kind=ast.ClassDef if i<len(parts)-1 else (ast.FunctionDef,ast.AsyncFunctionDef)
                node=next(x for x in node.body if isinstance(x,kind) and x.name==part)
            label="METHOD" if len(parts)>1 else "FUNCTION"
            kinds[label]+=1
            w.writerow((BASE,r["id"],path,digest,dotted,label,node.lineno,node.end_lineno,r["tool_canonico_proposto"],
                        "SDK_SOURCE_SYMBOL_RESOLVED","NOT_INFERRED"))
    if kinds!={"METHOD":135,"FUNCTION":88} or len(parsed)!=35:
        raise ValueError("SDK method/function/module partition drift")
    summary={"audited_sha":BASE,"sdk_archive_sha256":SDK_SHA,"symbol_counts":dict(kinds),
             "source_modules":len(parsed),"evidence":"static source identity only; no project implementation or provider call inferred"}
    (out/"sdk_sources_summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdist",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.sdist,a.out)
