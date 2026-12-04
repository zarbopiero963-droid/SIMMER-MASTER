"""Non-dispatchable Simmer import intents and same-scope duplicate observations.

The wire draft is for contract review only. No constructor accepts a write
transport; neither importability nor absence is an execution grant.
"""
from dataclasses import dataclass
import hashlib
import json
import re
from types import MappingProxyType
from urllib.parse import urlsplit

from simmer_master.catalog import CatalogReads
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal

_ROUTES = MappingProxyType({
    "polymarket": "/api/sdk/markets/import",
    "kalshi_market": "/api/sdk/markets/import/kalshi",
    "kalshi_event": "/api/sdk/markets/import/kalshi/event",
})
_CONDITION = re.compile(r"0x[0-9a-fA-F]{64}", re.ASCII)
_SLUG = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", re.ASCII)


def reject(code="VALIDATION_ERROR"):
    raise ProviderError(code, "Import intent or duplicate observation could not be verified.")


def canonical_target(kind, target):
    if type(kind) is not str or kind not in _ROUTES or type(target) is not str or not 1 <= len(target) <= 300:
        reject()
    if not target.isascii() or any(ch.isspace() or ord(ch) < 33 or ord(ch) == 127 for ch in target):
        reject()
    if kind != "polymarket" and 3 <= len(target) <= 128 and _SLUG.fullmatch(target):
        return target.upper()
    try:
        parts = urlsplit(target)
    except ValueError:
        reject()
    host = "polymarket.com" if kind == "polymarket" else "kalshi.com"
    if (parts.scheme != "https" or parts.netloc not in {host, "www." + host}
            or "?" in target or "#" in target):
        reject()
    parts_list = parts.path.rstrip("/").split("/")
    prefix = "event" if kind == "polymarket" else "markets"
    expected_length = {3, 4} if kind == "polymarket" else {3}
    if (len(parts_list) not in expected_length or parts_list[:2] != ["", prefix]
            or any(not 1 <= len(x) <= 128 or not _SLUG.fullmatch(x) for x in parts_list[2:])):
        reject()
    if kind != "polymarket":
        if len(parts_list[2]) < 3:
            reject()
        return parts_list[2].upper()
    return f"https://{host}/" + "/".join(parts_list[1:])


@dataclass(frozen=True)
class ImportDraft:
    kind: str
    target: str
    condition_ids: tuple[str, ...]
    intent_digest: str
    executable: bool = False

    def wire_review(self):
        if self.kind == "polymarket":
            body = {"polymarket_url": self.target, "shared": False, "market_ids": list(self.condition_ids)}
        elif self.kind == "kalshi_market":
            body = {"kalshi_url": self.target}
        else:
            body = {"event_ticker": self.target}
        return ("POST", _ROUTES[self.kind], body)


def draft_import(kind, target, *, condition_ids=()):
    canonical = canonical_target(kind, target)
    if type(condition_ids) not in {list, tuple}:
        reject()
    if kind == "polymarket":
        if not 1 <= len(condition_ids) <= 10 or any(
            type(x) is not str or not _CONDITION.fullmatch(x) for x in condition_ids
        ):
            reject()
    elif condition_ids:
        reject()
    ids = tuple(sorted(x.lower() for x in condition_ids))
    if len(set(ids)) != len(ids):
        reject()
    digest = hashlib.sha256(json.dumps(
        ["import-review-v1", kind, canonical, ids], separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")).hexdigest()
    return ImportDraft(kind, canonical, ids, digest)


class ScopedImportReview:
    """Only GET checks through the existing catalog. Local dedup creates no permit."""

    def __init__(self, base: CatalogReads, journal: Journal):
        if type(base) is not CatalogReads or type(journal) is not Journal:
            reject("POLICY_DENIED")
        self.base, self.journal = base, journal
        pin = base.client._sim_pin
        if pin is None:
            reject("BLOCKED_AUTHORIZATION")
        self._scope = hashlib.sha256(("import-review-owner-v1:" + pin).encode("ascii")).hexdigest()

    def inspect(self, kind, target, *, condition_ids=()):
        draft = draft_import(kind, target, condition_ids=condition_ids)
        if draft.kind == "kalshi_event":
            # Single-market check is not an event-wide duplicate check.
            return {"status": "BLOCKED_PROVIDER_CONTRACT", "execution_permitted": False}
        selectors = ([{"condition_id": cid} for cid in draft.condition_ids]
                     if draft.kind == "polymarket" else [{"ticker": draft.target}])
        # Every check has its own existing SIM identity fence. We never infer
        # that a condition is part of the submitted URL from the exists flag.
        observations = []
        for args in selectors:
            found = self.base.check(**args)
            fields = {item["field_id"]: item["value"] for item in found["records"][0]["fields"]}
            exists, mid = fields.get("exists"), fields.get("market_id")
            if type(exists) is not bool or exists and (
                type(mid) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", mid)
            ) or not exists and mid is not None:
                reject("BLOCKED_PROVIDER_CONTRACT")
            observations.append(exists)
        if all(observations):
            status = "ALREADY_PRESENT"
        elif any(observations):
            status = "PARTIALLY_PRESENT_BLOCKED"
        else:
            status = "ABSENCE_OBSERVED_NOT_AUTHORIZED"
        # Separate namespace: safety/audit dedup, not mutation idempotency at
        # the provider. Scope and canonical intent both contribute to the key.
        binding = hashlib.sha256((self._scope + draft.intent_digest).encode("ascii")).hexdigest()
        op = self.journal.prepare(binding, binding, venue="sim")
        return {"status": status, "review_ref": op, "execution_permitted": False}
