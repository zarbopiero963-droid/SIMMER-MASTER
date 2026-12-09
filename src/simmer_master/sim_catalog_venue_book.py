"""Fresh explicit SIM admission followed by fixed public Polymarket book read."""
from .catalog import fail, ident
from .rest_reads import ProviderError, SimmerRestReads, _json_object
from .sim_catalog_polymarket_book import BookObservationError, read_binary_books
from .sim_catalog_scope import SimCatalogScope, _row


class SimVenueBook:
    def __init__(self, client: SimmerRestReads):
        self._scope = SimCatalogScope(client)
        self._client = client

    def observe(self, *, venue, market_id):
        if type(venue) is not str or venue != "sim":
            fail("SCOPE_DENIED")
        market_id = ident(market_id)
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
        return {"catalogue_scope": "explicit_sim_id", "market_id": market_id,
                "catalogued_import_source": "polymarket",
                **result}
