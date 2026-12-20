"""Lazy binding to existing Simmer boundaries; not an authorization layer."""


class SimmerPlugin:
    """Load only the requested surface; preserve its errors and policies."""

    @staticmethod
    def rest_reads(**options):
        from ..rest_reads import SimmerRestReads
        return SimmerRestReads(**options)

    @staticmethod
    def sdk_reads(**options):
        from ..adapters.sdk_read import GuardedSdkRouteReads
        return GuardedSdkRouteReads(**options)

    @staticmethod
    def native_mcp_relay(**options):
        from ..execution.native_mcp_relay import make_native_mcp_relay
        return make_native_mcp_relay(**options)

    @staticmethod
    def serve_stdio(args):
        from ..mcp_stdio import main
        return main(args)


SIMMER = SimmerPlugin()
