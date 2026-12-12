"""Bounded local metadata; not an account, provider, or capability attestation."""
from mcp import types
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.shared.exceptions import McpError
from pydantic import AnyUrl

from .registry import canonical

URI = "simmer-master://gateway/manifest"


def register(server, registry, *, transport):
    if transport not in {"stdio", "streamable-http"}:
        raise ValueError("Invalid MCP manifest transport")
    @server.list_resources()
    async def list_resources():
        return [types.Resource(uri=AnyUrl(URI), name="gateway-manifest", mimeType="application/json",
                               description="Local discovery fingerprint, not a provider attestation.")]

    @server.list_resource_templates()
    async def list_templates():
        return []

    @server.read_resource()
    async def read_resource(uri):
        if str(uri) != URI:
            raise McpError(types.ErrorData(code=-32002, message="Resource not found"))
        return [ReadResourceContents(content=canonical({**registry.metadata(), "transport": transport}), mime_type="application/json")]
