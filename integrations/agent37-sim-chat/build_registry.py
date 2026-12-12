"""Generate discovery metadata from official snapshots, never an execution grant."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import tarfile

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
SDK_SHA = "28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0"
SDK_PREFIX = "simmer_sdk-0.27.3/simmer_sdk/"
MCP_SHA = "fe049c2a6318bac4bbe36265cf4d05936d0d3c25"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path):
    raw = Path(path).read_bytes()
    if not raw or len(raw) > 10_000_000:
        raise ValueError("Invalid source size")
    return json.loads(raw), digest(raw)


def operations(doc):
    if not isinstance(doc["paths"], dict):
        raise ValueError("OpenAPI paths missing")
    result = {}
    for route, methods in doc["paths"].items():
        if not re.fullmatch(r"/[A-Za-z0-9_{}./-]*", route):
            raise ValueError("Invalid registry path")
        for method, spec in methods.items():
            if method not in HTTP_METHODS:
                continue
            params = spec.get("parameters", [])
            parameters = [item["name"] for item in params if "name" in item]
            result[method.upper() + " " + route] = {
                "parameters": parameters, "category": next(iter(spec.get("tags", [])), None),
                "body": "requestBody" in spec,
                "responses": sorted(spec.get("responses", {})),
            }
    return result


def signatures(sdist):
    raw = Path(sdist).read_bytes()
    if digest(raw) != SDK_SHA:
        raise ValueError("Unexpected SDK distribution")
    result = {}
    with tarfile.open(sdist, "r:gz") as archive:
        for member in archive:
            if not member.name.startswith(SDK_PREFIX) or not member.name.endswith(".py") or not member.isfile():
                continue
            relative = member.name[len(SDK_PREFIX):-3]
            parts = relative.split("/")
            if any(p.startswith("_") and p != "__init__" for p in parts) or any(
                not p.isidentifier() for p in parts
            ) or member.size > 2_000_000:
                continue
            module = ".".join(["simmer_sdk"] + [p for p in parts if p != "__init__"])
            node = ast.parse(archive.extractfile(member).read())
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    put_callable(result, module, item)
                if isinstance(item, ast.ClassDef) and not item.name.startswith("_"):
                    for method in item.body:
                        if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            put_callable(result, module + "." + item.name, method)
    return result


def put_callable(result, module, node):
    if node.name.startswith("_"):
        return
    args = node.args
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs) if a.arg not in {"self", "cls"}]
    result[module + "." + node.name] = {"parameters": names}


def build(doc, api, sdist, mcp):
    documented, doc_sha = read_json(doc)
    served, api_sha = read_json(api)
    inventory, mcp_sha = read_json(mcp)
    if inventory["version"] != "3.5.13" or inventory["source_commit"] != MCP_SHA:
        raise ValueError("Unexpected MCP inventory")
    docs_rest, served_rest = operations(documented), operations(served)
    sdk = signatures(sdist)
    mcp_tools = {item["tool"]: item for item in inventory["tools"]}
    if len(mcp_tools) != 24 or len(inventory["tools"]) != 24:
        raise ValueError("Unqualified MCP inventory drift")
    rows = []
    for key in sorted(set(docs_rest) | set(served_rest)):
        data = docs_rest[key] if key in docs_rest else served_rest[key]
        rows.append(dict(data, id="rest:" + key, surface="rest", official=key in docs_rest,
                         documented=key in docs_rest, server_schema=key in served_rest))
    rows += [dict(id="mcp:" + name, surface="mcp", official=True, category=t["group"],
                  keyless=t["keyless"], read_only_hint=t.get("readOnlyHint"),
                  project_equivalent=t["local"]) for name, t in sorted(mcp_tools.items())]
    rows += [dict(data, id="sdk:" + name, surface="sdk", official=True,
                  source_public_callable=True) for name, data in sorted(sdk.items())]
    return {
        "version": 1,
        "sources": {"rest_docs_sha256": doc_sha, "rest_server_sha256": api_sha,
                    "sdk_version": "0.27.3", "sdk_sha256": SDK_SHA,
                    "mcp_version": "3.5.13", "mcp_inventory_sha256": mcp_sha},
        "counts": {"rest_documented": len(docs_rest), "rest_server_schema": len(served_rest),
                   "rest_overlap": len(set(docs_rest) & set(served_rest)),
                   "mcp": len(mcp_tools), "sdk_source_public_callables": len(sdk)},
        "operations": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docs")
    parser.add_argument("server")
    parser.add_argument("sdk")
    parser.add_argument("mcp")
    parser.add_argument("output")
    a = parser.parse_args()
    with Path(a.output).open("x", encoding="utf-8") as f:
        json.dump(build(a.docs, a.server, a.sdk, a.mcp), f, sort_keys=True, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    main()
