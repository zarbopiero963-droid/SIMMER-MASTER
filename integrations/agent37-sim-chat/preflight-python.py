#!/home/node/simmer-official-mcp.ZHPA1p/python-sdk-env/bin/python3 -I
"""Fixed interpreter for only the pinned upstream SIM preflight skill."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ORIGIN = "api.simmer.markets"
REQUIRED_NATIVE_READS = frozenset({"/api/sdk/agents/me", "/api/sdk/briefing", "/api/sdk/positions"})
# Briefing has no established effect-free provider contract. The native
# verdict remains incomplete when this required read is withheld.
ALLOWED_READS = REQUIRED_NATIVE_READS - {"/api/sdk/briefing"}
SKILL_HASH = "a7894a27a546d74f42735e5aea54c91c1b5867970c3214fbb5600d6e55433f62"
SDK_HASH = "5afc42ba3976723ce79aaa25a1aa81d53579c3dacc3643f0cabcf1e0f34654c2"

def allowed(method, url, body):
    target = urlsplit(url)
    return (method == "GET" and body is None and target.scheme == "https"
            and target.netloc == ORIGIN and target.path in ALLOWED_READS
            and not target.query and not target.fragment)

def execute():
    if sys.argv[1:] == ["--version"]:
        print("Python " + ".".join(map(str, sys.version_info[:3])))
        return
    root = Path(sys.prefix).parent
    skill = root / "node_modules/simmer-mcp/bundled-skills/preflight/preflight.py"
    if sys.argv[1:] != [str(skill)] or os.environ.get("TRADING_VENUE") != "sim":
        raise RuntimeError("Unexpected preflight entry point")
    data = skill.read_bytes()
    sdk = importlib.util.find_spec("simmer_sdk")
    client = Path(sdk.origin).with_name("client.py")
    if (hashlib.sha256(data).hexdigest() != SKILL_HASH
            or not client.is_relative_to(Path(sys.prefix))
            or hashlib.sha256(client.read_bytes()).hexdigest() != SDK_HASH):
        raise RuntimeError("Unpinned package")
    import requests
    send = requests.sessions.Session.send
    observed = {}

    def guarded(self, request, **kwargs):
        if not allowed(request.method, request.url, request.body):
            raise RuntimeError("Read outside preflight scope")
        if kwargs.get("proxies") or kwargs.get("verify") is False:
            raise RuntimeError("Unexpected transport settings")
        kwargs["allow_redirects"] = False
        path = urlsplit(request.url).path
        observed[path] = None
        response = send(self, request, **kwargs)
        observed[path] = response.status_code
        return response

    requests.sessions.Session.send = guarded
    raw_output = io.BytesIO()
    output = io.TextIOWrapper(raw_output, encoding="utf-8")
    scope = {"__name__": "_simmer_preflight_skill", "__file__": str(skill)}
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
        exec(compile(data, str(skill), "exec"), scope)
        scope["run"](venue="sim", as_json=True)
    output.flush()
    content = raw_output.getvalue().decode("utf-8").lstrip()
    if len(content) > 250000:
        raise RuntimeError("Preflight output too large")
    source, end = json.JSONDecoder().raw_decode(content)
    heartbeat = json.loads(content[end:].strip())
    if heartbeat.get("automaton", {}).get("trades_attempted") != 0:
        raise RuntimeError("Unexpected preflight heartbeat")
    if source.get("resolved_venue") != "sim" or type(source.get("ok_to_trade")) is not bool:
        raise RuntimeError("Unexpected preflight output")
    raw_blockers = source.get("blockers")
    if not isinstance(raw_blockers, list) or not all(isinstance(s, str) for s in raw_blockers):
        raise RuntimeError("Unexpected blockers")
    sanitized = {
        "venue": "sim",
        "ok_to_trade": source["ok_to_trade"],
        "blockers": [s for s in raw_blockers if re.fullmatch(r"[A-Z_]{1,48}", s)][:20],
        "reads_complete": all(observed.get(p) == 200 for p in REQUIRED_NATIVE_READS),
    }
    print(json.dumps({"simmer_managed_output": sanitized}))

if __name__ == "__main__":
    try:
        execute()
    except Exception:
        print("Native SIM preflight unavailable", file=sys.stderr)
        sys.exit(2)
