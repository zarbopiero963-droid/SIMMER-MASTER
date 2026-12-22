"""READ_ONLY certification of the three official Simmer interfaces.

* REST: the suite's own allowlisted GET client (``provider.ReadOnlyProvider``).
* SDK: the official ``simmer-sdk`` package, run in its own isolated interpreter
  (``--sdk-python``) through ``SimmerClient.readonly`` - the SDK refuses every
  call that changes the account. No REST wrapper stands in for the SDK.
* MCP: the official ``simmer-mcp`` server, spawned over stdio
  (``--mcp-server``); only allowlisted read tools are ever called.

The credentials reach the SDK/MCP child processes only through a minimal
environment (``SimmerCredentials.child_env``); nothing they print is relayed
except the parsed documents, which are compared here and reduced to evidence.
"""
import hashlib
import json
import subprocess

from .provider import ReadRefused
from .safety import CertificationRefused

# Exact parameters, identical for the three interfaces.
POSITIONS_QUERY = {"venue": "sim"}
TRADES_LIMIT = 50
MARKETS_QUERY = {"limit": 5, "sort": "volume"}
SETTINGS_COMMON = ("sdk_real_trading_enabled", "trading_paused", "sdk_daily_limit", "sdk_daily_spent")
SIM_BUCKET = ("balance", "pnl", "positions_count", "total_exposure")
MCP_READ_TOOLS = frozenset({"get_portfolio", "get_positions", "simmer_get_markets"})
MCP_WRITE_TOOLS = frozenset({"simmer_trade", "simmer_cancel_order"})

# Runs inside the SDK's isolated interpreter with ``python -I``: the key comes
# from the minimal child environment, the client is the SDK's readonly client.
SDK_SCRIPT = r"""
import dataclasses, json, os, sys
import importlib.metadata as md
from simmer_sdk import SimmerClient
c = SimmerClient.readonly(api_key=os.environ["SIMMER_API_KEY"], venue="sim")
def plain(v):
    if dataclasses.is_dataclass(v): return dataclasses.asdict(v)
    if isinstance(v, list): return [plain(x) for x in v]
    if hasattr(v, "__dict__") and not isinstance(v, dict):
        return {k: x for k, x in vars(v).items() if not k.startswith("_")}
    return v
calls = {
  "portfolio": lambda: c.get_portfolio(venue="sim"),
  "positions": lambda: c.get_positions(venue="sim"),
  "trades": lambda: c.get_trades(venue="sim", limit=%d),
  "markets": lambda: c.get_markets(limit=%d, sort=%r),
  "settings": lambda: c.get_settings(),
}
out = {"version": md.version("simmer-sdk")}
for name, call in calls.items():
    try: out[name] = plain(call())
    except Exception as e: out[name] = {"_error": type(e).__name__}
sys.stdout.write(json.dumps(out, default=str))
""" % (TRADES_LIMIT, MARKETS_QUERY["limit"], MARKETS_QUERY["sort"])


def _short(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def run_sdk(python, credentials, *, runner=subprocess.run, timeout=120):
    try:
        done = runner([str(python), "-I", "-c", SDK_SCRIPT], env=credentials.child_env(),
                      capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        raise CertificationRefused("SDK_UNAVAILABLE") from None
    if done.returncode != 0:
        raise CertificationRefused("SDK_UNAVAILABLE", "interpreter exited with an error")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise CertificationRefused("SDK_CONTRACT", "non-JSON output") from None


def run_mcp(command, credentials, *, timeout=180):
    """Spawn the official server and call only the allowlisted read tools."""
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    calls = (("portfolio", "get_portfolio", {}), ("positions", "get_positions", dict(POSITIONS_QUERY)),
             ("markets", "simmer_get_markets", dict(MARKETS_QUERY)))

    async def session():
        with anyio.fail_after(timeout):
            return await _session()

    async def _session():
        params = StdioServerParameters(command=command[0], args=list(command[1:]),
                                       env=credentials.child_env())
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                init = await client.initialize()
                tools = (await client.list_tools()).tools
                out = {"server": {"name": init.server_info.name, "version": init.server_info.version},
                       "tools": [{"name": t.name,
                                  "readOnly": getattr(t.annotations, "read_only_hint", None) if t.annotations else None,
                                  "destructive": getattr(t.annotations, "destructive_hint", None) if t.annotations else None}
                                 for t in tools]}
                listed = {t.name for t in tools}
                for key, tool, args in calls:
                    if tool not in MCP_READ_TOOLS:  # defence in depth: never a write tool
                        raise CertificationRefused("MCP_TOOL_NOT_ALLOWLISTED", tool)
                    if tool not in listed:
                        out[key] = {"_error": "TOOL_NOT_LISTED"}
                        continue
                    result = await client.call_tool(tool, args)
                    text = [c.text for c in result.content if getattr(c, "type", None) == "text"]
                    if result.is_error or len(text) != 1:
                        out[key] = {"_error": "TOOL_ERROR"}
                        continue
                    try:
                        out[key] = json.loads(text[0])
                    except ValueError:
                        out[key] = {"_error": "NON_JSON"}
                return out

    try:
        return anyio.run(session)
    except CertificationRefused:
        raise
    except Exception:
        raise CertificationRefused("MCP_UNAVAILABLE") from None


def _num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _text(value):
    return value if isinstance(value, str) and value.strip() else None


def _ident(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return _text(value)


def _strict(rows, project):
    """Project every row; ``None`` for the whole read if ANY required field is
    absent or malformed, so a missing or bad value never compares equal."""
    if rows is None:
        return None
    out = []
    for row in rows:
        item = project(row)
        if item is None or None in item:
            return None
        out.append(item)
    return out


def _rows(document, key):
    """The row list of a read; ``None`` (never an empty list) when it is absent or malformed."""
    rows = document.get(key) if isinstance(document, dict) else document
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return None
    return rows


def _bucket(portfolio):
    sim = portfolio.get("sim") if isinstance(portfolio, dict) else None
    if not isinstance(sim, dict):
        return None
    bucket = {k: _num(sim.get(k)) for k in SIM_BUCKET}
    return None if None in bucket.values() else bucket


def _positions(document):
    rows = _strict(_rows(document, "positions"), lambda r: (
        _text(r.get("market_id")), _text(r.get("venue")), _num(r.get("shares_yes")), _num(r.get("shares_no"))))
    return None if rows is None else sorted(rows)


def _trade_ids(document):
    rows = _strict(_rows(document, "trades"), lambda r: (_ident(r.get("id")),))
    return None if rows is None else sorted(i for (i,) in rows)


def _markets(document):
    return _strict(_rows(document, "markets"), lambda r: (_ident(r.get("id")), _num(r.get("current_probability"))))


def _settings(document):
    if not isinstance(document, dict):
        return None
    checks = {"sdk_real_trading_enabled": lambda v: isinstance(v, bool),
              "trading_paused": lambda v: isinstance(v, bool),
              "sdk_daily_limit": lambda v: _num(v) is not None,
              "sdk_daily_spent": lambda v: _num(v) is not None}
    if not all(k in document and checks[k](document[k]) for k in SETTINGS_COMMON):
        return None
    return {k: document[k] for k in SETTINGS_COMMON}


def rest_reads(provider):
    doc = provider.document
    return {"portfolio": doc("/api/sdk/portfolio", {"venue": "sim"}),
            "positions": doc("/api/sdk/positions", dict(POSITIONS_QUERY)),
            "trades": doc("/api/sdk/trades", {"venue": "sim", "limit": str(TRADES_LIMIT)}),
            "markets": doc("/api/sdk/markets", {k: str(v) for k, v in MARKETS_QUERY.items()}),
            "settings": doc("/api/sdk/settings")}


def compare(rest, other, fields):
    """Field-by-field comparison of normalised reads; returns (rows, verdict)."""
    rows = {}
    for field in fields:
        if isinstance(other.get(field), dict) and "_error" in other[field]:
            rows[field] = {"result": "ERROR", "error": other[field]["_error"]}
            continue
        if field == "portfolio":
            a, b = _bucket(rest.get("portfolio")), _bucket(other.get("portfolio"))
            rows[field] = {"rest": a, "other": b}
        elif field == "positions":
            a, b = _positions(rest.get("positions")), _positions(other.get("positions"))
            rows[field] = {"rest_n": len(a or []), "other_n": len(b or []), "rest": _short(a), "other": _short(b)}
        elif field == "trades":
            a, b = _trade_ids(rest.get("trades")), _trade_ids(other.get("trades"))
            rows[field] = {"rest_n": len(a or []), "other_n": len(b or []), "rest": _short(a), "other": _short(b)}
        elif field == "markets":
            a, b = _markets(rest.get("markets")), _markets(other.get("markets"))
            rows[field] = {"rest": a, "other": b}
            if a is not None and b is not None and a != b and [i for i, _ in a] == [i for i, _ in b]:
                # Same markets in the same order, prices moved between the reads.
                rows[field]["result"] = "QUOTE_DRIFT"
                continue
        elif field == "settings":
            a, b = _settings(rest.get("settings")), _settings(other.get("settings"))
            rows[field] = {"rest": a, "other": b}
        rows[field]["result"] = "EQUAL" if (a is not None and a == b) else "DIFFERENT"
    return rows, _verdict(rows)


def _verdict(rows):
    results = {r["result"] for r in rows.values()}
    if results == {"EQUAL"}:
        return "PASS"
    if results <= {"EQUAL", "QUOTE_DRIFT"}:
        return "NOT_VERIFIABLE"  # quotes moved between reads: never a PASS, not a contract failure
    return "FAIL"


def certify_interfaces(ctx, *, sdk_python=None, mcp_command=None, credentials,
                       sdk_runner=run_sdk, mcp_runner=run_mcp):
    """RO-PAR-03 (official SDK) and RO-PAR-04 (official MCP) against REST."""
    try:
        rest = rest_reads(ctx.provider)
    except ReadRefused as exc:
        for case_id in ("RO-PAR-03", "RO-PAR-04"):
            ctx.log.record(case_id, "BLOCKED", note="REST reference read refused: %s" % exc.code)
        return ctx.log.results
    if sdk_python is None:
        ctx.log.record("RO-PAR-03", "NOT_RUN", note="--sdk-python not given")
    else:
        try:
            sdk = sdk_runner(sdk_python, credentials)
            rows, verdict = compare(rest, sdk, ("portfolio", "positions", "trades", "markets", "settings"))
            ctx.log.record("RO-PAR-03", verdict,
                           evidence={"sdk_version": sdk.get("version"), "fields": rows,
                                     "not_available": {"identity": "no agents/me method in SimmerClient"}})
        except CertificationRefused as exc:
            ctx.log.record("RO-PAR-03", "BLOCKED", note=exc.code)
    if mcp_command is None:
        ctx.log.record("RO-PAR-04", "NOT_RUN", note="--mcp-server not given")
        return ctx.log.results
    try:
        mcp = mcp_runner(mcp_command, credentials)
    except CertificationRefused as exc:
        ctx.log.record("RO-PAR-04", "BLOCKED", note=exc.code)
        return ctx.log.results
    rows, verdict = compare(rest, mcp, ("portfolio", "positions", "markets"))
    names = {t["name"]: t for t in mcp.get("tools", [])}
    unsafe = sorted(n for n in MCP_WRITE_TOOLS if n in names and names[n].get("readOnly") is not False)
    ctx.log.record("RO-PAR-04", "FAIL" if unsafe else verdict,
                   evidence={"server": mcp.get("server"), "fields": rows,
                             "write_tools_marked_read_only": unsafe,
                             "tools": sorted(names),
                             "not_available": {"trades": "no trade-history tool", "settings": "no settings tool",
                                               "identity": "agent name only, inside get_positions"}})
    return ctx.log.results
