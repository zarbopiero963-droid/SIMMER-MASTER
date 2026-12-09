"""Strict structured response for an opt-in, read-only venue book observation."""
from .sim_catalog_contract import _object, contract as _catalogue_contract

TOOL_NAME = "sm_sim_venue_book"
PROJECTION = "sim-market-venue-book-v1"
MONETARY_PROJECTION = "sim-market-venue-book-money-v1"


def contract(template):
    output = _catalogue_contract(template)["outputSchema"]
    success, = (v for v in output["oneOf"] if v["properties"]["status"] != {"const": "error"})
    market_id = {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$", "maxLength": 128}
    decimal = {"type": "string", "maxLength": 37,
               "pattern": "^(0|[1-9][0-9]{0,17})(\\.[0-9]{1,18})?$"}
    exact = _object({"numerator": {"type": "string", "pattern": "^(0|[1-9][0-9]{0,18})$"},
                     "denominator": {"type": "string", "pattern": "^[1-9][0-9]{0,18}$"}})
    levels = {"type": "array", "maxItems": 500, "items": _object({"price": decimal, "shares": decimal})}
    epoch_ms = {"type": "integer", "minimum": 10**12, "maximum": 10**13-1}
    def book(label):
        return _object({
            "source": {"const": "polymarket_clob_public_book"}, "outcome": {"const": label},
            "price_unit": {"const": "unit_claim_fraction"}, "size_unit": {"const": "shares"},
            "timestamp_unix_ms": epoch_ms, "observed_age_ms": {"type": "integer", "minimum": 0, "maximum": 15_000},
            "bids": levels, "asks": levels, "complete": {"const": False},
            "spread_exact": {"oneOf": [exact, {"type": "null"}]},
            "spread_kind": {"enum": ["derived_same_token_same_response", "unavailable"]},
        })
    rational = _object({"numerator": {"type": "string", "pattern": "^[0-9]{1,128}$"},
                        "denominator": {"type": "string", "pattern": "^[1-9][0-9]{0,127}$"}})
    optional_exact = {"oneOf": [rational, {"type": "null"}]}
    model = _object({
        "venue": {"const": "polymarket"}, "market_id": market_id, "outcome_id": {"enum": ["YES", "NO"]},
        "book_side": {"enum": ["bids", "asks"]}, "notional_unit": {"const": "claim_notional_unit"},
        "stake_unit": {"enum": ["shares", "notional"]}, "requested_stake": rational,
        "observation_age_ms": {"type": "integer", "minimum": 0}, "hypothetical_only": {"const": True},
        "status": {"enum": ["MODELLED_FULL", "MODELLED_PARTIAL", "EMPTY_BOOK", "STALE", "UNATTESTED"]},
        "levels_used": {"type": "integer", "minimum": 0, "maximum": 500},
        "commission_included": {"const": False},
        **{k: optional_exact for k in ("modelled_shares", "modelled_notional", "unfilled_stake",
           "reference_price", "weighted_price", "adverse_price_difference", "adverse_price_percent",
           "visible_shares_total", "visible_notional_total")},
    })
    success["properties"]["data"] = _object({
        "schema_id": {"const": PROJECTION}, "catalogue_scope": {"const": "explicit_sim_id"},
        "market_id": market_id, "catalogued_import_source": {"const": "polymarket"},
        "source": {"const": "polymarket_clob_public_book"}, "acquisition_utc_unix_ms": epoch_ms,
        "snapshot_simultaneous_attested": {"const": False},
        "market_condition_id": {"type": "string", "pattern": "^0x[0-9a-f]{64}$", "maxLength": 66},
        "books": {"type": "array", "minItems": 2, "maxItems": 2,
                  "prefixItems": [book("YES"), book("NO")], "items": False},
        "hypothetical": model,
    }, ("schema_id", "catalogue_scope", "market_id", "catalogued_import_source", "source",
        "acquisition_utc_unix_ms", "snapshot_simultaneous_attested", "market_condition_id", "books"))
    # Retain strict v1 byte shape. A separate success branch carries opt-in money.
    amount = _object({
        **rational["properties"],
        "unit": {"const": "claim_notional_unit"},
        "scope": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}:(YES|NO)$"},
    })
    null = {"type": "null"}
    monetary = _object({
        "gross": {"oneOf": [amount, null]},
        "adverse_slippage": {"oneOf": [amount, null]},
        "fee": null, "net": null, "unrounded_fee_estimate": null,
        "fee_status": {"enum": ["MODEL_NOT_AVAILABLE", "FEE_UNRESOLVED"]},
    })
    original = success["properties"]["data"]
    extended = _object({
        **original["properties"], "schema_id": {"const": MONETARY_PROJECTION},
        "hypothetical": _object({**model["properties"], "monetary": monetary}),
    }, (*original["required"], "hypothetical"))
    output["oneOf"].append({**success, "properties": {**success["properties"], "data": extended}})
    return {
        "name": TOOL_NAME,
        "description": "Observe separate public Polymarket YES and NO books for a freshly SIM-admitted "
                       "Polymarket-imported market. Visible levels only, not a simultaneous snapshot, "
                       "execution, fee, or indication of available funds. Optional stake is hypothetical only. "
                       "Opt-in monetary views use normalized units; fee and net remain unavailable.",
        "inputSchema": _object({"venue": {"const": "sim"}, "market_id": market_id, "hypothetical": _object({
            "outcome": {"enum": ["YES", "NO"]}, "book_side": {"enum": ["bids", "asks"]},
            "stake_unit": {"enum": ["shares", "claim_notional"]}, "stake": decimal,
            "include_monetary": {"type": "boolean"}}, ("outcome", "book_side", "stake_unit", "stake"))}, ("venue", "market_id")),
        "outputSchema": output,
    }
