"""READ_ONLY certification: authenticated GETs only, never a write.

Run manually on Agent37 via ``python -m provider_certification.run --mode read-only``.
Not collected by unittest discovery (module name has no 'test').
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from .catalog import READ_ONLY_IDS
from .provider import ReadRefused
from .safety import (CertificationRefused, require_live_off, require_no_live_conflict,
                     require_pinned_agent)

TRANSIENT = ("TIMEOUT", "UPSTREAM_UNAVAILABLE", "RATE_LIMITED")
GATE = ("RO-ISO-01", "RO-ISO-02", "RO-ISO-03")


@dataclass
class Context:
    provider: object          # ReadOnlyProvider (GET-only)
    reads: object             # simmer_master.portfolio.PortfolioReads (repository projection)
    pin: str
    api_key: str
    log: object               # EvidenceLog
    identity: Callable = None  # provider identity document for SimOrders (repository convention)


def _dec(value):
    return None if value is None else Decimal(str(value))


def _error_result(exc):
    code = getattr(exc, "code", type(exc).__name__)
    return ("BLOCKED" if code in TRANSIENT or isinstance(exc, ReadRefused) else "FAIL"), code


def isolation_gate(ctx):
    """RO-ISO-01..03. Returns the SDK settings document when all three PASS, else None."""
    checks = (
        ("RO-ISO-01", "/api/sdk/settings", require_live_off,
         lambda d: {"sdk_real_trading_enabled": d.get("sdk_real_trading_enabled"),
                    "trading_paused": d.get("trading_paused")}),
        ("RO-ISO-02", "/api/sdk/user/settings", require_no_live_conflict,
         lambda d: {"has_live_flag": "sdk_real_trading_enabled" in d, "trading_paused": d.get("trading_paused")}),
        ("RO-ISO-03", "/api/sdk/agents/me", lambda d: require_pinned_agent(d, ctx.pin),
         lambda d: {"agent_id_matches_pin": d.get("agent_id") == ctx.pin,
                    "claimed_flag": d.get("real_trading_enabled"), "status": d.get("status")}),
    )
    settings, ok = None, True
    for case_id, path, check, view in checks:
        try:
            document = ctx.provider.document(path)
            check(document)
        except CertificationRefused as exc:
            ctx.log.record(case_id, "FAIL", note=exc.code)
            ok = False
            continue
        except ReadRefused as exc:
            ctx.log.record(case_id, "BLOCKED", note=exc.code)
            ok = False
            continue
        ctx.log.record(case_id, "PASS", evidence=view(document))
        if case_id == "RO-ISO-01":
            settings = document
    return settings if ok else None


def run_read_only(ctx, *, history_scan_pages=5):
    settings = isolation_gate(ctx)
    if settings is None:
        for case_id in READ_ONLY_IDS:
            if case_id not in GATE:
                ctx.log.record(case_id, "BLOCKED", note="isolation gate RO-ISO-01..03 not passed")
        return ctx.log.results

    _repo_preflight(ctx)
    ctx.log.record("RO-FREE-02", "PASS" if any(k in settings for k in (
        "sdk_max_trade_amount", "sdk_daily_limit", "sdk_daily_spent")) else "NOT_VERIFIABLE",
        evidence={k: settings.get(k) for k in ("sdk_max_trade_amount", "sdk_daily_limit",
                                                 "sdk_daily_spent", "portfolio_cap_pct")},
        note="Recorded raw; applicability to $SIM undocumented.")
    _guard(ctx, "RO-PAR-01", lambda: _portfolio_parity(ctx))
    _guard(ctx, "RO-PAR-02", lambda: _positions_parity(ctx))
    _guard(ctx, "RO-HIST-01", lambda: _history_scope(ctx))
    _guard(ctx, "RO-HIST-02", lambda: _pagination(ctx))
    _guard(ctx, "RO-RECON-01", lambda: _positions_in_history(ctx, history_scan_pages))
    statuses = [o.status for o in ctx.provider.observations]
    ctx.log.record("RO-HIST-03", "PASS" if 504 in statuses else "NOT_VERIFIABLE",
                   note="504 observed" if 504 in statuses else "No timeout observed; not provoked.")
    limited = 429 in statuses
    headers = [o.rate_limit for o in ctx.provider.observations if o.rate_limit]
    # PASS needs positive evidence: rate-limit headers actually observed and no 429.
    free = "FAIL" if limited else ("PASS" if headers else "NOT_VERIFIABLE")
    ctx.log.record("RO-FREE-01", free,
                   evidence={"reads": len(statuses), "rate_limit_headers": headers[:5]},
                   note="429 observed" if limited else ("" if headers else "no rate-limit header observed"))
    return ctx.log.results


def _guard(ctx, case_id, fn):
    try:
        result, evidence, note = fn()
    except Exception as exc:  # A read failure is evidence, never a PASS.
        result, code = _error_result(exc)
        ctx.log.record(case_id, result, note=code)
        return
    ctx.log.record(case_id, result, evidence=evidence, note=note)


def _repo_preflight(ctx):
    try:
        from simmer_master.execution import sim_order
    except ImportError:
        ctx.log.record("RO-ISO-04", "BLOCKED", note="repository package not importable")
        return
    if not hasattr(sim_order, "_require_live_disabled"):
        ctx.log.record("RO-ISO-04", "BLOCKED", note="needs PR #99 (LIVE hard block) in the checked-out code")
        return

    def check():
        sim_order._verify_provider_sim_scope(ctx.pin, ctx.api_key)
        return "PASS", None, "repository preflight admitted the account"

    _guard(ctx, "RO-ISO-04", check)


def _portfolio_parity(ctx):
    raw = ctx.provider.document("/api/sdk/portfolio", {"venue": "sim"})
    projected = ctx.reads.portfolio(venue="sim")["sim"]
    bucket = raw.get("sim") if type(raw.get("sim")) is dict else {}
    pairs = {name: (_dec(bucket.get(name)), _dec(projected.get(name)))
             for name in ("balance", "pnl", "total_exposure")}
    pairs["positions_count"] = (bucket.get("positions_count"), projected.get("positions_count"))
    equal = all(a == b for a, b in pairs.values())
    return ("PASS" if equal else "FAIL",
            {k: [str(a), str(b)] for k, (a, b) in pairs.items()}, "raw REST vs repository projection")


def _positions_parity(ctx):
    raw = ctx.provider.document("/api/sdk/positions", {"venue": "sim", "status": "active"})
    raw_set = set()
    for row in raw.get("positions") or []:
        for side in ("yes", "no"):
            shares = _dec(row.get("shares_" + side))
            if shares:
                raw_set.add((row.get("market_id"), side, shares))
    projected = ctx.reads.positions(venue="sim", page_size=200)
    proj_set = {(r["market_id"], r["side"], Decimal(r["shares"])) for r in projected["positions"]}
    truncated = projected["page"]["truncated"]
    if truncated:
        return "NOT_VERIFIABLE", {"raw": len(raw_set)}, "more than 200 positions; projection truncated"
    return ("PASS" if raw_set == proj_set else "FAIL",
            {"raw_rows": len(raw_set), "projected_rows": len(proj_set),
             "only_raw": len(raw_set - proj_set), "only_projected": len(proj_set - raw_set)}, "")


def _ids(page):
    return [record["record_id"] for record in page["records"]]


def _history_scope(ctx):
    page = ctx.reads.trades(venue="sim", page_size=50)
    # Independent check on the raw REST rows, not only the repository projection.
    raw = ctx.provider.document("/api/sdk/trades", {"venue": "sim", "limit": "50"})
    rows = raw.get("trades") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return "FAIL", {"raw_rows": None}, "raw trade history is not a list"
    ids = [r.get("id") for r in rows if isinstance(r, dict)]
    foreign = sum(1 for r in rows if not isinstance(r, dict) or r.get("agent_id") != ctx.pin)
    non_sim = sum(1 for r in rows if not isinstance(r, dict) or r.get("venue") != "sim")
    evidence = {"raw_rows": len(rows), "projection_rows": len(page["records"]), "foreign_agent_rows": foreign,
                "non_sim_rows": non_sim, "duplicate_ids": len(ids) - len(set(ids))}
    if not rows:
        return "NOT_VERIFIABLE", evidence, "no SIM trade in the history: nothing to prove"
    ok = foreign == 0 and non_sim == 0 and len(ids) == len(set(ids)) and len(page["records"]) == len(rows)
    return ("PASS" if ok else "FAIL"), evidence, "raw rows: pinned agent, venue=sim, unique ids"


def _pagination(ctx):
    first = ctx.reads.trades(venue="sim", page_size=2)
    total = first["page"]["total"]
    if total < 4:
        return "NOT_VERIFIABLE", {"total": total}, "history shorter than 4 trades"
    second = ctx.reads.trades(venue="sim", page_size=2, cursor=first["page"]["next_cursor"])
    combined = ctx.reads.trades(venue="sim", page_size=4)
    if len({total, second["page"]["total"], combined["page"]["total"]}) != 1:
        return "NOT_VERIFIABLE", {"totals": [total, second["page"]["total"], combined["page"]["total"]]}, \
            "history changed during the read"
    paged, single = _ids(first) + _ids(second), _ids(combined)
    return ("PASS" if paged == single and len(set(paged)) == 4 else "FAIL",
            {"total": total, "consistent": paged == single}, "")


def _positions_in_history(ctx, max_pages):
    positions = ctx.reads.positions(venue="sim", page_size=200)["positions"]
    wanted = {row["market_id"] for row in positions}
    seen, cursor, pages, complete = set(), None, 0, False
    while pages < max_pages:
        page = ctx.reads.trades(venue="sim", page_size=200, cursor=cursor)
        pages += 1
        for record in page["records"]:
            for item in record["fields"]:
                if item["field_id"] == "market_id":
                    seen.add(item["value"])
        cursor = page["page"]["next_cursor"]
        if cursor is None:
            complete = True
            break
    missing = wanted - seen
    evidence = {"positions_markets": len(wanted), "history_pages": pages, "history_complete": complete,
                "markets_without_trades": len(missing)}
    if not missing:
        return "PASS", evidence, ""
    return ("FAIL" if complete else "NOT_VERIFIABLE"), evidence, \
        "" if complete else "bounded scan incomplete; not inferred"
