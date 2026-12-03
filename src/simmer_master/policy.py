"""PR02 runtime allowlist. It does not derive grants from documentation."""
from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import urlencode

PROVIDER_ORIGIN = "https://api.simmer.markets"


class PolicyViolation(ValueError):
    """The operation falls outside the current read-only runtime policy."""


@dataclass(frozen=True)
class ReadRoute:
    authenticated: bool
    query: frozenset[str]
    requests_per_minute: int | None


_READ_ROUTES = MappingProxyType({
    "/api/sdk/health": ReadRoute(False, frozenset(), None),
    "/api/sdk/version-check": ReadRoute(False, frozenset({"sdk_version"}), 30),
    "/api/sdk/agents/me": ReadRoute(True, frozenset(), 30),
    "/api/sdk/briefing": ReadRoute(True, frozenset({"since"}), 10),
})
PR02_TOOLS = frozenset({
    "sm_get_health", "sm_get_version_check", "sm_agent_status", "sm_briefing",
})


def require_read(method: str, path: str, query: dict[str, str]) -> ReadRoute:
    """Authorize exact routes only, with no user-selectable host or verb."""
    if method not in {"GET", "HEAD"} or path not in _READ_ROUTES:
        raise PolicyViolation("Route or method is outside the PR02 allowlist.")
    route = _READ_ROUTES[path]
    if not set(query) <= route.query or any(type(v) is not str for v in query.values()):
        raise PolicyViolation("Query is outside the PR02 allowlist.")
    return route


def provider_url(path: str, query: dict[str, str]) -> str:
    """Construct a single fixed-origin GET target from bounded parameters."""
    require_read("GET", path, query)
    return PROVIDER_ORIGIN + path + ("?" + urlencode(query) if query else "")
