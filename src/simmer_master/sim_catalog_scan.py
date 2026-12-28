"""Bounded observation of one explicit SIM market catalogue query slice."""
from collections import Counter

from .provider_http import ProviderError
from .sim_catalog_scope import MAX_PAGE, MAX_WINDOW, SimCatalogScope

# The existing catalogue route has a local 20-per-minute admission ceiling.
# This per-invocation budget does not assign or reserve global/provider quota.
MAX_SCAN_PAGES = 20


class SimCatalogScan:
    def __init__(self, scope: SimCatalogScope):
        if type(scope) is not SimCatalogScope:
            raise ProviderError("POLICY_DENIED", "Explicit SIM catalogue scope required.")
        self._scope = scope

    def scan(self, *, venue, max_pages, limit=50, offset=0, status=None, q=None, tags=None,
             sort=None, max_hours_to_resolution=None, tradeable_only=None):
        """Observe a bounded sequence of offset pages, never a global catalogue."""
        if type(venue) is not str or venue != "sim":
            raise ProviderError("SCOPE_DENIED", "Explicit SIM catalogue scope required.")
        if (type(max_pages) is not int or not 1 <= max_pages <= MAX_SCAN_PAGES
                or type(limit) is not int or not 1 <= limit <= MAX_PAGE
                or type(offset) is not int or not 0 <= offset < MAX_WINDOW
                or offset + limit > MAX_WINDOW):
            raise ProviderError("VALIDATION_ERROR", "Invalid SIM catalogue scan window.")

        filters = {"status": status, "q": q, "tags": tags, "sort": sort,
                   "max_hours_to_resolution": max_hours_to_resolution,
                   "tradeable_only": tradeable_only}
        pages, seen_ids, memberships, tag_counts = [], set(), {}, Counter()
        event_groups = {}
        next_offset = None
        expected_total = None
        stop = "page_budget"
        observed_cap = False
        failure = None
        for _ in range(max_pages):
            page_limit = min(limit, MAX_WINDOW - offset)
            try:
                payload = self._scope.page(venue=venue, limit=page_limit, offset=offset, **filters)
            except ProviderError as exc:
                if not pages:
                    raise
                stop = "rate_limited" if exc.code == "RATE_LIMITED" else "provider_error"
                retry = getattr(exc, "retry_after_ms", None)
                failure = {"offset": offset, "code": exc.code,
                           "retry_after_ms": retry if type(retry) is int and 0 <= retry <= 86_400_000 else None}
                next_offset = None
                break

            meta, markets = payload["page"], payload["markets"]
            state, total = meta["status"], meta["total"]
            observed_cap |= meta["truncated"] is True or meta["capped_at_limit"] is True or total == MAX_WINDOW
            receipt = {"offset": offset, "limit": page_limit, "total": total,
                       "provider_page_status": state, "received_count": len(markets),
                       "accepted_count": 0, "truncated": meta["truncated"],
                       "capped_at_limit": meta["capped_at_limit"],
                       "empty_reason": payload["empty_reason"]}
            pages.append(receipt)
            next_offset = None
            if len(pages) > 1 and total != expected_total:
                receipt["disposition"] = stop = "total_drift"
                break
            expected_total = total
            if state == "unstable_window":
                receipt["disposition"] = stop = "short_page"
                break
            ids = {market["id"] for market in markets}
            if ids & seen_ids:
                receipt["disposition"] = stop = "repeated_market_id"
                break
            advance = meta["next_offset"]
            if advance is not None and (advance != offset + len(markets) or advance <= offset):
                receipt["disposition"] = stop = "unstable_offset"
                break

            receipt.update(disposition="accepted", accepted_count=len(markets))
            seen_ids.update(ids)
            for market in markets:
                market_id = market["id"]
                # Count a tag at most once per market, preserving source spelling.
                tag_counts.update(set(market.get("tags") or ()))
                membership = {"market_id": market_id, "page_offset": offset}
                memberships[market_id] = membership
                event_id = market.get("event_id")
                if event_id and event_id.strip():
                    event = {"market_id": market_id}
                    for key in ("event_name", "event_ref", "outcome_name"):
                        if key in market and market[key] is not None and market[key].strip():
                            event[key] = market[key]
                    event_groups.setdefault(event_id, []).append(event)
            if state == "unknown_window":
                stop = state
                break
            if advance is None:
                stop = "capped_window" if observed_cap else "end_of_window"
                break
            next_offset = offset = advance

        return {
            "venue": "sim", "filter_slice": {key: value for key, value in filters.items() if value is not None},
            "page_budget": max_pages, "pages": pages, "observed_market_count": len(seen_ids),
            "observed_markets": list(memberships.values()),
            "observed_tags": [{"tag": tag, "market_count": count} for tag, count in sorted(tag_counts.items())],
            "observed_events": [{"event_id": ident, "markets": records} for ident, records in event_groups.items()],
            "stop_reason": stop, "next_offset": next_offset, "provider_cap_observed": observed_cap,
            "failure": failure, "snapshot_attested": False,
        }
