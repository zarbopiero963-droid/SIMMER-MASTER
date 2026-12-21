"""Embedded local MCP; owner determines scope and permissions outside requests."""
from time import time
import json

READ = "sm_strategy_config_read"
CHANGE = "sm_strategy_config_change"


def configuration_server(store, *, allow_changes=False, clock=time):
    from mcp.server import Server
    from mcp.types import TextContent, Tool
    from .strategy_config import ConfigError, shape

    if type(allow_changes) is not bool:
        raise ValueError("Explicit local permission required")
    server = Server("simmer-master-strategy-configuration")

    @server.list_tools()
    async def tools():
        return [Tool(name=name, description="Local strategy configuration only, no execution",
                     inputSchema={"type": "object"}) for name in
                ((READ, CHANGE) if allow_changes else (READ,))]

    @server.call_tool()
    async def call(name, arguments):
        if name not in (READ, CHANGE) or (name == CHANGE and not allow_changes):
            raise ConfigError("Not authorized")
        if type(arguments) is not dict:
            raise ConfigError("Object required")
        verb = arguments.get("verb")
        if name == READ:
            if verb == "get":
                shape(arguments, ("verb", "id", "version"))
                out = store.get(arguments["id"], arguments["version"])
            elif verb == "compare":
                shape(arguments, ("verb", "id", "left", "right"))
                out = store.compare(arguments["id"], arguments["left"], arguments["right"])
            elif verb == "history":
                shape(arguments, ("verb", "id"))
                out = store.history(arguments["id"])
            else:
                raise ConfigError("Unknown read operation")
        else:
            at = int(clock())
            if verb == "create":
                shape(arguments, ("verb", "id", "mode", "spec"))
                out = store.create(arguments["id"], arguments["mode"], arguments["spec"], at=at)
            elif verb == "duplicate":
                shape(arguments, ("verb", "id", "source", "version"))
                out = store.create(arguments["id"], None, None, at=at,
                                   duplicate_from=(arguments["source"], arguments["version"]))
            else:
                shape(arguments, ("verb", "id", "expected_version", "expected_state", "revision", "spec"))
                out = store.change(arguments["id"], verb, expected_version=arguments["expected_version"],
                                   expected_state=arguments["expected_state"], expected_revision=arguments["revision"],
                                   at=at, spec=arguments["spec"])
        return [TextContent(type="text", text=json.dumps({"scope": store.scope,
                            "execution": "not_connected", "data": out}, sort_keys=True))]
    return server
