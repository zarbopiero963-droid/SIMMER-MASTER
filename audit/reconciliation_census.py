"""SM-DEC-0010 census of an immutable Git tree; never asserts semantic review."""
import argparse
import ast
import csv
import hashlib
import json
from pathlib import Path
import subprocess


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args])


def tracked(root,commit):
    for line in git(root,"ls-tree","-r","-l","-z",commit).split(b"\0"):
        if not line:
            continue
        meta,name=line.split(b"\t",1)
        mode,kind,oid,size=meta.decode("ascii").split()
        yield mode,kind,oid,size,name.decode("utf-8")


def static_test_rows(root,commit,entries):
    for mode,kind,oid,size,name in entries:
        if kind!="blob" or not name.startswith("tests/") or not name.endswith(".py"):
            continue
        raw=git(root,"show",f"{commit}:{name}")
        for node in ast.parse(raw,filename=name).body:
            if isinstance(node,ast.ClassDef):
                for method in node.body:
                    if isinstance(method,(ast.FunctionDef,ast.AsyncFunctionDef)) and method.name.startswith("test_"):
                        yield (name,f"{node.name}.{method.name}",method.lineno,
                               "STATIC_DECLARATION","NOT_REVIEWED")
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                yield (name,node.name,node.lineno,"STATIC_DECLARATION","NOT_REVIEWED")


def write(path,header,rows):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n"); w.writerow(header); w.writerows(rows)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(root,rev,target):
    commit=git(root,"rev-parse","--verify",rev+"^{commit}").decode().strip()
    if rev!=commit:
        raise ValueError("An exact full SHA is required.")
    entries=list(tracked(root,commit))
    tests=list(static_test_rows(root,commit,entries))
    if len({r[:2] for r in tests})!=len(tests):
        raise ValueError("Duplicate static test identifiers require review.")
    target.mkdir(parents=True,exist_ok=True)
    file_digest=write(target/"tracked_census.csv",("sha","mode","type","oid","size","path","semantic_review"),
                      ((commit,*entry,"TO_REVIEW") for entry in entries))
    test_digest=write(target/"test_declarations.csv",("sha","path","declaration","line","kind","semantic_review"),
                      ((commit,*test) for test in tests))
    summary={"commit":commit,"git_tree":git(root,"rev-parse",commit+"^{tree}").decode().strip(),
             "tracked_entries":len(entries),"python_tracked":sum(t[4].endswith(".py") for t in entries),
             "test_declarations":len(tests),"not_runtime_discovery":True,
             "tracked_census_sha256":file_digest,"test_declarations_sha256":test_digest,
             "semantic_code_audit":"OPEN","provider":"NOT_RUN"}
    (target/"summary.json").write_text(json.dumps(summary,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("commit")
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    run(Path(__file__).resolve().parents[1],args.commit,args.out)
