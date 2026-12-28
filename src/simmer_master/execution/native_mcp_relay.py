"""One-intent native MCP relay policy; no credentials or network API here.

The endpoint policy is evaluated before using either callback. Native
preflight can tolerate a failed read; the relay cannot turn that into an
approved write. Only exact authenticated responses supplied by the caller
may satisfy a required preflight read.
"""
from decimal import Decimal
from threading import Lock

from ..policy import PROVIDER_ORIGIN, PolicyViolation, require_effect_free_read
from ..provider_http import HttpResponse, _json_object
from .sim_order import Order, deny


_PREFLIGHT = frozenset({"/api/sdk/agents/me", "/api/sdk/briefing", "/api/sdk/positions"})
_TRADE = "/api/sdk/trade"


def make_native_mcp_relay(*, approved, agent, read, dispatch):
    if (type(approved) is not Order or approved.dry_run
            or type(agent) is not str or not agent or not callable(read) or not callable(dispatch)):
        deny("BLOCKED_AUTHORIZATION")
    primary = "amount" if approved.action == "buy" else "shares"
    expected = {"market_id": approved.market, "side": approved.side, "action": approved.action,
                "venue": "sim", "dry_run": False, primary: Decimal(approved.quantity)}
    lock = Lock()
    observed = set()
    attempted = set()
    poisoned = False
    submitted = False

    def relay(*, method, url, body=None):
        nonlocal poisoned, submitted
        with lock:
            if submitted or poisoned:
                deny("BLOCKED_AUTHORIZATION")
            if method == "GET" and type(url) is str and url.startswith(PROVIDER_ORIGIN):
                path = url[len(PROVIDER_ORIGIN):]
                if path not in _PREFLIGHT or body is not None or path in attempted:
                    poisoned = True
                    deny("POLICY_DENIED")
                attempted.add(path)
                try:
                    require_effect_free_read(path)
                    # Add only the documented SIM and active selectors; no
                    # native unscoped positions request leaves the relay.
                    query = {"venue": "sim", "status": "active"} if path.endswith("/positions") else {}
                    response = read(path, query)
                    if type(response) is not HttpResponse or response.status != 200:
                        deny("BLOCKED_PROVIDER_CONTRACT")
                    parsed = _json_object(response)
                    if (path.endswith("/me") and parsed.get("agent_id") != agent
                            or path.endswith("/positions") and (
                                parsed.get("agent_id", agent) != agent
                                or parsed.get("venue", "sim") != "sim"
                                or type(parsed.get("positions")) is not list
                                or any(type(p) is not dict or p.get("venue") != "sim"
                                       or p.get("agent_id", agent) != agent for p in parsed["positions"])
                            )):
                        deny("SCOPE_DENIED")
                except PolicyViolation:
                    poisoned = True
                    deny("POLICY_DENIED")
                except Exception:
                    poisoned = True
                    raise
                observed.add(path)
                return response

            if method != "POST" or url != PROVIDER_ORIGIN + _TRADE:
                poisoned = True
                deny("POLICY_DENIED")
            if observed != _PREFLIGHT:
                poisoned = True
                deny("BLOCKED_AUTHORIZATION")
            if (type(body) is not dict or body.keys() != expected.keys()
                    or body.get("dry_run") is not False
                    or any(type(body[k]) is not str or body[k] != expected[k]
                           for k in ("market_id", "side", "action", "venue"))
                    or type(body.get(primary)) not in (int, Decimal) or body[primary] != expected[primary]):
                poisoned = True
                deny("POLICY_DENIED")
            numeric = int(body[primary]) if type(body[primary]) is int else float(body[primary])
            if Decimal(str(numeric)) != expected[primary]:
                poisoned = True
                deny("VALIDATION_ERROR")
            # Consume this in-process relay before calling the durable guard.
            # Cross-process duplicate suppression belongs to the existing journal.
            submitted = True
            return dispatch(method="POST", url=url, params=None, json=dict(body, **{primary:numeric}), timeout=30)

    return relay
