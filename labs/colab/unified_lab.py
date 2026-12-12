"""Resumable read-only range for the Colab laboratory. No write dispatch."""
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import hmac
from http.client import HTTPException
import json
import math
from pathlib import Path
import os
import re
import socket
import ssl
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ORIGIN = "https://api.simmer.markets"
MAX_BODY = 262_144
PIN_LIMIT = r"[A-Za-z0-9_.-]{1,128}"
KEY_LIMIT = r"[A-Za-z0-9._~+/-]{1,512}"
IDENTITY = "/api/sdk/agents/me"
CATALOG = "/api/sdk/markets"
SKILLS = "/api/sdk/skills"
# id, archived path template, fixed concrete path, exact query, uses bearer
STEPS = (
    ("markets_page_1", CATALOG, CATALOG, {"venue": "sim", "status": "active", "limit": "1", "offset": "0"}, True),
    ("markets_page_2", CATALOG, CATALOG, {"venue": "sim", "status": "active", "limit": "1", "offset": "1"}, True),
    ("market_detail_schema", CATALOG + "/{market_id}", CATALOG + "/{market_id}", {}, True),
    ("market_history_schema", CATALOG + "/{market_id}/history", CATALOG + "/{market_id}/history",
     {"hours": "1", "interval": "15"}, True),
    ("skills_weather", SKILLS, SKILLS, {"category": "weather", "q": "weather"}, False),
    ("skills_trading", SKILLS, SKILLS, {"category": "trading", "q": "market"}, False),
    ("skills_query", SKILLS, SKILLS, {"q": "weather"}, False),
    ("skills_featured_weather", SKILLS + "/featured", SKILLS + "/featured", {"category": "weather"}, False),
    ("skill_detail", SKILLS + "/{slug}", SKILLS + "/{slug}", {}, False),
    ("importable_catalog", CATALOG + "/importable", CATALOG + "/importable",
     {"venue": "polymarket", "category": "sports", "limit": "1"}, True),
    ("all_leaderboards_schema", "/api/leaderboard/all", "/api/leaderboard/all", {"limit": "1"}, False),
    ("sdk_leaderboard_schema", "/api/leaderboard/sdk-agents", "/api/leaderboard/sdk-agents", {"limit": "1"}, False),
    ("public_skill_leaderboard", "/api/sdk/skill-leaderboard", "/api/sdk/skill-leaderboard", {"limit": "1"}, False),
)
MARKET_ID = r"[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}"
SLUG = r"[a-z0-9][a-z0-9-]{0,62}"
RETRYABLE = frozenset({"TIMEOUT", "DNS_ERROR", "NETWORK_ERROR", "HTTP_TRANSIENT", "RATE_LIMITED"})
MAX_REQUESTS = 28
BATCH_SECONDS = 100
MAX_RATE_WAIT = 15
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN")
READINESS_PHASES = {
    "private-readiness": "BLOCKED_SCOPE_OWNERSHIP_OR_PROVIDER_CONTRACT",
    "sim-readiness": "BLOCKED_EXPLICIT_AUTHORIZATION_AND_ISOLATED_VENUE",
    "websocket-readiness": "BLOCKED_PROVIDER_CONTRACT",
    "sdk-inventory": "INVENTORY_ONLY_NO_PROVIDER_PARITY",
    "mcp-inventory": "INVENTORY_ONLY_NO_PROVIDER_CERTIFICATION",
}
SKILL_LEADERBOARD_PATH = "/api/sdk/skill-leaderboard"


def round_3_rows(config):
    return {(r["method"], r["path_template"]): r for r in config.get("history_3", {}).get("operations", ())}


def readiness_report(config, phase):
    """Report review status without loading credentials, checkpoint or transport."""
    if phase not in READINESS_PHASES:
        raise ValueError("Unrecognised readiness phase")
    result = report(config, {"steps": {}, "hold_until": 0}, "NOT_ATTEMPTED_READINESS_ONLY", 0)
    result["mode"] = phase
    readiness = {"status": READINESS_PHASES[phase], "network_attempts": 0,
                 "authentic_evidence": False}
    history = config.get("history_3", {})
    if phase == "private-readiness":
        rows = history.get("private_read_phase_design", {}).get("route_review", [])
        readiness["operations"] = [
            {"method": "GET", "path_template": r["path_template"], "status": "BLOCKED",
             "reason": r["reason"], "design_status": r["design_status"]}
            for r in rows
        ]
        readiness["review_required"] = history.get("private_read_phase_design", {}).get("review_required", [])
    elif phase == "sim-readiness":
        readiness["method_guard"] = "NO_MUTATING_TRANSPORT_IN_THIS_NOTEBOOK"
        readiness["review_required"] = history.get("sim_phase_design", {}).get("requirements", [])
    elif phase == "websocket-readiness":
        readiness["method_guard"] = "NO_UNVERIFIED_WEBSOCKET_DIAL"
    else:
        lane = "sdk" if phase == "sdk-inventory" else "mcp"
        readiness.update(config["inventory_lanes"][lane])
        readiness["method_guard"] = "STATIC_INVENTORY_NO_DISPATCH"
    result["readiness"] = readiness
    return result


class RefuseRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def transport():
    return build_opener(ProxyHandler({}), RefuseRedirect())


def unique(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate JSON field")
        values[key] = value
    return values


def reject_constant(_):
    raise ValueError("Invalid JSON constant")


def finite_float(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("Nonfinite number")
    return value


def read_json(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant, parse_float=finite_float)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def network_error(exc):
    cause = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, (TimeoutError, socket.timeout)):
        return "TIMEOUT"
    if isinstance(cause, ssl.SSLCertVerificationError):
        return "TLS_CERTIFICATE_ERROR"
    if isinstance(cause, ssl.SSLError):
        return "TLS_ERROR"
    if isinstance(cause, socket.gaierror):
        return "DNS_ERROR"
    return "NETWORK_ERROR"


def request_step(name, key, opener, *, market=None, slug=None):
    # The inventory, checkpoint and consumer cannot select arbitrary paths.
    if name == "identity_gate":
        path, query, auth = IDENTITY, {}, True
    else:
        _, _, path, query, auth = next(x for x in STEPS if x[0] == name)
    if "{market_id}" in path:
        if not isinstance(market, str) or not re.fullmatch(MARKET_ID, market):
            raise ValueError("Missing or invalid market dependency")
        path = path.replace("{market_id}", market)
    if "{slug}" in path:
        if (not isinstance(slug, str) or not re.fullmatch(SLUG, slug)
                or slug in {"mine", "featured"}):
            raise ValueError("Missing or invalid public skill slug")
        path = path.replace("{slug}", slug)
    req = Request(ORIGIN + path + ("?" + urlencode(query) if query else ""), method="GET",
                  headers={"Accept": "application/json", "Cache-Control": "no-store"})
    if auth:
        req.add_unredirected_header("Authorization", "Bearer " + key)
    try:
        with opener.open(req, timeout=8) as response:
            if response.status != 200:
                return response.status, None, None, response.headers.get("Retry-After")
            raw = response.read(MAX_BODY + 1)
    except HTTPError as exc:
        try:
            return exc.code, None, None, exc.headers.get("Retry-After") if exc.headers else None
        finally:
            exc.close()
    except (OSError, ValueError, HTTPException) as exc:
        return None, None, network_error(exc), None
    if len(raw) > MAX_BODY:
        return 200, None, "RESPONSE_TOO_LARGE", None
    try:
        return 200, read_json(raw), None, None
    except (ValueError, RecursionError):
        return 200, None, "INVALID_JSON", None


def cooldown(value, now):
    if type(value) is str and re.fullmatch(r"[0-9]{1,9}", value):
        wait = int(value)
    elif type(value) is str and len(value) <= 64:
        try:
            stamp = parsedate_to_datetime(value)
            wait = int(stamp.timestamp() - now) if stamp.tzinfo else 60
        except (ValueError, TypeError, OverflowError, OSError):
            wait = 60
    else:
        wait = 60
    return int(now) + max(2, wait + 1)


def _tag(key, pin, fingerprint, data):
    return hmac.new(key.encode(), encode(["SIMMER-COLAB-CHECKPOINT-v1", pin, fingerprint, data]),
                    sha256).hexdigest()


def read_checkpoint(raw, key, pin, fingerprint):
    if raw is None:
        return {"steps": {}, "hold_until": 0}
    if not isinstance(raw, bytes) or len(raw) > 32768:
        raise ValueError("Checkpoint invalid")
    envelope = read_json(raw)
    if type(envelope) is not dict or set(envelope) != {"data", "tag"}:
        raise ValueError("Checkpoint invalid")
    data, tag = envelope["data"], envelope["tag"]
    if (type(tag) is not str or not re.fullmatch("[a-f0-9]{64}", tag)
            or not hmac.compare_digest(_tag(key, pin, fingerprint, data), tag)):
        raise ValueError("Checkpoint incompatible with this notebook or secrets")
    if (type(data) is not dict or type(data.get("steps")) is not dict
            or type(data.get("hold_until")) is not int):
        raise ValueError("Checkpoint shape invalid")
    return data


def write_checkpoint(path, key, pin, fingerprint, data):
    wrapper = {"data": data, "tag": _tag(key, pin, fingerprint, data)}
    fd, filename = tempfile.mkstemp(prefix=".checkpoint-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(encode(wrapper))
            file.flush()
            os.fsync(file.fileno())
        os.replace(filename, path)
    finally:
        if os.path.exists(filename):
            os.unlink(filename)


def schema_check(document, body):
    # Archived OpenAPI 3.1 response schema and embedded local component refs.
    from jsonschema import Draft202012Validator
    return Draft202012Validator(document).is_valid(body)


def classify(path, status, body, error, schemas, step, *, market=None, pin=None):
    if error:
        return ("BLOCKED" if error == "RESPONSE_TOO_LARGE" else "FAIL"), error
    if status != 200:
        return ("BLOCKED" if status in {401, 402, 403, 404, 429} else "FAIL",
                {401:"AUTHENTICATION_DENIED", 402:"PAYMENT_REQUIRED_NO_RETRY", 403:"ACCESS_DENIED",
                 404:"SAMPLE_NOT_FOUND", 429:"RATE_LIMITED"}.get(status,
                     "HTTP_TRANSIENT" if status in {500, 502, 503, 504} else "UNEXPECTED_HTTP_STATUS"))
    if type(body) is not dict:
        return "FAIL", "EXPECTED_JSON_OBJECT"
    if path == CATALOG or path == CATALOG + "/importable":
        return ("BLOCKED", "RESPONSE_PROJECTION_ONLY_NO_OFFICIAL_SCHEMA") if type(body.get("markets")) is list else ("FAIL", "MISSING_MARKETS_ARRAY")
    if path not in schemas:
        return "BLOCKED", "NO_OFFICIAL_RESPONSE_SCHEMA"
    if not schema_check(schemas[path], body):
        return "FAIL", "OFFICIAL_RESPONSE_SCHEMA_MISMATCH"
    if step == "market_detail_schema" and (body.get("agent_id") != pin or
                                             type(body.get("market")) is not dict or
                                             body["market"].get("id") != market):
        return "FAIL", "MARKET_OR_OWNER_MISMATCH"
    if step == "market_history_schema" and body.get("market_id") != market:
        return "FAIL", "MARKET_MISMATCH"
    if step.startswith("skills_") and path == SKILLS and not body.get("skills"):
        return "BLOCKED", "EMPTY_SKILL_SAMPLE_SCHEMA_VALID"
    return "PASS", "OFFICIAL_RESPONSE_SCHEMA_VALIDATED"


def plan_note(method, path, rates):
    public = {"/api/sdk/health", "/api/sdk/version-check", SKILLS, SKILLS + "/featured",
              SKILLS + "/{slug}", "/api/leaderboard/all", "/api/leaderboard/{venue}",
              "/api/leaderboard/sdk-agents"}
    if method == "GET" and path in public:
        return {"classification": "DOCUMENTED_PUBLIC_NO_ACCOUNT_PLAN_CHECK",
                "documented_rpm": rates.get(path)}
    return {"classification": "ACCOUNT_PLAN_ENTITLEMENT_NOT_VERIFIED",
            "documented_rpm": rates.get(path)}


def report(config, data, gate, attempts):
    historic = {(x["method"], x["path_template"]): x for x in config["history"]["operations"]}
    previous = {(x["method"], x["path_template"]): x for x in config["history_2"]["operations"]}
    audit = {(x["method"], x["path_template"]): x for x in config["review"]}
    third_round = round_3_rows(config)
    steps = {}
    for name, template, *_ in STEPS:
        if name in data["steps"]:
            steps.setdefault(template, []).append({"sample": name, **data["steps"][name]})
    rows = []
    for method, path in config["inventory"]:
        history = historic.get((method, path))
        items = steps.get(path, []) if method == "GET" else []
        review = audit[method, path]
        blocked = review["review_category"] in {"METHOD_NON_GET", "PROVIDER_SIDE_EFFECT_RISK",
                                              "SENSITIVE_LAB_GUARD", "INPUT_OR_SCOPE_REQUIRED",
                                              "SCHEMA_NOT_AVAILABLE"}
        status, reason = ("BLOCKED", review["reason"]) if blocked else ("NOT_RUN", "NOT_YET_VALIDATED")
        if history and not blocked:
            reason = "HISTORICAL_OBSERVATION_NOT_FULL_SCHEMA_VALIDATION"
        prior = previous.get((method, path))
        if prior:
            status, reason = prior["prior_status"], prior["prior_reason"]
        observed = third_round.get((method, path))
        if observed:
            status, reason = observed["status"], observed["reason"]
        if method == "GET" and path == IDENTITY and "identity_schema_valid" in data:
            status, reason = (("PASS", "OFFICIAL_RESPONSE_SCHEMA_VALIDATED") if data["identity_schema_valid"] is True
                              else ("FAIL", "OFFICIAL_RESPONSE_SCHEMA_MISMATCH"))
        actual_items = [r for r in items if r["attempts"] > 0]
        if actual_items:
            chosen = next((r for r in actual_items if r["status"] == "FAIL"), None)
            chosen = chosen or next((r for r in actual_items if r["status"] == "PASS"), actual_items[-1])
            status, reason = chosen["status"], chosen["reason"]
        elif items and not observed:
            status, reason = items[-1]["status"], items[-1]["reason"]
        plan = plan_note(method, path, config["rates"])
        if any(s.get("http_status") == 403 for s in items):
            plan["observed_access"] = "HTTP_403_CAUSE_NOT_CONFIRMED"
        rows.append({"method": method, "path_template": path, "status": status, "reason": reason,
                     "historical_observation": history, "previous_lab_observation": prior,
                     "round_3_observation": observed, "samples": items,
                     "review_category": review["review_category"], "required_parameters": review["required_parameters"],
                     "openapi_pointer": review["openapi_pointer"], "plan": plan})
    counts = Counter(x["status"] for x in rows)
    return {"mode": "progressive_rest_read", "inventory_sha256": config["inventory_sha256"],
            "runner_sha256": config["fingerprint"], "live_enabled": False, "sim_mutations_enabled": False,
            "at_utc": datetime.now(timezone.utc).isoformat(), "identity_gate": gate,
            "attempts_this_run_including_gate": attempts, "resume_not_before_utc_epoch": data["hold_until"],
            "distinct_operations_attempted_cumulative":sum(
                r["historical_observation"] is not None or r["previous_lab_observation"] is not None
                or any(x.get("attempts",0) > 0 for lane in (
                    r["samples"], (r["round_3_observation"] or {}).get("samples", ())) for x in lane)
                for r in rows),
            "status_counts": {k: counts[k] for k in STATUSES},
            "historical_observation_source": config["history"]["source"],
            "round_3_evidence": {k: config["history_3"][k] for k in (
                "source", "notebook_commit", "runner_fingerprint_sha256", "raw_report_sha256"
            )} if "history_3" in config else None,
            "lanes": {"REST": "THIS_REPORT", "MCP": "SEPARATE_NOTEBOOK_SECTION",
                      "SDK": "SEPARATE_PINNED_LANE_SIM_GATES_REQUIRED",
                      "WEBSOCKET": "BLOCKED_PROVIDER_CONTRACT",
                      "HRM": "NOT_PROMOTED_BY_THIS_REPORT"},
            "operations": rows}


def run(config, key, pin, checkpoint, *, restore=None, paginate=True, opener=None, clock=time.time, sleep=time.sleep):
    if (type(key) is not str or not re.fullmatch(KEY_LIMIT, key) or type(pin) is not str
            or not re.fullmatch(PIN_LIMIT, pin) or key == pin):
        raise ValueError("Missing or invalid read secrets")
    from jsonschema import Draft202012Validator
    for schema in config["schemas"].values():
        Draft202012Validator.check_schema(schema)
    fingerprint = config["fingerprint"]
    if checkpoint is None:
        raise ValueError("Checkpoint path required")
    if restore is not None and checkpoint.exists():
        raise ValueError("Local checkpoint already exists; no implicit overwrite")
    raw = restore if restore is not None else (checkpoint.read_bytes() if checkpoint.exists() else None)
    data = read_checkpoint(raw, key, pin, fingerprint)
    # Materialize valid restored state even when paused or no further work is due.
    write_checkpoint(checkpoint, key, pin, fingerprint, data)
    if data.get("payment_blocked") is True:
        return report(config, data, "BLOCKED_PAYMENT_NO_RETRY", 0)
    if data["hold_until"] > clock():
        return report(config, data, "PAUSED_RATE_LIMIT", 0)

    observations = round_3_rows(config)

    def max_attempts(name):
        # Both previous leaderboard requests timed out. Schedule at most one
        # additional, explicit diagnostic with this notebook version/checkpoint.
        return 1 if name == "public_skill_leaderboard" and observations else 2

    def pending(name, template):
        if name == "markets_page_2":
            first = data["steps"].get("markets_page_1")
            if data.get("sample_public_market") or (first and not first.get("full_page")
                    and not pending("markets_page_1", CATALOG)):
                return False
        prev = data["steps"].get(name)
        if prev is not None:
            return prev["reason"] in RETRYABLE and prev["attempts"] < max_attempts(name)
        old = observations.get(("GET", template), {})
        if old.get("status") == "PASS":
            return False
        return not any(x.get("http_status") == 200 for x in old.get("samples", ()))

    todo = [step for step in STEPS if pending(step[0], step[1])
            and (paginate or not step[0].startswith("markets_page"))]
    if not todo:
        return report(config, data, "NOT_NEEDED_NO_PENDING_STEP", 0)

    opener = opener if opener is not None else transport()
    started = clock()
    status, body, error, retry = request_step("identity_gate", key, opener)
    if status == 402:
        data["payment_blocked"] = True
        write_checkpoint(checkpoint, key, pin, fingerprint, data)
        return report(config, data, "BLOCKED_PAYMENT_NO_RETRY", 1)
    if status == 429:
        data["hold_until"] = cooldown(retry, clock())
        write_checkpoint(checkpoint, key, pin, fingerprint, data)
        return report(config, data, "PAUSED_RATE_LIMIT", 1)
    actual = body.get("agent_id") if type(body) is dict else None
    if (status != 200 or error or type(actual) is not str or not re.fullmatch(PIN_LIMIT, actual)
            or not hmac.compare_digest(actual, pin)):
        return report(config, data, error or (f"NOT_CONFIRMED_HTTP_{status}" if type(status) is int else "NOT_CONFIRMED"), 1)
    identity_schema = schema_check(config["schemas"][IDENTITY], body)
    data["identity_schema_valid"] = identity_schema
    write_checkpoint(checkpoint, key, pin, fingerprint, data)
    if not identity_schema:
        return report(config, data, "MATCHED_IDENTITY_SCHEMA_MISMATCH", 1)
    gate = "MATCHED_IDENTITY_SCHEMA_VALIDATED"
    market, slug = data.get('sample_public_market'), data.get('sample_public_skill')
    attempts = 1
    stop = False
    for name, path, *_ in todo:
        if stop or attempts >= MAX_REQUESTS or clock() - started >= BATCH_SECONDS:
            break
        if name == "markets_page_2":
            previous = data["steps"].get("markets_page_1", {})
            if market is not None or previous.get("full_page") is not True:
                continue
        if (("{market_id}" in path and market is None) or ("{slug}" in path and slug is None)):
            # An exact public catalog dependency may become available in a later version.
            data["steps"][name] = {"status":"BLOCKED","reason":"NO_SAFE_SAMPLE_FROM_CATALOG","attempts":0}
            write_checkpoint(checkpoint, key, pin, fingerprint, data)
            continue
        while attempts < MAX_REQUESTS and clock() - started < BATCH_SECONDS:
            before = time.monotonic()
            status, payload, error, retry = request_step(name, key, opener, market=market, slug=slug)
            attempts += 1
            result, reason = classify(path, status, payload, error, config["schemas"], name,
                                      market=market, pin=pin)
            prev = data["steps"].get(name, {})
            row = {"status": result, "reason": reason, "http_status": status,
                   "attempt_diagnostics": prev.get("attempt_diagnostics", [])+[
                       {"reason":reason, "http_status":status, "latency_ms":round(1000 * (time.monotonic()-before))}],
                   "attempts": prev.get("attempts", 0) + 1}
            if name.startswith("markets_page") and type(payload) is dict and type(payload.get("markets")) is list:
                rows = payload["markets"]
                if name == "markets_page_1":
                    row["full_page"] = len(rows) == 1
                market = market or next((x["id"] for x in rows if type(x) is dict
                                         and type(x.get("id")) is str and re.fullmatch(MARKET_ID,x["id"])),None)
            if path == SKILLS and result == "PASS":
                slug = slug or next((x["slug"] for x in payload["skills"] if type(x.get("slug")) is str
                                     and re.fullmatch(SLUG,x["slug"]) and x["slug"] not in {"mine","featured"}),None)
            if market is not None:
                data["sample_public_market"] = market
            if slug is not None:
                data["sample_public_skill"] = slug
            data["steps"][name] = row
            if status == 402:
                data["payment_blocked"] = True
            if status == 429:
                data["hold_until"] = cooldown(retry, clock())
            write_checkpoint(checkpoint, key, pin, fingerprint, data)
            if status in (401, 402) or reason in {"TLS_CERTIFICATE_ERROR","TLS_ERROR"}:
                stop = True
                break
            wait = max(0, data["hold_until"] - clock()) if status == 429 else 1
            retry_allowed = (reason in RETRYABLE and row["attempts"] < max_attempts(name) and attempts < MAX_REQUESTS
                             and wait <= MAX_RATE_WAIT and clock()-started+wait+8 < BATCH_SECONDS)
            if not retry_allowed:
                stop = status == 429
                break
            sleep(wait)
    return report(config, data, "BLOCKED_PAYMENT_NO_RETRY" if data.get("payment_blocked") else gate, attempts)
