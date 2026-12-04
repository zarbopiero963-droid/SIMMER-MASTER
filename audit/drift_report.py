"""Audit exact local source snapshots without fetching or exposing raw values."""
from dataclasses import dataclass
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat

SHA = re.compile(r"[a-f0-9]{64}\Z")
IDENT = re.compile(r"[a-z0-9][a-z0-9._-]{0,80}\Z")
MAX_BYTES = 16 * 1024 * 1024
MAX_SOURCES = 256
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_NODES = 350_000


def sha(value):
    return hashlib.sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")


def pairs(items):
    values = {}
    for key, value in items:
        if key in values:
            raise ValueError("Duplicate JSON member")
        values[key] = value
    return values


def reject_constant(_):
    raise ValueError("Non-finite JSON number")


def read(path, limit=MAX_BYTES):
    f = Path(path)
    if f.is_symlink() or not stat.S_ISREG(f.lstat().st_mode):
        raise ValueError("Expected a bounded regular file")
    with f.open("rb") as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError("Input size exceeded")
    return raw


def decode(raw):
    try:
        # Keep the JSON number token exact (avoids truncation by IEEE 754).
        return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=Number,
                          parse_int=Number,parse_constant=reject_constant)
    except (UnicodeError, RecursionError):
        raise ValueError("Invalid snapshot JSON") from None


@dataclass(frozen=True)
class Number:
    lexeme: str


@dataclass(frozen=True)
class Source:
    ident: str
    kind: str
    data: bytes


def snapshot(manifest):
    p = Path(manifest)
    if p.is_symlink():
        raise ValueError("Manifest must not be a symlink")
    d = decode(read(p))
    if (type(d) is not dict or set(d) != {"version","sources"}
            or d["version"] != Number("1") or type(d["sources"]) is not list
            or not 1 <= len(d["sources"]) <= MAX_SOURCES):
        raise ValueError("Invalid snapshot manifest")
    result, filenames, consumed = {}, set(), 0
    for row in d["sources"]:
        if type(row) is not dict or set(row) != {"id","file","sha256","kind"}:
            raise ValueError("Invalid source record")
        label, name, kind, expected = (row[k] for k in ("id","file","kind","sha256"))
        if (type(label) is not str or not IDENT.fullmatch(label) or label in result
                or type(name) is not str or not IDENT.fullmatch(name) or name in filenames
                or kind not in ("json","text","binary")
                or type(expected) is not str or not SHA.fullmatch(expected)):
            raise ValueError("Invalid or repeated source identity")
        raw = read(p.parent / name)
        consumed += len(raw)
        if consumed > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot bundle exceeds its aggregate budget")
        if kind == "json":
            decode(raw)
        if sha(raw) != expected:
            raise ValueError("Source digest mismatch")
        if kind == "text":
            raw.decode("utf-8")
        filenames.add(name)
        result[label] = Source(label,kind,raw)
    return result


def nodes(data):
    found, active = {}, [("",data,0)]
    while active:
        path, value, depth = active.pop()
        if len(found) >= MAX_NODES or depth > 64:
            raise ValueError("Semantic diff budget exceeded")
        if type(value) is dict:
            found[path] = ("object", "")
            active.extend((path + "/" + key.replace("~","~0").replace("/","~1"),child,depth+1)
                          for key,child in value.items())
        elif type(value) is list:
            found[path] = ("array", "")
            active.extend((path + "/" + str(i),child,depth+1) for i,child in enumerate(value))
        elif type(value) is Number:
            found[path] = ("number",sha(canonical(value.lexeme)))
        else:
            found[path] = (type(value).__name__,sha(canonical(value)))
    return found


def diff(before, after):
    changes, reported = [], 0
    for label in sorted(before.keys() | after.keys()):
        old, new = before.get(label),after.get(label)
        entry = {"source_id":label,"before_sha256":sha(old.data) if old else None,
                 "after_sha256":sha(new.data) if new else None}
        if old is None or new is None:
            entry["classification"] = "added_source" if old is None else "removed_source"
            item = new if old is None else old
            if item.kind == "json":
                entry["node_count"] = len(nodes(decode(item.data)))
        elif old.kind != new.kind:
            entry["classification"] = "changed_kind"
        elif old.data == new.data:
            if old.kind == "json":
                nodes(decode(old.data))  # malformed-but-equal is not a clean input
            entry["classification"] = "identical"
        elif old.kind != "json":
            entry["classification"] = "changed_bytes_review_required"
        else:
            left,right = nodes(decode(old.data)),nodes(decode(new.data))
            semantic = []
            for pointer in sorted(left.keys() | right.keys()):
                x,y = left.get(pointer),right.get(pointer)
                if x != y:
                    state = ("added" if x is None else "removed" if y is None
                             else "type_changed" if x[0] != y[0] else "value_changed")
                    reported += 1
                    if reported > MAX_NODES:
                        raise ValueError("Semantic evidence exceeds its aggregate budget")
                    semantic.append({"pointer_sha256":sha(pointer.encode("utf-8",errors="surrogatepass")),
                                     "classification":state})
            entry.update(classification="changed_json" if semantic else "representation_only",
                         nodes=semantic)
        changes.append(entry)
    return {"scope":"supplied_snapshots_only", "sources_observed":len(changes),
            "unchanged":sum(x["classification"]=="identical" for x in changes), "sources":changes,
            "upstream_current_certified":False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline",type=Path)
    parser.add_argument("candidate",type=Path)
    args = parser.parse_args()
    try:
        print(canonical(diff(snapshot(args.baseline),snapshot(args.candidate))).decode())
    except (OSError,ValueError,TypeError):
        parser.exit(2,"Snapshot audit refused: invalid manifest, digest, JSON or budget.\n")


if __name__=="__main__":
    main()
