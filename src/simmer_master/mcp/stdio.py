"""Standard newline JSON-RPC transport. Keep stdout exclusively for MCP."""
from mcp.server.stdio import stdio_server


async def serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def enabled(env, name):
    """An explicit 0 or absent flag disables a lane; typos fail before startup."""
    value = env.get(name)
    if value not in (None, "0", "1"):
        raise ValueError(f"{name} must be 0 or 1")
    return value == "1"
