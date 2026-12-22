"""MCP26-PORT: exact SDK 1.29 registration and wire-access seam.

No protocol expansion or fallback. SDK1 still owns validation, request handling,
transport and model serialization. The wrappers preserve the selected handler
and its exception behavior; no authorization decision occurs here. SDK2
support is a separate, reviewed change. Imports remain lazy.
"""


def new_server(*args, **kwargs):
    from mcp.server import Server
    return Server(*args, **kwargs)


def new_admin_server(*args, **kwargs):
    from mcp.server.fastmcp import FastMCP
    return FastMCP(*args, **kwargs)


def register_admin_tool(server):
    return server.tool()


def register_list_tools(server):
    return server.list_tools()


def register_call_tool(server, *, validate_input=True):
    return server.call_tool(validate_input=validate_input)


def register_list_resources(server):
    return server.list_resources()


def register_list_resource_templates(server):
    return server.list_resource_templates()


def register_read_resource(server):
    return server.read_resource()


def call_tool_delegate(server):
    from mcp import types
    return server.request_handlers[types.CallToolRequest]


def set_call_tool_delegate(server, handler):
    from mcp import types
    server.request_handlers[types.CallToolRequest] = handler


def rpc_error(data):
    from mcp.shared.exceptions import McpError
    return McpError(data)


def resource_content(*args, **kwargs):
    from mcp.server.lowlevel.helper_types import ReadResourceContents
    return ReadResourceContents(*args, **kwargs)


def tool_input_schema(tool):
    return tool.inputSchema


def tool_output_schema(tool):
    return tool.outputSchema


def result_structured_content(result):
    return result.structuredContent
