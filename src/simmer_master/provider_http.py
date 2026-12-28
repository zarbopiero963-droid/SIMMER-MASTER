"""Bounded HTTP responses and safe errors, common to every provider."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import json
import math
import re
from typing import Mapping

_MAX_BODY = 1024 * 1024


class ProviderError(RuntimeError):
    """A safe, bounded failure. The upstream body is never relayed."""

    def __init__(
        self, code: str, message: str, *, status: int | None = None,
        retry_after_ms: int | None = None, phase: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retry_after_ms = retry_after_ms
        self.retry_after = retry_after_ms
        self.phase = phase


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


def _status_error(response: HttpResponse) -> ProviderError:
    status = response.status
    if status in {401, 403}:
        return ProviderError(
            "BLOCKED_AUTHORIZATION", "Provider denied the read; check scope and entitlement.",
            status=status,
        )
    if status == 402:
        return ProviderError(
            "BLOCKED_PROVIDER_CONTRACT", "Payment-required reads have no authorized fallback.",
            status=status,
        )
    if status == 429:
        retry_after = next((
            value for name, value in response.headers.items() if name.lower() == "retry-after"
        ), "")
        return ProviderError(
            "RATE_LIMITED", "Provider read quota reached; retry only after backoff.",
            status=status, retry_after_ms=_retry_after_ms(retry_after),
        )
    if 300 <= status <= 399:
        return ProviderError("POLICY_DENIED", "Provider redirect was not followed.", status=status)
    if status >= 500 or status == 408:
        return ProviderError(
            "UPSTREAM_UNAVAILABLE", "Provider is temporarily unavailable.", status=status,
        )
    return ProviderError(
        "BLOCKED_PROVIDER_CONTRACT", "Unexpected HTTP status for this read.", status=status,
    )


def _retry_after_ms(value: str) -> int | None:
    if re.fullmatch(r"[0-9]{1,10}", value):
        return int(value) * 1000
    if len(value) > 80:
        return None
    try:
        retry = parsedate_to_datetime(value)
        if retry.tzinfo is None:
            return None
        return max(0, math.ceil((retry - datetime.now(timezone.utc)).total_seconds() * 1000))
    except (ValueError, TypeError, OverflowError):
        return None


def _unique_pairs(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate object key.")
        obj[key] = value
    return obj


def _reject_json_constant(_: str) -> None:
    raise ValueError("Not a JSON number.")


def _json_object(response: HttpResponse) -> dict:
    content_type = next((
        value.split(";", 1)[0].strip().lower()
        for name, value in response.headers.items() if name.lower() == "content-type"
    ), "")
    if content_type != "application/json" or len(response.body) > _MAX_BODY:
        raise ProviderError("SCHEMA_MISMATCH", "Expected a bounded JSON provider response.")
    try:
        payload = json.loads(
            response.body.decode("utf-8"), parse_float=Decimal,
            object_pairs_hook=_unique_pairs, parse_constant=_reject_json_constant,
        )
    except (ValueError, RecursionError, ArithmeticError):
        raise ProviderError("SCHEMA_MISMATCH", "Provider returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise ProviderError("SCHEMA_MISMATCH", "Provider response must be an object.")
    return payload
