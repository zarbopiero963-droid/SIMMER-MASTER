"""Versioned, trusted local ceilings. This format cannot grant authority."""

from dataclasses import dataclass
import json
import re
from types import MappingProxyType

SCOPES = ("module", "agent", "strategy", "market", "operation")
LIMITS = MappingProxyType({
    "replay_scenarios": 8, "replay_window_seconds": 31 * 86400,
    "observation_age_seconds": 300,
})
MAX_POLICY_BYTES = 16_384
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", re.ASCII)


def _identifier(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"Duplicate policy key: {key!r}")
        out[key] = value
    return out


def _reject(_):
    raise ValueError("Policy limits and version must be integers")


def _limits(value):
    if type(value) is not dict:
        raise ValueError("Policy limits must be a mapping")
    for key, n in value.items():
        if key not in LIMITS or type(n) is not int or not 1 <= n <= LIMITS[key]:
            raise ValueError("Unknown or out-of-range policy limit")
    return tuple(sorted(value.items()))


@dataclass(frozen=True, init=False)
class OperatorPolicy:
    """Immutable profile parsed at the operator boundary, not from a tool call."""

    _general: tuple
    _scopes: tuple

    def __init__(self, raw: bytes):
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_POLICY_BYTES:
            raise ValueError("Local operator policy exceeds the file size limit or is empty")
        try:
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                              parse_float=_reject, parse_constant=_reject)
        except (ValueError, RecursionError):
            raise ValueError("Invalid local operator policy JSON") from None
        if (type(data) is not dict or not {"version", "general"} <= data.keys()
                or data.keys() - {"version", "general", *SCOPES}
                or type(data["version"]) is not int or data["version"] != 1):
            raise ValueError("Expected local operator policy version 1 and known scope names")
        layers = []
        for name in SCOPES:
            scoped = data.get(name, {})
            if type(scoped) is not dict or any(not _identifier(key) for key in scoped):
                raise ValueError("Policy scope requires exact identifiers")
            layers.append(tuple(sorted((key, _limits(value)) for key, value in scoped.items())))
        object.__setattr__(self, "_general", _limits(data["general"]))
        object.__setattr__(self, "_scopes", tuple(layers))

    def export(self):
        data = {"version": 1, "general": dict(self._general)}
        data.update({name: {scope: dict(limits) for scope, limits in layer}
                     for name, layer in zip(SCOPES, self._scopes, strict=True) if layer})
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")

    def ceiling(self, key, *, base, module, operation, agent=None, strategy=None, market=None):
        values = (module, agent, strategy, market, operation)
        if (type(key) is not str or key not in LIMITS or type(base) is not int
                or not 1 <= base <= LIMITS[key] or not _identifier(module)
                or not _identifier(operation)
                or any(v is not None and not _identifier(v) for v in values)):
            raise ValueError("Invalid policy scope or base limit")
        result = min(base, dict(self._general).get(key, base))
        for selector, layer in zip(values, self._scopes, strict=True):
            if selector is not None:
                values_for_scope = dict(dict(layer).get(selector, ()))
                result = min(result, values_for_scope.get(key, result))
        return result
