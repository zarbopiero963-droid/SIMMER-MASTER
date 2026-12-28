"""Read-only SIM catalogue recovery using signed, query-bound caller checkpoints."""
import base64
import binascii
from hashlib import sha256
import hmac
import json
import re
from time import time
from uuid import uuid4

from .provider_http import ProviderError
from .sim_catalog_scope import MAX_PAGE, MAX_WINDOW, SimCatalogScope

MAX_REQUESTS = 20
_MAX_TOKEN = 100_000
_TOKEN_PREFIX = b"simmer-sim-catalogue-recovery-v1\x00"
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_EPISODE = re.compile(r"[0-9a-f]{32}\Z")
_STABLE_FIELDS = ("id", "status", "question", "event_id", "event_name", "event_ref",
                  "outcome_name", "resolves_at", "resolved_at", "outcome", "tags", "import_source")
_STATES = {"active", "drift", "end_of_window", "capped_window", "unknown_window"}


def _encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _digest(data):
    return sha256(_encode(data)).hexdigest()


def _anchor(payload):
    rows = []
    for row in payload["markets"]:
        projected = {key: row[key] for key in _STABLE_FIELDS if key in row}
        if type(projected.get("tags")) is list:
            projected["tags"] = sorted(set(projected["tags"]))
        rows.append(projected)
    meta = payload["page"]
    return _digest({"offset": meta["offset"], "limit": meta["limit"], "total": meta["total"],
                    "truncated": meta["truncated"], "capped": meta["capped_at_limit"],
                    "empty_reason": payload["empty_reason"], "rows": rows})


def _fail(code="VALIDATION_ERROR"):
    raise ProviderError(code, "SIM catalogue recovery request or checkpoint could not be verified.")


def _looks_like(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _check_state(state):
    if (type(state) is not dict or set(state) != {"query", "episode", "prior_episode", "cursor",
            "ids", "anchor", "total", "cap", "state", "not_before_ms"}
            or not _looks_like(_HEX, state["query"]) or not _looks_like(_EPISODE, state["episode"])
            or state["prior_episode"] is not None and not _looks_like(_EPISODE, state["prior_episode"])
            or type(state["cursor"]) is not int or not 0 <= state["cursor"] < MAX_WINDOW
            or type(state["ids"]) is not list or len(state["ids"]) > MAX_WINDOW
            or any(not _looks_like(_HEX, i) for i in state["ids"])
            or len(set(state["ids"])) != len(state["ids"])
            or state["total"] is not None and (type(state["total"]) is not int
                                               or not 0 <= state["total"] <= MAX_WINDOW)
            or type(state["cap"]) is not bool or type(state["state"]) is not str
            or state["state"] not in _STATES
            or type(state["not_before_ms"]) is not int or state["not_before_ms"] < 0):
        _fail("SCOPE_DENIED")
    anchor = state["anchor"]
    if anchor is not None:
        if (type(anchor) is not dict or set(anchor) != {"offset", "limit", "digest"}
                or type(anchor["offset"]) is not int or not 0 <= anchor["offset"] < MAX_WINDOW
                or type(anchor["limit"]) is not int or not 1 <= anchor["limit"] <= MAX_PAGE
                or anchor["offset"] + anchor["limit"] > MAX_WINDOW
                or not _looks_like(_HEX, anchor["digest"])):
            _fail("SCOPE_DENIED")


def _new_state(query, offset, prior_episode=None):
    return {"query": query, "episode": uuid4().hex, "prior_episode": prior_episode, "cursor": offset,
            "ids": [], "anchor": None, "total": None, "cap": False, "state": "active",
            "not_before_ms": 0}


class SimCatalogRecovery:
    """The owner supplies a private key of at least 32 cryptographically random bytes.

    A caller must retain receipts and the latest token. Keep the same owner-scoped
    key on restart; tokens are authenticated, not confidential, not server-side
    persistence, and do not claim a provider snapshot. Older valid tokens can
    replay reads, not mutate provider state.
    """

    def __init__(self, scope: SimCatalogScope, *, checkpoint_key: bytes, clock=time):
        if type(scope) is not SimCatalogScope or type(checkpoint_key) is not bytes or len(checkpoint_key) < 32:
            raise ValueError("An exact SIM catalogue scope and private owner key are required.")
        self._scope, self._key, self._clock = scope, checkpoint_key, clock

    def _seal(self, state):
        encoded = base64.urlsafe_b64encode(_encode(state))
        sig = hmac.new(self._key, _TOKEN_PREFIX + encoded, sha256).hexdigest().encode("ascii")
        token = encoded + b"." + sig
        if len(token) > _MAX_TOKEN:
            _fail("SCHEMA_MISMATCH")
        return token.decode("ascii")

    def _open(self, token, query):
        if type(token) is not str or len(token) > _MAX_TOKEN or not token.isascii():
            _fail("SCOPE_DENIED")
        body, sep, sig = token.encode("ascii").partition(b".")
        expected = hmac.new(self._key, _TOKEN_PREFIX + body, sha256).hexdigest().encode("ascii")
        if not sep or not hmac.compare_digest(sig, expected):
            _fail("SCOPE_DENIED")
        try:
            state = json.loads(base64.b64decode(body, altchars=b"-_", validate=True))
        except (ValueError, RecursionError, binascii.Error):
            _fail("SCOPE_DENIED")
        _check_state(state)
        if not hmac.compare_digest(state["query"], query):
            _fail("SCOPE_DENIED")
        return state

    def run(self, *, venue, max_requests, limit=50, offset=0, checkpoint=None, restart_episode=False, adapt_drift=True,
            status=None, q=None, tags=None, sort=None, max_hours_to_resolution=None, tradeable_only=None):
        """Read a bounded episode or resume it only after rereading the anchor page."""
        if type(venue) is not str or venue != "sim":
            _fail("SCOPE_DENIED")
        if (type(max_requests) is not int or not 1 <= max_requests <= MAX_REQUESTS
                or type(limit) is not int or not 1 <= limit <= MAX_PAGE
                or type(offset) is not int or not 0 <= offset < MAX_WINDOW
                or offset + limit > MAX_WINDOW or type(restart_episode) is not bool or type(adapt_drift) is not bool
                or restart_episode and checkpoint is None):
            _fail()
        if (any(v is not None and (type(v) is not str or len(v) > 500) for v in (status, q, tags, sort))
                or max_hours_to_resolution is not None and (type(max_hours_to_resolution) is not int
                                                             or not 0 <= max_hours_to_resolution <= 2**63 - 1)
                or tradeable_only is not None and type(tradeable_only) is not bool):
            _fail()
        filters = {"status": status, "q": q, "tags": tags, "sort": sort,
                   "max_hours_to_resolution": max_hours_to_resolution, "tradeable_only": tradeable_only}
        query = _digest({"venue": venue, "limit": limit, "offset": offset, **filters})
        state = self._open(checkpoint, query) if checkpoint is not None else _new_state(query, offset)
        pages, observations, prior_episodes = [], [], []
        failure = None

        def result(reason):
            return {"episode_id": state["episode"], "prior_episode_id": state["prior_episode"],
                    "query_sha256": query, "checkpoint": self._seal(state), "stop_reason": reason,
                    "next_offset": state["cursor"] if state["state"] == "active" else None,
                    "observed_market_count": len(state["ids"]), "provider_cap_observed": state["cap"],
                    "pages": pages, "observations": observations, "prior_episodes": prior_episodes, "failure": failure,
                    "snapshot_attested": False}

        def read(role, start, size):
            nonlocal failure, max_requests
            max_requests -= 1
            try:
                payload = self._scope.page(venue=venue, limit=size, offset=start, **filters)
            except ProviderError as err:
                if err.code == "VALIDATION_ERROR":
                    raise
                delay = getattr(err, "retry_after_ms", None)
                if type(delay) is not int or not 0 <= delay <= 86_400_000:
                    delay = None
                if err.code == "RATE_LIMITED" and delay is not None:
                    state["not_before_ms"] = int(self._clock() * 1000) + delay
                failure = {"role": role, "offset": start, "code": err.code, "retry_after_ms": delay}
                return None, "rate_limited" if err.code == "RATE_LIMITED" else "provider_error"
            receipt = {"episode_id": state["episode"], "role": role, "offset": start, "limit": size,
                       "ordered_digest": _anchor(payload),
                       "received_count": len(payload["markets"]), "accepted_count": 0, "disposition": "unverified"}
            pages.append(receipt)
            return payload, None

        def recover(reason):
            nonlocal state, observations
            state["state"] = "drift"
            if not adapt_drift or max_requests == 0 or prior_episodes:
                return False
            prior_episodes.append({"episode_id": state["episode"], "checkpoint": self._seal(state),
                                   "reason": reason, "observed_market_count": len(state["ids"]),
                                   "observations": observations})
            state = _new_state(query, offset, state["episode"])
            observations = []
            return True

        remaining = state["not_before_ms"] - int(self._clock() * 1000)
        if remaining > 0:
            failure = {"role":"checkpoint", "offset":state["cursor"], "code":"RATE_LIMITED",
                       "retry_after_ms": remaining}
            return result("cooldown")
        if restart_episode:
            state = _new_state(query, offset, state["episode"])
        if state["state"] != "active":
            return result("restart_required" if state["state"] == "drift" else state["state"])

        if state["anchor"] is not None:
            # One request to validate the previous exact page, one or more for new data.
            if max_requests < 2:
                return result("anchor_budget_required")
            original = state["anchor"]
            payload, error = read("anchor", original["offset"], original["limit"])
            if error is not None:
                return result(error)
            receipt = pages[-1]
            if not hmac.compare_digest(original["digest"], receipt["ordered_digest"]):
                receipt["disposition"] = "anchor_drift"
                if not recover("anchor_drift"):
                    return result("anchor_drift")
            else:
                receipt["disposition"] = "anchor_matched"

        accepted = set(state["ids"])
        while max_requests > 0:
            start = state["cursor"]
            size = min(limit, MAX_WINDOW - start)
            payload, error = read("observation", start, size)
            if error is not None:
                return result(error)
            meta, records = payload["page"], payload["markets"]
            receipt = pages[-1]
            ids = [_digest(row["id"]) for row in records]
            # Do not adopt ambiguous pages or subtract previously observed rows.
            if meta["status"] == "unstable_window":
                reason = "short_page"
            elif state["anchor"] is not None and meta["total"] != state["total"]:
                reason = "total_drift"
            elif set(ids) & accepted:
                reason = "repeated_market_id"
            else:
                reason = None
            if reason is not None:
                receipt["disposition"] = reason
                if recover(reason):
                    accepted = set()
                    continue
                return result(reason)
            state["total"] = meta["total"]
            state["cap"] |= meta["truncated"] is True or meta["capped_at_limit"] is True or meta["total"] == MAX_WINDOW
            state["anchor"] = {"offset": start, "limit": size, "digest": receipt["ordered_digest"]}
            state["ids"].extend(ids)
            accepted.update(ids)
            receipt.update(disposition="accepted", accepted_count=len(records))
            observations.extend({"page_offset": start, "market": row} for row in records)
            next_offset = meta["next_offset"]
            if meta["status"] == "unknown_window":
                state["state"] = "unknown_window"
            elif next_offset is None:
                state["state"] = "capped_window" if state["cap"] else "end_of_window"
            else:
                state["cursor"] = next_offset
            if state["state"] != "active":
                return result(state["state"])
        return result("request_budget")
