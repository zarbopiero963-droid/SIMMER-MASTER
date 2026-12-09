"""Fresh explicit SIM admission followed by fixed public Polymarket book read."""
import hashlib
import json

from .catalog import fail, ident
from .sim_catalog_book_math import _number, project_book
from .rest_reads import ProviderError, SimmerRestReads, _json_object
from .sim_catalog_polymarket_book import BookObservationError, read_binary_books
from .sim_catalog_venue_money import BookEvidenceKey, project_money
from .sim_catalog_venue_book_contract import MONETARY_PROJECTION
from .sim_catalog_scope import SimCatalogScope, _row


class SimVenueBook:
    def __init__(self, client: SimmerRestReads):
        self._scope = SimCatalogScope(client)
        self._client = client

    def observe(self, *, venue, market_id, hypothetical=None):
        if type(venue) is not str or venue != "sim":
            fail("SCOPE_DENIED")
        market_id = ident(market_id)
        if hypothetical is not None:
            required = {"outcome", "book_side", "stake_unit", "stake"}
            if (type(hypothetical) is not dict or set(hypothetical) not in (required, required | {"include_monetary"})
                    or type(hypothetical.get("include_monetary", False)) is not bool
                    or hypothetical["outcome"] not in ("YES", "NO") or hypothetical["book_side"] not in ("bids", "asks")
                    or hypothetical["stake_unit"] not in ("shares", "claim_notional")):
                fail("VALIDATION_ERROR")
            try:
                if _number(hypothetical["stake"]) <= 0:
                    fail("VALIDATION_ERROR")
            except ValueError:
                fail("VALIDATION_ERROR")
        admission = self._scope.page(venue=venue, limit=1, ids=[market_id], tradeable_only=False)
        if [row["id"] for row in admission["markets"]] != [market_id]:
            fail("SCOPE_DENIED")
        admitted = admission["markets"][0]
        if admitted.get("import_source") != "polymarket":
            fail("BLOCKED_PROVIDER_CONTRACT")

        # Detail does not document a venue selector. Ask for the exact ID
        # through existing GET policy; inspect hidden metadata, never expose it.
        detail = _json_object(self._client._get("/api/sdk/markets/" + market_id))
        raw_market = detail.get("market")
        projected = _row(raw_market)
        if projected["id"] != market_id or detail.get("venue") not in (None, "sim"):
            fail("SCOPE_DENIED")
        if "agent_id" in detail and detail["agent_id"] != self._client._sim_pin:
            fail("SCOPE_DENIED")
        if projected.get("import_source") != "polymarket":
            fail("BLOCKED_PROVIDER_CONTRACT")

        try:
            result = read_binary_books(yes_token=raw_market.get("polymarket_token_id"),
                                       no_token=raw_market.get("polymarket_no_token_id"))
        except BookObservationError as exc:
            code = {"RATE_LIMITED": "RATE_LIMITED", "READ_TIMEOUT": "TIMEOUT",
                    "READ_UNAVAILABLE": "UPSTREAM_UNAVAILABLE"}.get(str(exc), "BLOCKED_PROVIDER_CONTRACT")
            raise ProviderError(code, "Public venue book observation was not verified.") from None
        response = {"catalogue_scope": "explicit_sim_id", "market_id": market_id,
                    "catalogued_import_source": "polymarket", **result}
        if hypothetical is not None:
            outcome = hypothetical["outcome"]
            book, = (item for item in result["books"] if item["outcome"] == outcome)
            side = hypothetical["book_side"]
            response["hypothetical"] = project_book(
                venue="polymarket", market_id=market_id, outcome_id=outcome, book_side=side,
                price_unit=book["price_unit"], size_unit=book["size_unit"],
                notional_unit="claim_notional_unit", levels=book[side],
                observed_at_ms=book["timestamp_unix_ms"], as_of_ms=result["acquisition_utc_unix_ms"],
                max_age_ms=15_000, source_attested=True,
                stake_unit="shares" if hypothetical["stake_unit"] == "shares" else "notional",
                stake=hypothetical["stake"])
            if hypothetical.get("include_monetary", False):
                # Bind to validated internally acquired books and the selected side.
                # This digest is local evidence identity, not collateral/fee attestation.
                encoded = json.dumps({"market_id": market_id, "outcome": outcome, "side": side,
                                      "qualified_result": result}, sort_keys=True,
                                     separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
                key = BookEvidenceKey(market_id, outcome, hashlib.sha256(encoded).hexdigest())
                try:
                    monetary = project_money(book_key=key, model=response["hypothetical"], levels=book[side])
                except ValueError:
                    fail("BLOCKED_PROVIDER_CONTRACT")
                response["schema_id"] = MONETARY_PROJECTION
                response["hypothetical"]["monetary"] = monetary
        return response
