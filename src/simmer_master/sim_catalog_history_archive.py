"""Bind verified observation receipts to private storage; local ranges have no egress."""
import re

from .provider_http import ProviderError
from .sim_catalog_history_store import PRICE_CIVIL, PRICE_OFFSET, SimCatalogHistoryStore

_READABLE = {PRICE_OFFSET, PRICE_CIVIL}
_RECEIPT = re.compile(r"sha256:([a-f0-9]{64})\Z")


class SimCatalogHistoryArchive:
    def __init__(self, store: SimCatalogHistoryStore):
        if type(store) is not SimCatalogHistoryStore:
            raise ValueError("An owner-private history store is required.")
        self._store = store

    def capture(self, validated, receipt):
        """For the authentic gateway branch only, after validating and storing its receipt."""
        if validated["view"] != "external_price_history":
            return None
        if validated["observation_status"] in {"empty", "output_truncated"}:
            return ("No local archive append: empty history." if validated["observation_status"] == "empty"
                    else "No local archive append: native output was limited; choose a smaller provider window.")
        ref = _RECEIPT.fullmatch(receipt)
        source = validated["acquisition"]
        points = validated["points"]
        if (ref is None or validated["catalogue_scope"] != "explicit_sim_id"
                or validated["price_origin"] != "provider_external_price_history"
                or source["source"] != "simmer_rest" or source["market_id"] != validated["market_id"]
                or not points or len(points) != validated["provider_points_received"]):
            raise ValueError("A complete bounded observation and its validated receipt are required.")
        axes = {"offset_attested": PRICE_OFFSET, "provider_offset_not_attested": PRICE_CIVIL}
        dataset = axes.get(validated["timestamp_basis"])
        if dataset is None:
            raise ValueError("No compatible observation clock basis.")
        result = self._store.append(dataset=dataset, origin="provider_receipt",
            market_id=validated["market_id"], interval_minutes=validated["interval_minutes"],
            captured_at=source["gateway_read_at_utc"], receipt_sha256=ref[1], points=points)
        return ("Private archive updated: " + str(result["inserted"]) +
                " new distinct observations. Local evidence only; not full provider coverage.")

    def range(self, *, dataset, market_id, interval_minutes, start, end, limit=100, local_after=None):
        if type(dataset) is not str or dataset not in _READABLE:
            raise ProviderError("VALIDATION_ERROR", "Select an explicit local price clock basis.")
        try:
            return self._store.read_range(dataset=dataset, origin="provider_receipt",
                market_id=market_id, interval_minutes=interval_minutes, start=start, end=end,
                limit=limit, local_after=local_after)
        except ValueError as exc:
            raise ProviderError("VALIDATION_ERROR", "Invalid local history range.") from exc
