"""Read-only official documentation acquisition and semantic drift; never talks to API hosts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from drift_report import read, decode, nodes, canonical

HOST = "docs.simmer.markets"
ROOT = f"https://{HOST}/"
ENTRIES = {"llms.txt", "llms-full.txt", "openapi.json", "plugins/mcp-tools.md"}
METHODS = frozenset("get post patch put delete head options trace".split())
LINK = re.compile(r"^\s*-\s+\[[^\]]+\]\((https://docs\.simmer\.markets/[^)]+)\)", re.M)
LIMIT = 2_000_000


def url_path(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or p.netloc != HOST or p.fragment or p.query:
        raise ValueError("outside fixed documentation origin")
    path = p.path.removeprefix("/")
    if path not in ENTRIES and (not re.fullmatch(r"[a-zA-Z0-9_/-]+\.md", path)
                               or "//" in path):
        raise ValueError("outside documentation paths")
    return path


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url_path(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def from_web(url):
    url_path(url)
    # No app credentials, cookies, or provider headers.
    req = urllib.request.Request(url, headers={"User-Agent":"SIMMER-MASTER documentation audit"})
    with urllib.request.build_opener(Redirect()).open(req, timeout=20) as res:
        url_path(res.geturl())
        raw = res.read(LIMIT+1)
    if not raw or len(raw)>LIMIT:
        raise ValueError("unsupported document size")
    return raw


def indexed_pages(raw):
    pages = sorted({url_path(m) for m in LINK.findall(raw.decode("utf-8"))})
    if not 1<=len(pages)<=180:
        raise ValueError("unapproved index cardinality")
    return pages


def bundled_pages(raw):
    text=raw.decode("utf-8")
    headings=list(re.finditer(r"^# ([^\r\n]+)\nSource: (https://docs\.simmer\.markets/[^\r\n]+)[ \t]*\n",
                             text,re.M))
    sections={}
    for i,heading in enumerate(headings):
        name=url_path(heading.group(2).strip().rstrip("/")+".md")
        if name in sections:
            raise ValueError("duplicate canonical bundle section")
        end=headings[i+1].start() if i+1<len(headings) else len(text)
        sections[name]=sha256(text[heading.start():end].encode()).hexdigest()
    if not sections:
        raise ValueError("provider bundle contains no recognizable pages")
    return sections


def collect(load, full):
    docs = {p:load(p) for p in sorted(ENTRIES)}
    pages = indexed_pages(docs["llms.txt"])
    errors = {}
    if full:
        def pull(p):
            try:
                raw = docs.get(p) or load(p)
                if raw.lstrip().startswith(b"<!DOCTYPE html"):
                    raise ValueError("unexpected HTML")
                raw.decode("utf-8")
                return p, raw, None
            except urllib.error.HTTPError as e:
                return p, None, f"HTTP_{e.code}"
            except (OSError,ValueError) as e:
                return p, None, type(e).__name__
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(pull,pages))
        for p,raw,error in result:
            if error: errors[p] = error
            else: docs[p] = raw
    return docs, pages, errors


def omit_operation_prose(operation):
    # Do not recursively remove keys called title, description, or example:
    # these may themselves be required fields in a response object.
    return {key:value for key,value in operation.items()
            if key not in {"description","summary","externalDocs","x-mint"}}


def digest(blob):
    # Reuse the existing semantic representation; numeric values retain their lexeme.
    return sha256(canonical(nodes(blob))).hexdigest()


def refs(blob):
    if isinstance(blob,dict):
        if isinstance(blob.get("$ref"), str):
            yield blob["$ref"]
        for child in blob.values():
            yield from refs(child)
    elif isinstance(blob,list):
        for child in blob:
            yield from refs(child)


def locus(doc,pointer):
    if not pointer.startswith("#/"):
        raise ValueError("external references require manual review; never fetched")
    current=doc
    for part in pointer[2:].split("/"):
        current=current[part.replace("~1","/").replace("~0","~")]
    return current


def fingerprint(doc,body):
    waiting=set(refs(body)); traced={}
    while waiting:
        pointer=waiting.pop()
        if pointer not in traced:
            target=locus(doc,pointer)
            traced[pointer]=digest(target)
            waiting.update(set(refs(target))-traced.keys())
            if len(traced)>1200:
                raise ValueError("reference budget exceeded")
    return sha256(canonical([digest(body),traced])).hexdigest()


def operations(raw):
    doc=decode(raw)
    if not isinstance(doc.get("paths"),dict):
        raise ValueError("OpenAPI path table absent")
    out={}
    for path,group in doc["paths"].items():
        if not path.startswith("/") or not isinstance(group,dict):
            raise ValueError("invalid path table")
        for method in sorted(group.keys()&METHODS):
            op=group[method]
            manifest={
                "operation":omit_operation_prose(op),
                "path_parameters":group.get("parameters",[]),
                "security":op.get("security",doc.get("security",[])),
                "security_schemes":doc.get("components",{}).get("securitySchemes",{}),
                "servers":op.get("servers",group.get("servers",doc.get("servers",[]))),
            }
            try:
                sig=fingerprint(doc,manifest)
                status="RESOLVED_LOCAL_REFERENCES"
            except (KeyError,ValueError,TypeError):
                sig=digest(manifest)
                status="UNRESOLVED_REFERENCE_REVIEW"
            key=method.upper()+" "+path
            out[key]={"contract_sha256":sig,"deprecated":op.get("deprecated",False) is True,
                      "operation_id":op.get("operationId"),"contract_status":status}
    return out


def changes(old,new):
    return {"added":sorted(new.keys()-old.keys()),"removed":sorted(old.keys()-new.keys()),
            "changed":sorted(k for k in old.keys()&new.keys() if old[k]!=new[k])}


def result(docs,pages,errors,old_spec,previous=None):
    upstream=operations(docs["openapi.json"])
    documentation={p:sha256(x).hexdigest() for p,x in docs.items()}
    bundled=bundled_pages(docs["llms-full.txt"]) if "llms-full.txt" in docs else {}
    snapshot={"openapi":upstream, "bundle_sections":bundled,
              "bundle_pages_missing":sorted(set(pages)-bundled.keys()),"documentation_sha256":documentation,
              "indexed_markdown_paths":pages,"failed":errors,
              "indexed_pages_downloaded":sum(x in docs for x in pages)}
    prior=operations(old_spec)
    official_changes={} if previous is None else {
        "operations":changes(previous["openapi"],upstream),
        "bundle_sections":changes(previous.get("bundle_sections",{}),bundled),
        "index":changes(dict.fromkeys(previous["indexed_markdown_paths"]), dict.fromkeys(pages)),
        "downloaded_docs":changes(previous["documentation_sha256"],documentation)}
    if errors and previous is not None:
        # A failed fetch is unresolved, not evidence that an indexed page was removed.
        pending=set(errors)
        official_changes["downloaded_docs"]["removed"]=[
            x for x in official_changes["downloaded_docs"]["removed"] if x not in pending]
    return {**snapshot,"repo_openapi_byte_equal":old_spec==docs["openapi.json"],
            "repo_openapi_drift":changes(prior,upstream),"previous_official_drift":official_changes,
            "scope":"DOCUMENTATION_ONLY_NO_RUNTIME_OR_PROVIDER_CERTIFICATION"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--fetch",action="store_true")
    source.add_argument("--mirror",type=Path)
    parser.add_argument("--all-indexed-pages",action="store_true")
    parser.add_argument("--repository-openapi",type=Path,required=True)
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--save-pages",type=Path)
    args=parser.parse_args()
    loader=(lambda p:from_web(ROOT+p)) if args.fetch else (lambda p:read(args.mirror/p,LIMIT))
    docs,pages,errors=collect(loader,args.all_indexed_pages)
    prior=json.loads(read(args.previous)) if args.previous else None
    outcome=result(docs,pages,errors,read(args.repository_openapi,LIMIT),prior)
    if args.save_pages:
        # A distinct new directory for every snapshot; never overwrite a baseline.
        args.save_pages.mkdir(mode=0o700)
        for name,raw in docs.items():
            dest=args.save_pages/name
            dest.parent.mkdir(parents=True,mode=0o700,exist_ok=True)
            with dest.open("xb") as f: f.write(raw)
    print(json.dumps(outcome,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
