"""Bounded local metadata; not an account, provider, or capability attestation."""

from simmer_master.mcp import sdk_compat
from mcp import types
from pydantic import AnyUrl

from .registry import canonical

URI = "simmer-master://gateway/manifest"


def register(server, registry, *, transport):
    if transport not in {"stdio", "streamable-http"}:
        raise ValueError("Invalid MCP manifest transport")
    @sdk_compat.register_list_resources(server)
    async def list_resources():
        return [types.Resource(uri=AnyUrl(URI), name="gateway-manifest", mimeType="application/json",
                               description="Local discovery fingerprint, not a provider attestation.")]

    @sdk_compat.register_list_resource_templates(server)
    async def list_templates():
        return []

    @sdk_compat.register_read_resource(server)
    async def read_resource(uri):
        if str(uri) != URI:
            raise sdk_compat.rpc_error(types.ErrorData(code=-32002, message="Resource not found"))
        return [sdk_compat.resource_content(content=canonical({**registry.metadata(), "transport": transport}), mime_type="application/json")]
