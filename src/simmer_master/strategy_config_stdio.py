"""Embedded local MCP; owner determines scope and permissions outside requests."""

from simmer_master.mcp import sdk_compat
from time import time
from asyncio import to_thread
import json

from .strategy_config import FIELD_MAXIMUMS

READ = "sm_strategy_config_read"
CHANGE = "sm_strategy_config_change"


def _object(**fields):
    return {"type":"object", "properties":fields, "required":list(fields), "additionalProperties":False}


def _integer(minimum, maximum):
    return {"type":"integer", "minimum":minimum, "maximum":maximum}


def _enum(*values):
    return {"type":"string", "enum":list(values)}


_ID = {"type":"string","pattern":"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$"}
_VERSION = _integer(1, 10**12)
_STATE = _enum("draft","selected","suspended","archived","removed")
_CONDITIONS = {"type":"array","minItems":1,"maxItems":16,"items":{"type":"object","oneOf":[
    _object(field=_enum(field), op=_enum("lt","lte","eq","gte","gt"), value=_integer(0,limit))
    for field,limit in FIELD_MAXIMUMS.items()
]}}
_READ = {"type":"object", "oneOf":[
    _object(verb=_enum("get"), id=_ID, version={"anyOf":[_VERSION,{"type":"null"}]}),
    _object(verb=_enum("compare"), id=_ID, left=_VERSION, right=_VERSION),
    _object(verb=_enum("history"), id=_ID, after=_integer(0,10**12), limit=_integer(1,100)),
]}


def _spec_schema(capabilities):
    return _object(sport=_ID, competition=_ID, market=_ID, entry=_CONDITIONS, exit=_CONDITIONS,
        actions={"type":"array","minItems":1,"maxItems":len(capabilities),
                 "items":_object(kind=_enum(*sorted(capabilities)),fraction_bps=_integer(1,10000))},
        budget_units=_VERSION, stake_units=_VERSION, max_positions=_integer(1,10000),
        interval_seconds=_integer(1,86400))


def _schemas(capabilities):
    spec = _spec_schema(capabilities)
    return {
        READ: {**_READ, "oneOf":[*_READ["oneOf"], _object(verb=_enum("validate"),spec=spec)]},
        CHANGE: {"type":"object","oneOf":[
            _object(verb=_enum("create"),id=_ID,mode=_enum("manual","assisted","experimental"),spec=spec),
            _object(verb=_enum("duplicate"),id=_ID,source=_ID,version=_VERSION),
            *[_object(verb=verb,id=_ID,expected_version=_VERSION,expected_state=_STATE,
                      revision=_VERSION,spec=schema) for verb,schema in (
                (_enum("edit"),spec), (_enum("start","suspend","resume","archive","remove"),{"type":"null"})
            )]
        ]},
    }


def configuration_server(store, *, allow_changes=False, clock=time):
    from mcp.types import TextContent, Tool
    from .strategy_config import ConfigError, shape

    if type(allow_changes) is not bool:
        raise ValueError("Explicit local permission required")
    schemas = _schemas(store.capabilities)
    server = sdk_compat.new_server("simmer-master-strategy-configuration")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [Tool(name=name, description="Local strategy configuration only, no execution",
                     inputSchema=schemas[name]) for name in
                ((READ, CHANGE) if allow_changes else (READ,))]

    def dispatch(name, arguments):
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
                shape(arguments, ("verb", "id", "after", "limit"))
                out = store.history(arguments["id"], after=arguments["after"], limit=arguments["limit"])
            elif verb == "validate":
                shape(arguments, ("verb", "spec"))
                out = store.validate(arguments["spec"])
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
    @sdk_compat.register_call_tool(server)
    async def call(name, arguments):
        return await to_thread(dispatch, name, arguments)

    return server

async def _serve(store, allow_changes):
    from mcp.server.stdio import stdio_server

    server = configuration_server(store, allow_changes=allow_changes)
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main(argv=None):
    import argparse
    import asyncio
    from .strategy_config import ConfigError, ConfigStore

    parser = argparse.ArgumentParser(description="Local strategy configuration only")
    for option in ("database", "provider", "environment", "account"):
        parser.add_argument("--"+option, required=True)
    parser.add_argument("--action", action="append", choices=("entry","exit"), required=True)
    parser.add_argument("--allow-local-config-changes", action="store_true")
    args = parser.parse_args(argv)
    try:
        store = ConfigStore(args.database, provider=args.provider, environment=args.environment,
                            account=args.account, capabilities=args.action,
                            create_if_missing=args.allow_local_config_changes)
    except ConfigError as exc:
        parser.error(str(exc))
    asyncio.run(_serve(store, args.allow_local_config_changes))


if __name__ == "__main__":
    main()
