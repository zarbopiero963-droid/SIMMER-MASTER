"""One checked allowlist for discovery, input and output contracts."""
import hashlib
import json
import re
from copy import deepcopy
from importlib.resources import files
from types import MappingProxyType

from jsonschema import Draft202012Validator, FormatChecker
from mcp import types

from ..financial_policy import enforce_discovery

NAME = re.compile(r"sm_[a-z0-9_]{1,120}\Z")
SCHEMA_KEYS = ("inputSchema", "outputSchema")


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate contract field")
        result[key] = value
    return result


def pack(stem):
    return json.loads(files("simmer_master").joinpath(stem + "_tools.json").read_text(encoding="utf-8"),
                      object_pairs_hook=unique_pairs)


def _self_contained(value):
    # Runtime contracts are inline; validation must never resolve external
    # references or change dialect through an embedded schema identifier.
    if isinstance(value, dict):
        if value.keys() & {"$ref", "$dynamicRef", "$recursiveRef", "$schema", "$id"}:
            raise ValueError("Runtime schemas must be inline Draft 2020-12 objects")
        for child in value.values():
            _self_contained(child)
    elif isinstance(value, list):
        for child in value:
            _self_contained(child)


class Registry:
    def __init__(self, raw, dispatch, *, effects=None, scopes=None,
                 transport="stdio", authorized_scope=None):
        contracts, validators = {}, {}
        effects = effects or {}
        for original in raw:
            tool = deepcopy(original)
            if set(tool) != {"name", "description", *SCHEMA_KEYS}:
                raise ValueError("Unexpected contract fields")
            name = tool["name"]
            if not isinstance(name, str) or not NAME.fullmatch(name) or name in contracts:
                raise ValueError("Duplicate or invalid runtime tool name")
            for key in SCHEMA_KEYS:
                schema = tool[key]
                if not isinstance(schema, dict) or schema.get("type") != "object":
                    raise ValueError("MCP schemas must have an object root")
                _self_contained(schema)
                Draft202012Validator.check_schema(schema)
                validators[name, key] = Draft202012Validator(schema, format_checker=FormatChecker())
            read_only, destructive, open_world = effects.get(name, (True, False, False))
            contracts[name] = types.Tool(**tool, annotations=types.ToolAnnotations(
                readOnlyHint=read_only, destructiveHint=destructive, openWorldHint=open_world))
        enforce_discovery(contracts)
        enforce_discovery(dispatch)
        if set(contracts) != set(dispatch) or not set(effects) <= set(dispatch):
            raise ValueError("Runtime allowlist mismatch")
        # Activation originates in trusted bootstrap code, never in the evidence inventories.
        if scopes is None:
            scopes = {name: "base" for name in contracts}
        if set(scopes) != set(contracts) or any(
            type(scope) is not str or not re.fullmatch(r"[a-z][a-z0-9_]*", scope)
            for scope in scopes.values()
        ):
            raise ValueError("Runtime profile scope mismatch")
        if authorized_scope is not None and (
            transport != "streamable-http" or type(authorized_scope) is not frozenset
            or not authorized_scope or not authorized_scope <= contracts.keys()
        ):
            raise ValueError("Invalid trusted transport tool scope")
        visible = contracts.keys() if authorized_scope is None else authorized_scope
        contracts = {name: contracts[name] for name in visible}
        self._profile_scopes = MappingProxyType({name: scopes[name] for name in visible})
        self.dispatch = MappingProxyType({name: dispatch[name] for name in visible})
        self._tools = {name: contracts[name] for name in sorted(contracts)}
        self._validators = validators

    def profile_scopes(self):
        return self._profile_scopes

    def tools(self):
        return [tool.model_copy(deep=True) for tool in self._tools.values()]

    def accepts(self, name, key, value):
        try:
            canonical(value)
        except (ValueError, TypeError, RecursionError):
            return False
        return name in self.dispatch and self._validators[name, key].is_valid(value)

    def metadata(self):
        return {"schema_revision": "v3.1", "transport": "stdio",
                "tool_count": len(self._tools),
                "discovery_sha256": hashlib.sha256(
                    canonical([t.model_dump(mode="json", by_alias=True, exclude_none=True)
                               for t in self._tools.values()]).encode("ascii")).hexdigest()}
