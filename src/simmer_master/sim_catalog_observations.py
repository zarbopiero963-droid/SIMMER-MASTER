"""Specific metadata and external price observations of a freshly admitted SIM market."""
from .catalog import fail, ident, integer
from .rest_reads import SimmerRestReads, _json_object
from .sim_catalog_history_projection import project_history
from .sim_catalog_scope import SimCatalogScope, _row


class SimCatalogObservations:
    def __init__(self, client: SimmerRestReads):
        self._scope = SimCatalogScope(client)
        self._client = client

    def observe(self, *, venue, market_id, view, hours=None, interval=None):
        if type(venue) is not str or venue != "sim":
            fail("SCOPE_DENIED")
        market_id = ident(market_id)
        if type(view) is not str or view not in ("detail", "external_price_history"):
            fail("VALIDATION_ERROR")
        if view == "detail":
            if hours is not None or interval is not None:
                fail("VALIDATION_ERROR")
            path, query = f"/api/sdk/markets/{market_id}", {}
        else:
            hours = integer(24 if hours is None else hours, 1, 168)
            interval = integer(15 if interval is None else interval, 5, 1440)
            path = f"/api/sdk/markets/{market_id}/history"
            query = {"hours": str(hours), "interval": str(interval)}
        # No cache or inferred venue: re-establish identity and explicit SIM membership
        # on the only catalogue route that supports a venue selector.
        admission = self._scope.page(venue=venue, limit=1, ids=[market_id], tradeable_only=False)
        if [row["id"] for row in admission["markets"]] != [market_id]:
            fail("SCOPE_DENIED")

        # The two observed data endpoints do not document a venue parameter.
        # The existing policy still checks paths, method, origin and effect-free reads.
        # SIM qualifies membership of the input ID, not origin of the external quotes.
        data = _json_object(self._client._get(path, query))
        base = {"catalogue_scope": "explicit_sim_id", "view": view}
        if view == "detail":
            detail = _row(data.get("market"))
            if detail["id"] != market_id or data.get("venue") not in (None, "sim"):
                fail("SCOPE_DENIED")
            return {**base, "market": detail}
        return {**base, **project_history(data, market_id=market_id, allow_offset_unattested=True)}
