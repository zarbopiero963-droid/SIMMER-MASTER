"""Explicit SIM catalogue tool: v3.1 envelope with separately versioned page semantics."""
from copy import deepcopy

from .sim_catalog_scope import MAX_LOOKUP_IDS, MAX_PAGE, MAX_WINDOW

TOOL_NAME = "sm_sim_catalog_page"
PROJECTION = "sim-catalog-page-v1"

def _object(props, required=None):
    return {"type": "object", "additionalProperties": False, "properties": props,
            "required": list(props) if required is None else list(required)}


def contract(template):
    output = deepcopy(template["outputSchema"])
    success, = (variant for variant in output["oneOf"]
                if variant["properties"]["status"] != {"const": "error"})
    text = {"type": "string", "minLength": 1, "maxLength": 500}
    optional_text = {**text, "type": ["string", "null"]}
    optional_flag = {"type": ["boolean", "null"]}
    market = _object({
        "id": text, "question": text, "status": text,
        "current_probability": {"type": "number", "minimum": 0, "maximum": 1},
        "external_price_yes": {"type": ["number", "null"], "minimum": 0, "maximum": 1,
                               "description": "Observed external YES price, not an executable quote."},
        "volume_24h": {"type": ["number", "null"], "minimum": 0,
                       "description": "Provider-reported 24h volume; not liquidity or an inferred currency."},
        "seconds_to_resolution": {"type": ["number", "null"],
                                  "description": "Provider-computed seconds at response time; may be negative."},
        **{key: optional_text for key in ("event_id", "event_name", "event_ref", "outcome_name",
                                         "resolves_at", "resolved_at", "import_source")},
        **{key: optional_flag for key in ("sim_tradeable", "has_fresh_venue_price", "outcome")},
        "tags": {"type": ["array", "null"], "items": text},
    }, ("id", "question", "status", "current_probability"))
    meta = _object({
        "limit": {"type": "integer", "minimum": 1, "maximum": MAX_PAGE},
        "offset": {"type": "integer", "minimum": 0, "maximum": MAX_WINDOW - 1},
        "total": {"type": ["integer", "null"], "minimum": 0, "maximum": MAX_WINDOW},
        "next_offset": {"type": ["integer", "null"], "minimum": 1, "maximum": MAX_WINDOW - 1},
        "truncated": optional_flag, "capped_at_limit": optional_flag,
        "status": {"enum": ["more_in_window", "end_of_window", "capped_window", "unknown_window",
                            "unstable_window"]},
    })
    id_set = {"type": "array", "maxItems": MAX_LOOKUP_IDS, "uniqueItems": True,
              "items": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$", "maxLength": 128}}
    success["properties"].update(
        status={"const": "partial"}, complete={"const": False},
        data=_object({
            "schema_id": {"const": PROJECTION},
            "markets": {"type": "array", "maxItems": MAX_PAGE, "items": market},
            "page": meta,
            "observed_tags": {"type": "array", "uniqueItems": True, "items": text},
            "empty_reason": {"enum": [None, "filtered_untradeable", "filtered_expired", "no_matches"]},
            "matched_before_tradeable_filter": {"type": ["integer", "null"], "minimum": 0},
            "id_lookup": _object({"requested_ids": {**id_set, "minItems": 1}, "not_returned_ids": id_set}),
        }, ("schema_id", "markets", "page", "observed_tags", "empty_reason", "matched_before_tradeable_filter")),
    )
    inputs = _object({
        "venue": {"const": "sim"},
        "limit": meta["properties"]["limit"], "offset": meta["properties"]["offset"],
        "status": text, "q": {**text, "minLength": 2}, "tags": text,
        "sort": {"enum": ["volume", "recent", "created"]},
        "max_hours_to_resolution": {"type": "integer", "minimum": 0, "maximum": 2**63 - 1},
        "tradeable_only": {"type": "boolean"}, "ids": {**id_set, "minItems": 1},
    }, ("venue",))
    return {"name": TOOL_NAME,
            "description": "Read one explicit SIM market catalogue page, optionally verifying exact IDs. Missing IDs only mean not returned in this slice. Observed tags and events "
                           "are not a complete taxonomy. Provider window may be capped.",
            "inputSchema": inputs, "outputSchema": output}

SCAN_TOOL_NAME = "sm_sim_catalog_scan"
SCAN_PROJECTION = "sim-catalog-scan-v1"


def scan_contract(template):
    from .sim_catalog_scan import MAX_SCAN_PAGES

    spec = contract(template)
    schema = spec["outputSchema"]
    success, = (v for v in schema["oneOf"] if v["properties"]["status"] != {"const": "error"})
    one = success["properties"]["data"]["properties"]
    meta = one["page"]["properties"]
    inputs = {k: v for k, v in spec["inputSchema"]["properties"].items() if k != "ids"}
    text = {"type": "string", "minLength": 1, "maxLength": 500}
    budget = {"type": "integer", "minimum": 1, "maximum": MAX_SCAN_PAGES}
    reasons = ["page_budget", "end_of_window", "capped_window", "unknown_window", "short_page",
               "repeated_market_id", "total_drift", "unstable_offset", "rate_limited", "provider_error"]
    count = {"type": "integer", "minimum": 0, "maximum": MAX_WINDOW}
    market = _object({"market_id": text, "page_offset": meta["offset"]})
    member = _object({k: text for k in ("market_id", "event_name", "event_ref", "outcome_name")},
                     ("market_id",))
    events = _object({"event_id": text,
                      "markets": {"type": "array", "minItems": 1, "maxItems": MAX_WINDOW, "items": member}})
    page = _object({k: meta[k] for k in ("offset", "limit", "total", "truncated", "capped_at_limit")} | {
        "provider_page_status": meta["status"], "received_count": count, "accepted_count": count,
        "empty_reason": one["empty_reason"],
        "disposition": {"enum": ["accepted", "short_page", "total_drift", "repeated_market_id", "unstable_offset"]},
    })
    failure = _object({"offset": meta["offset"], "code": text,
                       "retry_after_ms": {"type": ["integer", "null"], "minimum": 0, "maximum": 86_400_000}})
    success["properties"]["data"] = _object({
        "schema_id": {"const": SCAN_PROJECTION}, "venue": {"const": "sim"},
        "filter_slice": _object({k: v for k, v in inputs.items() if k not in {"venue", "limit", "offset"}}, ()),
        "page_budget": budget, "pages": {"type": "array", "maxItems": MAX_SCAN_PAGES, "items": page},
        "observed_market_count": count,
        "observed_markets": {"type": "array", "maxItems": MAX_WINDOW, "items": market},
        "observed_tags": {"type": "array", "items": _object({"tag": text, "market_count": count})},
        "observed_events": {"type": "array", "maxItems": MAX_WINDOW, "items": events},
        "stop_reason": {"enum": reasons}, "next_offset": meta["next_offset"],
        "provider_cap_observed": {"type": "boolean"}, "failure": {"oneOf": [failure, {"type": "null"}]},
        "snapshot_attested": {"const": False},
    })
    return {"name": SCAN_TOOL_NAME,
            "description": "Observe up to an explicit budget of SIM catalogue pages for one unchanged filter. "
                           "Returns observed tags and provider event memberships, stops on drift, duplicates or "
                           "upstream errors without retry. This is not a complete taxonomy or a snapshot.",
            "inputSchema": _object({**inputs, "max_pages": budget}, ("venue", "max_pages")),
            "outputSchema": schema}

RECOVERY_TOOL_NAME = "sm_sim_catalog_recover"
RECOVERY_PROJECTION = "sim-catalog-recovery-v1"


def recovery_contract(template):
    from .sim_catalog_recovery import MAX_REQUESTS

    spec = contract(template)
    schema = spec["outputSchema"]
    success, = (v for v in schema["oneOf"] if v["properties"]["status"] != {"const": "error"})
    props = success["properties"]["data"]["properties"]
    market = props["markets"]["items"]
    page = props["page"]["properties"]
    checkpoint = {"type": "string", "minLength": 1, "maxLength": 100_000}
    episode = {"type": "string", "pattern": "^[a-f0-9]{32}$"}
    digest = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
    flag = {"type": "boolean"}
    count = {"type": "integer", "minimum": 0, "maximum": MAX_WINDOW}
    role = {"enum": ["anchor", "observation"]}
    drift = ["anchor_drift", "short_page", "total_drift", "repeated_market_id"]
    receipt = _object({
        "episode_id": episode, "role": role, "offset": page["offset"], "limit": page["limit"],
        "ordered_digest": digest, "received_count": count, "accepted_count": count,
        "disposition": {"enum": ["accepted", "anchor_matched", *drift]},
    })
    observations = {"type": "array", "maxItems": MAX_WINDOW,
                    "items": _object({"page_offset": page["offset"], "market": market})}
    failure = _object({"role": {"enum": ["anchor", "observation", "checkpoint"]}, "offset": page["offset"],
                       "code": {"type": "string", "maxLength": 80},
                       "retry_after_ms": {"type": ["integer", "null"], "minimum": 0, "maximum": 86_400_000}})
    prior = _object({"episode_id": episode, "checkpoint": checkpoint, "reason": {"enum": drift},
                     "observed_market_count": count, "observations": observations})
    success["properties"]["data"] = _object({
        "schema_id": {"const": RECOVERY_PROJECTION}, "episode_id": episode,
        "prior_episode_id": {"oneOf": [episode, {"type": "null"}]},
        "query_sha256": digest, "checkpoint": checkpoint, "stop_reason": {"enum": [
            *drift, "cooldown", "restart_required", "anchor_budget_required", "request_budget",
            "rate_limited", "provider_error", "end_of_window", "capped_window", "unknown_window"]},
        "next_offset": {"oneOf": [page["offset"], {"type": "null"}]}, "observed_market_count": count,
        "provider_cap_observed": flag, "snapshot_attested": {"const": False},
        "pages": {"type": "array", "maxItems": MAX_REQUESTS, "items": receipt},
        "observations": observations, "prior_episodes": {"type": "array", "maxItems": 1, "items": prior},
        "failure": {"oneOf": [failure, {"type": "null"}]},
    })
    inputs = {k: v for k, v in spec["inputSchema"]["properties"].items() if k != "ids"}
    inputs.update(checkpoint=checkpoint, restart_episode=flag, adapt_drift=flag,
                  max_requests={"type": "integer", "minimum": 1, "maximum": MAX_REQUESTS})
    return {"name": RECOVERY_TOOL_NAME,
            "description": "Observe or resume a single explicit SIM catalogue query with a signed private checkpoint. "
                           "Rechecks the last page, can start one separate episode on drift within budget, and never "
                           "retries provider errors or claims a complete provider snapshot.",
            "inputSchema": _object(inputs, ("venue", "max_requests")), "outputSchema": schema}
