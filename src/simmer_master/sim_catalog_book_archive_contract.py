"""Strict response for a bounded owner-private local book range."""
from copy import deepcopy
from .sim_catalog_book_archive import DEFAULT_LIMIT, MAX_LIMIT
from .sim_catalog_contract import _object
from .sim_catalog_venue_book_contract import PROJECTION as NATIVE_PROJECTION, contract as _native_contract

TOOL_NAME = "sm_sim_venue_book_local"
PROJECTION = "sim-market-venue-book-local-v1"


def _hex(length):
    return {"type":"string","minLength":length,"maxLength":length,"pattern":"^[a-f0-9]{"+str(length)+"}$"}


def contract(template):
    output=_native_contract(template)["outputSchema"]
    # Archive receipts use the standard book projection, never the money view.
    error, = (v for v in output["oneOf"] if v["properties"]["status"] == {"const": "error"})
    native, = (v for v in output["oneOf"]
               if v["properties"].get("data", {}).get("properties", {}).get("schema_id")
               == {"const": NATIVE_PROJECTION})
    success = deepcopy(native)
    output["oneOf"] = [success, error]
    props=success["properties"]["data"]["properties"]
    epoch=props["acquisition_utc_unix_ms"]
    outcome={"enum":["YES","NO"]}
    book=deepcopy(props["books"]["prefixItems"][0]["properties"])
    book["outcome"]=outcome
    book.pop("observed_age_ms")
    digest=_hex(64)
    cursor=_object({"query":digest,"observed":epoch,"value_sha256":digest})
    identity={"venue":{"const":"polymarket"},"market_id":props["market_id"],
              "condition":props["market_condition_id"],"outcome":outcome}
    detail=_object({"book":_object(book),"value_sha256":digest,
        "receipt_count":{"type":"integer","minimum":1,"maximum":2**53-1},"lineage_truncated":{"type":"boolean"},
        "lineage":{"type":"array","minItems":1,"maxItems":4,"items":_object({
            "receipt_sha256":digest,"capture_utc_unix_ms":epoch,"build_sha":_hex(40)})}})
    success["properties"].update(status={"const":"partial"},complete={"const":False},
        source={"const":"project"},provenance={"const":"derived"},data=_object({
            **identity,"schema_id":{"const":PROJECTION},"provider_coverage_attested":{"const":False},
            "read_snapshot_attested":{"const":False},"observations":{"type":"array","maxItems":MAX_LIMIT,"items":detail},
            "local_after":{"oneOf":[cursor,{"type":"null"}]}}))
    return {"name":TOOL_NAME,"description":"Read private archived Polymarket book observations only, "
            "in a half-open provider epoch-ms range. No provider egress, consistency, fill or coverage claim.",
            "inputSchema":_object({**identity,"start_ms":epoch,"end_ms":epoch,
                "limit":{"type":"integer","minimum":1,"maximum":MAX_LIMIT,"default":DEFAULT_LIMIT},
                "local_after":cursor},(*identity,"start_ms","end_ms")),"outputSchema":output}
