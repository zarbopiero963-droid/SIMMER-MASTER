"""Reconcile the frozen contract denominator with optional runtime packs."""
import hashlib
import json
from pathlib import Path
import subprocess

from operational_matrix_seed import load


def verify(root):
    root=Path(root)
    _, canonical=load(root)
    expected={r["name"] for r in canonical}
    registry={}
    for path in sorted((root/"src/simmer_master").glob("pr*_tools.json")):
        for tool in json.loads(path.read_text(encoding="utf-8")):
            name=tool["name"]
            if name in registry:
                raise ValueError(f"Duplicate packaged name: {name}")
            registry[name]=(str(path.relative_to(root)),tool)
    overlay=json.loads((root/"contracts/mcp/operational/atlas-v32.json").read_text(encoding="utf-8"))
    supplements={n for n,v in overlay.items() if v["kind"]=="local_supplement"}
    if supplements != registry.keys()-expected:
        raise ValueError("Packaged names outside the baseline require a reviewed operational supplement")
    for name,row in overlay.items():
        path,tool=registry[name]
        pair=json.dumps([tool["inputSchema"],tool["outputSchema"]],ensure_ascii=True,sort_keys=True,separators=(",",":"))
        actual=hashlib.sha256(pair.encode("ascii")).hexdigest()
        if path!=row["pack"] or actual!=row["schema_pair_sha256"] or tool["inputSchema"]!=row["canonical_input"]:
            raise ValueError(f"Operational contract drift: {name}")
        if (row["kind"]=="baseline_runtime_override")!=(name in expected):
            raise ValueError(f"Incorrect overlay classification: {name}")
    tracked=subprocess.check_output(["git","-C",str(root),"ls-files","-z"],text=True).split("\0")
    if any("__pycache__" in Path(p).parts or Path(p).suffix in {".pyc",".pyo"} for p in tracked if p):
        raise ValueError("Tracked Python cache artifact")
    return {"frozen":len(expected),"packaged":len(registry),"matches":len(expected & registry.keys()),
            "missing_from_packages":len(expected-registry.keys()),"reviewed_local_supplements":len(supplements),
            "unmapped_packaged":0,"authentic_certification":"NOT_RUN"}


if __name__=="__main__":
    print(json.dumps(verify(Path(__file__).resolve().parents[1]),sort_keys=True))
