"""Private, read-only MCP laboratory. No mutation or venue activation path."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from simmer_master.financial_policy import enforce_discovery
from simmer_master.portfolio import PORTFOLIO_DISPATCH, PortfolioReads
from simmer_master.rest_reads import ProviderError, SimmerRestReads

ROOT = Path(__file__).resolve().parents[2]
KEY = "SIMMER_MASTER_READ_API_KEY"
PIN = "SIMMER_MASTER_READ_AGENT_ID"
SAFE_TOOLS = {"sm_get_health", "sm_agent_status", "sm_briefing", "sm_get_version_check"}
SDK_HASH = "28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0"
SDK_URL = ("https://files.pythonhosted.org/packages/3e/b3/"
           "12e2726989d1197adf00376a46155d283fc7097f744376b19649d59e3018/simmer_sdk-0.27.3.tar.gz")


class LabError(ValueError):
    """Fixed diagnostic. Never propagate raw provider payloads."""


def must(condition):
    if not condition:
        raise LabError("Laboratory evidence disagrees with the reviewed contract")


def pinned_sha(expected):
    must(bool(re.fullmatch(r"[a-f0-9]{40}", expected)))
    command = ["git", "-C", str(ROOT)]
    sha = subprocess.check_output(command + ["rev-parse", "HEAD"], text=True).strip()
    changes = subprocess.check_output(command + ["status", "--porcelain", "--untracked-files=no"], text=True)
    must(sha == expected and not changes)
    return sha


def plans():
    path = ROOT / "evidence/reconciliation-0010/closure-plan/HARD_REAL_CASE_PLAN.tsv"
    with path.open(newline="", encoding="utf-8") as stream:
        cases = list(csv.DictReader(stream, delimiter="\t"))
    must([r["case_id"] for r in cases] == [f"HRM-{i:02}" for i in range(1, 25)])
    return [{"case_id": r["case_id"], "lane": r["lane"], "status": "NOT_RUN",
             "prerequisites": r["authorization_and_prerequisites"]} for r in cases]


def frozen_schemas():
    entries = [row for p in sorted((ROOT / "contracts/mcp").glob("tools-0*.json"))
               for row in json.loads(p.read_bytes())]
    must(len(entries) == 137 and len({row["name"] for row in entries}) == 137)
    for row in entries:
        Draft202012Validator.check_schema(row["inputSchema"])
        Draft202012Validator.check_schema(row["outputSchema"])
    return {row["name"] for row in entries}


def wire_attr(obj, legacy, modern):
    # The notebook installs the user's exact reviewed checkout. Only the two
    # documented SDK pins are supported; no fallback if an attribute is absent.
    client = version("mcp")
    if client == "1.29.0":
        return getattr(obj, legacy)
    if client == "2.4.0":
        return getattr(obj, modern)
    raise LabError("Unsupported pinned MCP client")



def verify_response(response, tool, evidence, sha):
    body = wire_attr(response, "structuredContent", "structured_content")
    must(type(body) is dict and len(response.content) == 1)
    must(json.loads(response.content[0].text) == body)
    Draft202012Validator(wire_attr(tool, "outputSchema", "output_schema")).validate(body)
    must(bool(wire_attr(response, "isError", "is_error")) == (body["status"] == "error"))
    if not wire_attr(response, "isError", "is_error"):
        must(body.get("provenance") == "provider")
        ref = body.get("evidence_ref", "")
        must(bool(re.fullmatch(r"sha256:[a-f0-9]{64}", ref)))
        raw = (evidence / (ref[7:] + ".json")).read_bytes()
        record = json.loads(raw)
        must(hashlib.sha256(raw).hexdigest() == ref[7:] and record["build_sha"] == sha
             and record["tool"] == tool.name and record["request_id"] == body["request_id"])
    return body


def validate_read_preflight(reads):
    # Identity must match and provider trading flag must be strictly False.
    # No exception can fall back to a real venue, or even to a second read.
    reads._verify_sim_identity()


def check_sdk(path):
    if path is None:
        return
    with path.open("rb") as stream:
        must(hashlib.file_digest(stream, "sha256").hexdigest() == SDK_HASH)
    must(version("simmer-sdk") == "0.27.3")


def portfolio_paths(key, pin, sdk):
    rest = SimmerRestReads(api_key=key, authorised_sim_agent_id=pin, portfolio_enabled=True)
    sdk_read = SimmerRestReads(api_key=key, authorised_sim_agent_id=pin, portfolio_enabled=True,
                               pinned_sdk_sdist=sdk)
    return [PortfolioReads(reader).portfolio(venue="sim")["sim"] for reader in (rest, sdk_read)]


def run_lab(sha, key=None, pin=None, sdk=None):
    if (key is None) != (pin is None) or (key is None and sdk is not None):
        raise LabError("Use both read secrets and an explicitly selected read mode")
    cases, frozen = plans(), frozen_schemas()
    out = {"sha": sha, "at_utc": datetime.now(timezone.utc).isoformat(),
           "mcp_client": version("mcp"), "mode": "scoped_provider_read" if key else "offline",
           "websocket": "BLOCKED_PROVIDER_CONTRACT", "canonical_schemas_checked": len(frozen),
           "cases": cases, "sim_mutations_enabled": False, "live_enabled": False, "checks": []}

    def status(check, result, **more):
        out["checks"].append({"check": check, "status": result, **more})

    async def drive():
        env = {"SIMMER_MCP_ALLOW_LIVE": "false"}
        entry = ["-I", "-m", "simmer_master.mcp_stdio"]
        allowed = SAFE_TOOLS
        if key:
            env.update({KEY: key, PIN: pin})
            if sdk:
                env["SIMMER_MASTER_ENABLE_PORTFOLIO"] = "1"
                allowed = SAFE_TOOLS | set(PORTFOLIO_DISPATCH)
        else:
            entry = ["-I", "-c", """import runpy
import simmer_master.rest_reads as rr
def denied(*a, **k):
    raise AssertionError("Offline test attempted network")
rr._provider_https = denied
runpy.run_module("simmer_master.mcp_stdio", run_name="__main__")
"""]
        with tempfile.TemporaryDirectory(prefix="simmer-colab-private-") as work, open(os.devnull, "w") as err:
            evidence = Path(work)
            args = entry + ["--build-sha", sha, "--evidence-dir", work]
            if sdk:
                args += ["--pinned-sdk-sdist", str(sdk)]
            params = StdioServerParameters(command=sys.executable, args=args, env=env)
            with anyio.fail_after(55):
                async with stdio_client(params, errlog=err) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = {t.name: t for t in (await session.list_tools()).tools}
                        enforce_discovery(tools)
                        must(tools.keys() == allowed and all(wire_attr(t.annotations, "readOnlyHint", "read_only_hint") for t in tools.values()))
                        for t in tools.values():
                            Draft202012Validator.check_schema(wire_attr(t, "inputSchema", "input_schema"))
                            Draft202012Validator.check_schema(wire_attr(t, "outputSchema", "output_schema"))
                        status("MCP_STDIO_DISCOVERY", "PASS_LOCAL", discovered=len(tools),
                               canonical_matches=len(frozen & tools.keys()))
                        if not key:
                            for name, args, expected in (("sm_get_health", {"venue":"live"}, "VALIDATION_ERROR"),
                                                         ("sm_agent_status", {}, "BLOCKED_AUTHORIZATION")):
                                response = await session.call_tool(name, arguments=args)
                                body = verify_response(response, tools[name], evidence, sha)
                                must(body["error"]["code"] == expected)
                                status(name, "PASS_LOCAL_NEGATIVE", code=expected)
                            return
                        for name in ("sm_get_health", "sm_agent_status"):
                            response = await session.call_tool(name, arguments={})
                            body = verify_response(response, tools[name], evidence, sha)
                            if wire_attr(response, "isError", "is_error"):
                                status(name, "PROVIDER_OBSERVATION_FAILED", code=body["error"]["code"])
                            else:
                                status(name, "PROVIDER_READ_OBSERVED", receipt_sha256=body["evidence_ref"][7:])
                        if sdk:
                            name = "sm_portfolio"
                            response = await session.call_tool(name, arguments={"venue":"sim"})
                            body = verify_response(response, tools[name], evidence, sha)
                            if wire_attr(response, "isError", "is_error"):
                                status("SIM_PORTFOLIO_REST_SDK_MCP", "PROVIDER_OBSERVATION_FAILED",
                                       code=body["error"]["code"])
                            else:
                                projected = await anyio.to_thread.run_sync(portfolio_paths, key, pin, sdk)
                                # Live data may change in between the three reads: no claim of
                                # parity for non-identical snapshots (even if numeric values are close).
                                got = body["data"]["sim"]
                                status("SIM_PORTFOLIO_REST_SDK_MCP",
                                       "MATCHED_OBSERVATION" if projected[0] == projected[1] == got
                                       else "INCONCLUSIVE_SNAPSHOT_DRIFT",
                                       receipt_sha256=body["evidence_ref"][7:])

    try:
        if key is not None:
            check_sdk(sdk)
            reader = SimmerRestReads(api_key=key, authorised_sim_agent_id=pin)
            if sdk is not None:
                validate_read_preflight(reader)
                status("SIM_IDENTITY_PREFLIGHT", "PASS_PROVIDER_READ")
            else:
                reader.agent_identity()
                status("READ_IDENTITY_PREFLIGHT", "PASS_PROVIDER_READ")
        anyio.run(drive)
    except ProviderError as exc:
        status("READ_EXECUTION", "BLOCKED_OR_FAILED", code=exc.code)
    except Exception:
        # Includes validator errors, transport failures and ExceptionGroup;
        # never print SDK internals, the error envelope or account identity.
        status("LAB_EXECUTION", "FAILED_CLOSED")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True, help="Reviewed exact Git commit")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--provider-read", action="store_true")
    parser.add_argument("--sdk-sdist", type=Path)
    opt = parser.parse_args()
    sha = pinned_sha(opt.sha)
    key, pin = (os.environ.pop(KEY, None), os.environ.pop(PIN, None)) if opt.provider_read else (None, None)
    if opt.provider_read and not (key and pin):
        parser.error("Both scoped read secrets are required")
    result = run_lab(sha, key, pin, opt.sdk_sdist)
    fd = os.open(opt.report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"mode": result["mode"], "checks": len(result["checks"]),
                      "authentic_roadmap_cases_advanced": 0}))
    return int(any(r["status"] in {"FAILED_CLOSED", "BLOCKED_OR_FAILED", "PROVIDER_OBSERVATION_FAILED"}
                   for r in result["checks"]))


if __name__ == "__main__":
    raise SystemExit(main())
