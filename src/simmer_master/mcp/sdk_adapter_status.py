"""Pure local diagnostic; no provider call, package load or credential lookup."""
from copy import deepcopy
import hashlib

from ..adapters.sdk_read import SDK_VERSION
from .registry import canonical


TOOL_NAME = "sm_sdk_adapter_status"
_ADAPTER_STATES = ("NOT_CONFIGURED", "INITIALIZED_LOCAL_ONLY")
_WARNING = "Local startup wiring only. Provider SDK, REST and MCP parity was not tested."


def _closed(properties):
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": list(properties)}


def contract(error_schema):
    """Reuse the gateway error envelope, with a closed diagnostic-only success."""
    return {
        "name": TOOL_NAME,
        "description": "Report local pinned SDK read-adapter wiring. No provider or account request.",
        "inputSchema": _closed({}),
        "outputSchema": {
            "type": "object",
            "oneOf": [
                _closed({
                    "status": {"const": "ok"},
                    "request_id": {"type": "string", "minLength": 1},
                    "source": {"const": "project"},
                    "data": _closed({
                        "schema_id": {"const": "project-sdk-adapter-status-v1"},
                        "configured_guard": {"enum": list(_ADAPTER_STATES)},
                        "pinned_sdk_version": {"const": SDK_VERSION},
                        "observed_provider_sdk_execution": {"const": "NOT_RUN"},
                        "observed_provider_parity": {"const": "NOT_RUN"},
                    }),
                    "complete": {"const": True},
                    "warnings": {"const": [_WARNING]},
                    "provenance": {"const": "derived"},
                    "schema_revision": {"const": "v3.1"},
                    "evidence_ref": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$"},
                }),
                deepcopy(error_schema),
            ],
        },
    }


def projection(request_id, *, initialized):
    """Do not touch SDK, network, account, process environment, or files."""
    if type(initialized) is not bool:
        raise TypeError("Expected a local adapter state")
    data = {
        "schema_id": "project-sdk-adapter-status-v1",
        "configured_guard": _ADAPTER_STATES[int(initialized)],
        "pinned_sdk_version": SDK_VERSION,
        "observed_provider_sdk_execution": "NOT_RUN",
        "observed_provider_parity": "NOT_RUN",
    }
    return {
        "status": "ok", "request_id": request_id, "source": "project",
        "data": data, "complete": True, "warnings": [_WARNING],
        "provenance": "derived", "schema_revision": "v3.1",
        "evidence_ref": "sha256:" + hashlib.sha256(canonical(data).encode("ascii")).hexdigest(),
    }
