"""MCP26-WIRE: public SDK 2 registration with legacy wire semantics.

Authorization remains in the selected application handler and HTTP boundary.
No implicit protocol or provider fallback is introduced here.
"""

def _private_cache_hints():
    from mcp.server.caching import CACHEABLE_METHODS, CacheHint
    return {method: CacheHint(ttl_ms=0, scope="private") for method in CACHEABLE_METHODS}


def new_server(*args, **kwargs):
    from importlib.metadata import version
    from mcp.server import Server
    # SDK1 filled this default at initialization. Keep truthful metadata
    # across both eras, without overriding an explicit application version.
    kwargs.setdefault("version", version("mcp"))
    return Server(*args, cache_hints=_private_cache_hints(), **kwargs)


def new_admin_server(*args, **kwargs):
    from importlib.metadata import version
    from mcp.server.mcpserver import MCPServer
    kwargs.setdefault("version", version("mcp"))
    class AdminServer(MCPServer):
        async def list_tools(self):
            # SDK2 omits generated Pydantic schema titles. Preserve the five
            # historical admin descriptors without changing SDK2 validation,
            # role filtering, dispatch or result conversion.
            from copy import deepcopy
            result = []
            for tool in await super().list_tools():
                schema = deepcopy(tool.input_schema)
                schema["title"] = tool.name + "Arguments"
                for name, value in schema.get("properties", {}).items():
                    value["title"] = name.replace("_", " ").title()
                output = deepcopy(tool.output_schema)
                if output is not None:
                    output["title"] = tool.name + "Output"
                    for name, value in output.get("properties", {}).items():
                        value["title"] = name.replace("_", " ").title()
                result.append(tool.model_copy(update={"input_schema": schema, "output_schema": output}))
            return result
    return AdminServer(*args, cache_hints=_private_cache_hints(), **kwargs)


def register_admin_tool(server):
    return server.tool()


def _register(server, method, params_type, wrap):
    def decorate(fn):
        server.add_request_handler(method, params_type, wrap(fn))
        return fn
    return decorate


def register_list_tools(server):
    from mcp import types
    def wrap(fn):
        async def handler(ctx, params):
            return types.ListToolsResult(tools=await fn())
        return handler
    return _register(server, "tools/list", types.PaginatedRequestParams, wrap)


def register_call_tool(server, *, validate_input=True, read_only=False):
    """``read_only`` is an explicit opt-in for servers that only read.

    There a result the SDK cannot serialize becomes INVALID_RESPONSE. Otherwise
    it ends a STDIO process, or is an HTTP 500. Never opt in a server with side effects: an error could
    hide an operation already carried out.
    """
    import json
    import jsonschema
    from mcp import types
    from mcp.shared.exceptions import UrlElicitationRequiredError

    def error(message):
        return types.CallToolResult(content=[types.TextContent(type="text", text=message)], is_error=True)

    def encodable(result):
        # What the SDK cannot serialize ends the whole STDIO process, e.g. a
        # lone surrogate that JSON escapes let into provider text. Same
        # serializer as the wire; PydanticSerializationError is a ValueError.
        try:
            result.model_dump_json()
        except ValueError:
            return error("INVALID_RESPONSE")
        return result

    def wrap(fn):
        async def handler(ctx, params):
            result = await respond(ctx, params)
            return encodable(result) if read_only else result

        async def respond(ctx, params):
            try:
                args = params.arguments or {}
                entry = server.get_request_handler("tools/list")
                definitions = (await entry.handler(ctx, types.PaginatedRequestParams())).tools if entry else []
                tool = next((x for x in definitions if x.name == params.name), None)
                if validate_input and tool is not None:
                    try:
                        jsonschema.validate(instance=args, schema=tool.input_schema)
                    except jsonschema.ValidationError as e:
                        return error(f"Input validation error: {e.message}")
                result = await fn(params.name, args)
                if isinstance(result, types.CallToolResult):
                    return result
                if isinstance(result, tuple) and len(result) == 2:
                    content, structured = result
                elif isinstance(result, dict):
                    structured = result
                    content = [types.TextContent(type="text", text=json.dumps(result, indent=2))]
                elif hasattr(result, "__iter__"):
                    content, structured = result, None
                else:
                    return error(f"Unexpected return type from tool: {type(result).__name__}")
                if tool is not None and tool.output_schema is not None:
                    if structured is None:
                        return error("Output validation error: outputSchema defined but no structured output returned")
                    try:
                        jsonschema.validate(instance=structured, schema=tool.output_schema)
                    except jsonschema.ValidationError as e:
                        return error(f"Output validation error: {e.message}")
                return types.CallToolResult(content=list(content), structured_content=structured, is_error=False)
            except UrlElicitationRequiredError:
                raise
            except Exception as e:
                return error(str(e))
        return handler
    return _register(server, "tools/call", types.CallToolRequestParams, wrap)


def register_list_resources(server):
    from mcp import types
    def wrap(fn):
        async def handler(ctx, params):
            return types.ListResourcesResult(resources=await fn())
        return handler
    return _register(server, "resources/list", types.PaginatedRequestParams, wrap)


def register_list_resource_templates(server):
    from mcp import types
    def wrap(fn):
        async def handler(ctx, params):
            return types.ListResourceTemplatesResult(resource_templates=await fn())
        return handler
    return _register(server, "resources/templates/list", types.PaginatedRequestParams, wrap)


def register_read_resource(server):
    from mcp import types
    def wrap(fn):
        async def handler(ctx, params):
            contents = await fn(params.uri)
            return types.ReadResourceResult(contents=[
                types.TextResourceContents(uri=params.uri, text=x.content, mime_type=x.mime_type)
                for x in contents
            ])
        return handler
    return _register(server, "resources/read", types.ReadResourceRequestParams, wrap)


def call_tool_delegate(server):
    return server.get_request_handler("tools/call").handler


def set_call_tool_delegate(server, handler):
    from mcp import types
    server.add_request_handler("tools/call", types.CallToolRequestParams, handler)


def rpc_error(data):
    from mcp.shared.exceptions import MCPError
    return MCPError.from_error_data(data)


def resource_content(*args, **kwargs):
    from mcp.server.lowlevel.helper_types import ReadResourceContents
    return ReadResourceContents(*args, **kwargs)


def tool_input_schema(tool):
    return tool.input_schema


def tool_output_schema(tool):
    return tool.output_schema


def result_structured_content(result):
    return result.structured_content
