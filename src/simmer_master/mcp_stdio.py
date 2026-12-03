"""PR02 STDIO transport. JSON-RPC is implemented by the pinned MCP SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import anyio
from jsonschema import Draft202012Validator, FormatChecker
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .catalog import CATALOG_DISPATCH, CatalogReads
from .rest_reads import ProviderError, SimmerRestReads
from .storage.journal import Journal

DISPATCH = {
    "sm_get_health": "health",
    "sm_get_version_check": "version_check",
    "sm_agent_status": "agent_identity",
    "sm_briefing": "briefing",
}
ERRORS = {
    "VALIDATION_ERROR": "Arguments do not satisfy the read-only contract.",
    "BLOCKED_AUTHORIZATION": "The SIM read principal is not authorized.",
    "BLOCKED_PLAN": "This operation is not enabled for the verified plan.",
    "BLOCKED_PROVIDER_CONTRACT": "The provider response was not verified.",
    "RATE_LIMITED": "Provider or local read quota is exhausted.",
    "TIMEOUT": "The read timed out.",
    "UPSTREAM_UNAVAILABLE": "The provider is unavailable.",
    "POLICY_DENIED": "This operation is not enabled in the configured read scope.",
    "SCOPE_DENIED": "The requested scope is outside the configured read scope.",
    "SCHEMA_MISMATCH": "The provider projection did not match the frozen contract.",
}


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


class EvidenceStore:
    """Resolve receipts on local disk. A receipt is not an independent attestation."""

    def __init__(self, path: Path, sha: str):
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("An exact build SHA is required")
        self.path = path
        self.sha = sha
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink() or self.path.stat().st_mode & 0o077:
            raise ValueError("Evidence directory must be private")

    def record(self, name, request_id, data, complete):
        # Account values do not leave the current tool response; evidence holds
        # only a projection digest plus read scope, build and correlation ID.
        entry = {
            "build_sha": self.sha, "tool": name, "request_id": request_id,
            "projection_sha256": hashlib.sha256(canonical(data).encode()).hexdigest(),
            "complete": complete, "evidence_class": "local_provider_read_observation",
        }
        as_bytes = (canonical(entry) + "\n").encode()
        digest = hashlib.sha256(as_bytes).hexdigest()
        target, temp = self.path / (digest + ".json"), self.path / (request_id + ".tmp")
        try:
            fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(as_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
            if target.read_bytes() != as_bytes:
                raise OSError("Evidence readback mismatch")
        finally:
            temp.unlink(missing_ok=True)
        return "sha256:" + digest


STATUS_TOOL = "sm_operation_status"


def local_status(journal, operation_id):
    values = journal.operation_status(operation_id)
    row = {"record_id": operation_id, "fields": [
        {"field_id": k, "kind": "null" if v is None else "integer" if type(v) is int else "string",
         "value": v, "unit": None} for k, v in values.items()
    ]}
    return {"schema_id": "project-operation-status-v1", "records": [row], "result": None,
            "page": {"mode": "none", "limit": 1, "offset": None, "next_cursor": None,
                     "total": 1, "truncated": False}, "status": "available"}


def build_server(reads, *, evidence=None, catalog=None, journal=None):
    authentic = isinstance(reads, SimmerRestReads) and not reads.fixture_mode
    if authentic and evidence is None:
        raise ValueError("Authentic reads require a locally resolvable evidence store")
    raw = json.loads(files("simmer_master").joinpath("pr02_tools.json").read_text(encoding="utf-8"))
    dispatch = dict(DISPATCH)
    if catalog is not None:
        if not isinstance(catalog, CatalogReads) or catalog.client is not reads:
            raise ValueError("Catalog must use the same scoped read transport")
        raw += json.loads(files("simmer_master").joinpath("pr04_tools.json").read_text(encoding="utf-8"))
        dispatch.update(CATALOG_DISPATCH)
    if journal is not None:
        if not isinstance(journal, Journal):
            raise ValueError("An exact scoped journal is required")
        raw += json.loads(files("simmer_master").joinpath("pr05_tools.json").read_text(encoding="utf-8"))
        dispatch[STATUS_TOOL] = "operation_status"
    contracts = {item["name"]: item for item in raw}
    if set(contracts) != set(dispatch) or len(raw) != len(dispatch):
        raise ValueError("Runtime allowlist mismatch")
    validators = {}
    for name, tool in contracts.items():
        for key in ("inputSchema", "outputSchema"):
            Draft202012Validator.check_schema(tool[key])
            validators[name, key] = Draft202012Validator(tool[key], format_checker=FormatChecker())
    server = Server("simmer-master", version="0.2.0")

    @server.list_tools()
    async def list_tools():
        return [types.Tool(**tool, annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False))
                for tool in contracts.values()]

    @server.call_tool(validate_input=False)
    async def call(name, arguments):
        request_id = uuid4().hex

        def error(code, retry=None):
            details = {"code": code, "message": ERRORS[code]}
            if type(retry) is int and 0 <= retry <= 86_400_000:
                details["retry_after_ms"] = retry
            return {"status": "error", "request_id": request_id, "error": details}

        if name not in dispatch:
            result = error("POLICY_DENIED")
        elif not validators[name, "inputSchema"].is_valid(arguments):
            result = error("VALIDATION_ERROR")
        else:
            try:
                # Exceptions and validation errors must not include raw args,
                # credentials, or upstream body (including through SDK errors).
                handler = catalog if name in CATALOG_DISPATCH else reads
                is_local = name == STATUS_TOOL
                data = await anyio.to_thread.run_sync(
                    lambda: local_status(journal, **arguments) if is_local
                    else getattr(handler, dispatch[name])(**arguments)
                )
                complete = name not in CATALOG_DISPATCH and name not in {"sm_briefing", "sm_get_version_check"} and (
                    name != "sm_agent_status" or data.get("tier") != "unknown"
                )
                result = {
                    "status": "ok" if complete else "partial",
                    "request_id": request_id,
                    "source": "local_fixture",
                    "data": data,
                    "complete": complete,
                    "warnings": [] if complete else ["Some upstream fields or completeness claims are not verified or exposed."],
                    "provenance": "fixture",
                    "schema_revision": "v3.1",
                }
                if is_local:
                    # This digest identifies the local projection, not a provider receipt.
                    result.update(source="project", provenance="derived",
                                  evidence_ref="sha256:" + hashlib.sha256(canonical(data).encode()).hexdigest())
                # Validate the safe projection before writing provider evidence.
                if not validators[name, "outputSchema"].is_valid(result):
                    result = error("SCHEMA_MISMATCH")
                elif authentic and not is_local:
                    result["evidence_ref"] = evidence.record(name, request_id, data, complete)
                    result["source"] = "simmer_rest"
                    result["provenance"] = "provider"
            except ProviderError as exc:
                code = getattr(exc, "code", "UPSTREAM_UNAVAILABLE")
                if code not in ERRORS:
                    code = "UPSTREAM_UNAVAILABLE"
                retry = getattr(exc, "retry_after_ms", None)
                result = error(code, retry)
            except Exception:
                result = error("UPSTREAM_UNAVAILABLE")
        if name in contracts and not validators[name, "outputSchema"].is_valid(result):
            result = error("SCHEMA_MISMATCH")
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=canonical(result))],
            structuredContent=result,
            isError=result["status"] == "error",
        )
    return server


async def serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--build-sha", required=True)
    parser.add_argument("--journal-dir", type=Path)
    parser.add_argument("--journal-scope")
    args = parser.parse_args()
    if (args.journal_dir is None) != (args.journal_scope is None):
        parser.error("--journal-dir and --journal-scope must be specified together")
    journal = Journal(args.journal_dir, args.journal_scope) if args.journal_dir else None
    evidence = EvidenceStore(args.evidence_dir, args.build_sha)
    catalog_enabled = os.environ.get("SIMMER_MASTER_ENABLE_CATALOG") == "1"
    reads = SimmerRestReads(
        catalog_enabled=catalog_enabled,
        public_health_proxy=os.environ.get("SIMMER_MASTER_PUBLIC_HEALTH_PROXY") or None,
        api_key=os.environ.get("SIMMER_MASTER_READ_API_KEY") or None,
        authorised_sim_agent_id=os.environ.get("SIMMER_MASTER_READ_AGENT_ID") or None,
    )
    try:
        anyio.run(serve, build_server(reads, evidence=evidence,
                                  catalog=CatalogReads(reads) if catalog_enabled else None, journal=journal))
    finally:
        close = getattr(reads, "close", None)
        if close:
            close()


if __name__ == "__main__":
    main()
