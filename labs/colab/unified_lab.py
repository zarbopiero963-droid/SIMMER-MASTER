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
import tempfile
import time
from urllib.error import HTTPError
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
    ("skills_analytics", SKILLS, SKILLS, {"category": "analytics"}, False),
    ("skills_utility", SKILLS, SKILLS, {"category": "utility"}, False),
    ("skills_featured", SKILLS + "/featured", SKILLS + "/featured", {"category": "analytics"}, False),
    ("importable_catalog", CATALOG + "/importable", CATALOG + "/importable",
     {"venue": "polymarket", "category": "sports", "limit": "1"}, True),
    ("venue_leaderboard", "/api/leaderboard/{venue}", "/api/leaderboard/kalshi",
     {"trader_type": "agent", "limit": "1"}, False),
    ("markets_page_1", CATALOG, CATALOG, {"venue": "sim", "status": "active", "limit": "10", "offset": "0"}, True),
    ("markets_page_2", CATALOG, CATALOG, {"venue": "sim", "status": "active", "limit": "10", "offset": "10"}, True),
)
MAX_REQUESTS = 8  # including identity gate; no loops over provider URLs
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_RUN")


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


def request_step(name, key, opener):
    # The inventory, checkpoint and consumer cannot select arbitrary paths.
    if name == "identity_gate":
        path, query, auth = IDENTITY, {}, True
    else:
        _, _, path, query, auth = next(x for x in STEPS if x[0] == name)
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
    except (OSError, ValueError, HTTPException):
        return None, None, "NETWORK_OR_TLS_ERROR", None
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
    return int(now) + max(30, wait + 1)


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


def classify(path, status, body, error, schemas, step):
    if error:
        return ("BLOCKED" if error == "RESPONSE_TOO_LARGE" else "FAIL"), error
    if status != 200:
        return ("BLOCKED" if status in {401, 402, 403, 404, 429} else "FAIL",
                {401:"AUTHENTICATION_DENIED", 402:"PAYMENT_REQUIRED_NO_RETRY", 403:"ACCESS_DENIED",
                 404:"SAMPLE_NOT_FOUND", 429:"RATE_LIMITED"}.get(status, "UNEXPECTED_HTTP_STATUS"))
    if type(body) is not dict:
        return "FAIL", "EXPECTED_JSON_OBJECT"
    if path == CATALOG or path == CATALOG + "/importable":
        return ("BLOCKED", "RESPONSE_PROJECTION_ONLY_NO_OFFICIAL_SCHEMA") if type(body.get("markets")) is list else ("FAIL", "MISSING_MARKETS_ARRAY")
    if path not in schemas:
        return "BLOCKED", "NO_OFFICIAL_RESPONSE_SCHEMA"
    if not schema_check(schemas[path], body):
        return "FAIL", "OFFICIAL_RESPONSE_SCHEMA_MISMATCH"
    if path == "/api/leaderboard/{venue}" and body.get("venue") != "kalshi":
        return "FAIL", "WRONG_VENUE_IN_RESPONSE"
    if step.startswith("skills_") and path == SKILLS and not body.get("skills"):
        return "BLOCKED", "EMPTY_SKILL_SAMPLE_SCHEMA_VALID"
    return "PASS", "OFFICIAL_RESPONSE_SCHEMA_VALIDATED"


def _blocked(method, path):
    if method != "GET":
        return "WRITES_DISABLED_SEPARATE_AUTHORIZATION"
    if path == "/api/sdk/briefing" or path.startswith("/api/sdk/context"):
        return "POSSIBLE_PROVIDER_SIDE_EFFECTS"
    if any(x in path for x in ("/wallet", "/agent-wallet", "/positions", "/portfolio",
                               "/orders", "/settings", "/sim-", "/trades", "/fleet")):
        return "ACCOUNT_SCOPE_OR_VENUE_NOT_QUALIFIED"
    return None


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
    steps = {}
    for name, template, *_ in STEPS:
        if name in data["steps"]:
            steps.setdefault(template, []).append({"sample": name, **data["steps"][name]})
    rows = []
    for method, path in config["inventory"]:
        history = historic.get((method, path))
        items = steps.get(path, []) if method == "GET" else []
        blocked = _blocked(method, path)
        status, reason = ("BLOCKED", blocked) if blocked else ("NOT_RUN", "NOT_YET_VALIDATED")
        if history:
            reason = "HISTORICAL_OBSERVATION_NOT_FULL_SCHEMA_VALIDATION"
        if items:
            chosen = next((r for r in items if r["status"] == "FAIL"), None)
            chosen = chosen or next((r for r in items if r["status"] == "PASS"), items[-1])
            status, reason = chosen["status"], chosen["reason"]
        rows.append({"method": method, "path_template": path, "status": status, "reason": reason,
                     "historical_observation": history, "samples": items,
                     "plan": plan_note(method, path, config["rates"])})
    counts = Counter(x["status"] for x in rows)
    return {"mode": "progressive_rest_read", "inventory_sha256": config["inventory_sha256"],
            "runner_sha256": config["fingerprint"], "live_enabled": False, "sim_mutations_enabled": False,
            "at_utc": datetime.now(timezone.utc).isoformat(), "identity_gate": gate,
            "attempts_this_run_including_gate": attempts, "resume_not_before_utc_epoch": data["hold_until"],
            "status_counts": {k: counts[k] for k in STATUSES},
            "historical_observation_source": config["history"]["source"],
            "lanes": {"REST": "THIS_REPORT", "MCP": "SEPARATE_NOTEBOOK_SECTION",
                      "SDK": "SEPARATE_PINNED_LANE_SIM_GATES_REQUIRED",
                      "WEBSOCKET": "BLOCKED_PROVIDER_CONTRACT",
                      "HRM": "NOT_PROMOTED_BY_THIS_REPORT"},
            "operations": rows}


def run(config, key, pin, checkpoint, *, restore=None, paginate=False, opener=None, clock=time.time):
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

    def pending(name):
        prev = data["steps"].get(name)
        return (not prev or (prev["reason"] == "RATE_LIMITED" and prev["attempts"] < 2))

    prior_page = data["steps"].get("markets_page_1", {})
    todo = [step for step in STEPS if pending(step[0])
            and (paginate or not step[0].startswith("markets_page"))
            and not (step[0] == "markets_page_2" and prior_page
                     and prior_page["reason"] != "RATE_LIMITED" and not prior_page.get("full_page"))]
    if not todo:
        return report(config, data, "NOT_NEEDED_NO_PENDING_STEP", 0)

    opener = opener if opener is not None else transport()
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
        return report(config, data, f"NOT_CONFIRMED_HTTP_{status}" if type(status) is int else "NOT_CONFIRMED", 1)
    attempts = 1
    for name, path, *_ in todo:
        if attempts >= MAX_REQUESTS:
            break
        if name == "markets_page_2":
            previous = data["steps"].get("markets_page_1", {})
            if previous.get("full_page") is not True:
                continue
        before = time.monotonic()
        status, payload, error, retry = request_step(name, key, opener)
        attempts += 1
        result, reason = classify(path, status, payload, error, config["schemas"], name)
        row = {"status": result, "reason": reason, "http_status": status,
               "latency_ms": round(1000 * (time.monotonic() - before)),
               "attempts": data["steps"].get(name, {}).get("attempts", 0) + 1}
        if name == "markets_page_1":
            row["full_page"] = type(payload) is dict and type(payload.get("markets")) is list and len(payload["markets"]) == 10
        data["steps"][name] = row
        if status == 402:
            data["payment_blocked"] = True
        if status == 429:
            data["hold_until"] = cooldown(retry, clock())
        write_checkpoint(checkpoint, key, pin, fingerprint, data)
        if status in (401, 402, 429):
            break
    return report(config, data, "BLOCKED_PAYMENT_NO_RETRY" if data.get("payment_blocked")
                  else "MATCHED_IDENTITY_NO_MODE_INFERENCE", attempts)
