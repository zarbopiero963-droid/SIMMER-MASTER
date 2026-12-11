"""PR06 static fixture preview. No transport, funds, market API or MCP registration.

The adapter acknowledges only a synthetic input's shape. It does not price,
estimate a fill, grant entitlement, persist an intent, or execute an order.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Final

MAX_QUANTITY_CHARS: Final = 100

_REQUIRED: Final = frozenset({"market_id", "action", "side", "venue", "dry_run", "idempotency_key"})
_ALLOWED: Final = _REQUIRED | {"amount", "shares"}
_DECIMAL: Final = re.compile(r"(?:[1-9][0-9]*(?:\.[0-9]+)?|0\.[0-9]*[1-9][0-9]*)", re.ASCII)
_FIXTURE_ID: Final = re.compile(r"fixture-[a-zA-Z0-9][a-zA-Z0-9_-]{0,246}", re.ASCII)


class PreviewRejected(ValueError):
    """Fixed-message rejection safe to show without echoing the original input."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fixture_identifier(value: object) -> str:
    if type(value) is not str or len(value) > 255 or not _FIXTURE_ID.fullmatch(value):
        raise PreviewRejected("POLICY_DENIED", "Only synthetic fixture identifiers are allowed.")
    return value


def _positive_quantity(value: object) -> str:
    # Validate canonical decimal grammar before doing any arithmetic.
    # No conversion to float and no rounding, even for long fractional input.
    if type(value) is not str or len(value) > MAX_QUANTITY_CHARS or not _DECIMAL.fullmatch(value):
        raise PreviewRejected("VALIDATION_ERROR", "Quantity must be a positive decimal string.")
    return value.rstrip("0").rstrip(".") if "." in value else value


@dataclass(frozen=True)
class SyntheticPreview:
    market_id: str
    action: str
    side: str
    unit: str
    quantity: str
    request_key: str

    def _digest(self, *, fixture_scope: str) -> str:
        # Diagnostic binding for an in-memory fixture, not an idempotency grant.
        # The real journal, tenant/account ownership and reconciliation gates
        # are independent prerequisites and not implemented here.
        data = {
            "domain": "SIMMER-MASTER:PR06:STATIC-PREVIEW:v3.1",
            "scope": _fixture_identifier(fixture_scope),
            "market": self.market_id, "venue": "sim", "dry_run": True,
            "action": self.action, "side": self.side, "unit": self.unit,
            "quantity": self.quantity, "key": self.request_key,
        }
        wire = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(wire.encode("ascii")).hexdigest()


def validate_synthetic_preview(payload: dict) -> SyntheticPreview:
    if type(payload) is not dict or not _REQUIRED <= payload.keys() <= _ALLOWED:
        raise PreviewRejected("VALIDATION_ERROR", "Unexpected or missing preview fields.")
    if type(payload["venue"]) is not str or payload["venue"] != "sim" or payload["dry_run"] is not True:
        raise PreviewRejected("POLICY_DENIED", "Only explicit SIM fixture preview is allowed.")
    action, side = payload["action"], payload["side"]
    if type(action) is not str or action not in {"buy", "sell"} or type(side) is not str or side not in {"yes", "no"}:
        raise PreviewRejected("VALIDATION_ERROR", "Invalid preview action or side.")
    quantity_key, forbidden = ("amount", "shares") if action == "buy" else ("shares", "amount")
    if quantity_key not in payload or forbidden in payload:
        raise PreviewRejected("VALIDATION_ERROR", "BUY requires amount; SELL requires shares.")
    market_id = _fixture_identifier(payload["market_id"])
    request_key = _fixture_identifier(payload["idempotency_key"])
    quantity = _positive_quantity(payload[quantity_key])
    return SyntheticPreview(
        market_id=market_id, action=action, side=side,
        unit="SIM" if action == "buy" else "shares", quantity=quantity, request_key=request_key,
    )


def preview_fixture_order(payload: dict, *, fixture_scope: str) -> dict:
    """Return a contract-shaped fixture, never a provider receipt or price."""
    request = validate_synthetic_preview(payload)
    digest = request._digest(fixture_scope=fixture_scope)
    return {
        "status": "preview",
        "request_id": "fixture-preview-" + digest,
        "source": "local_fixture",
        "data": {
            "state": "preview", "currency": "SIM", "request_key": request.request_key,
            "receipt_ref": None, "reconciliation": "not_applicable",
            "legs": [{
                "leg_ref": "fixture-leg-" + digest,
                "state": "preview", "receipt_ref": None,
                "filled_shares": None, "fill_price": None,
            }],
            "atomicity": "not_asserted",
        },
        "complete": True,
        "warnings": ["Static fixture only; no quote, provider submission, fill or balance movement."],
        "provenance": "fixture",
        "schema_revision": "v3.1",
    }
