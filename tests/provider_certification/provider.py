"""GET-only authenticated client for certification reads.

Used for documents the repository read allowlist does not expose (notably
``GET /api/sdk/settings``) and for raw-vs-projection parity. It has no method
that can send anything but GET, a fixed origin, a closed path/query allowlist,
no redirects, no retries, no ambient proxy/credentials and a bounded body.
"""
from dataclasses import dataclass
import json
import time

import httpx

ORIGIN = "https://api.simmer.markets"
ALLOWED = {
    "/api/sdk/settings": frozenset(),
    "/api/sdk/user/settings": frozenset(),
    "/api/sdk/agents/me": frozenset(),
    "/api/sdk/portfolio": frozenset({"venue"}),
    "/api/sdk/positions": frozenset({"venue", "status"}),
    "/api/sdk/trades": frozenset({"venue", "agent_id", "limit", "offset", "market_id"}),
    # Public discovery read, used for the REST/SDK/MCP catalogue and quote parity.
    "/api/sdk/markets": frozenset({"limit", "sort"}),
}
VENUE_REQUIRED = frozenset({"/api/sdk/portfolio", "/api/sdk/positions", "/api/sdk/trades"})
MAX_BODY = 1 << 20
RATE_HEADERS = ("x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset", "retry-after")


class ReadRefused(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Observation:
    path: str
    status: int
    body: object  # parsed JSON object for HTTP 200, else None (body never relayed)
    rate_limit: dict
    elapsed_ms: int


class ReadOnlyProvider:
    def __init__(self, api_key, *, transport=None, timeout=10.0):
        if type(api_key) is not str or not api_key:
            raise ReadRefused("API_KEY_MISSING")
        self._key = api_key
        self._transport = transport
        self._timeout = timeout
        self.observations = []

    def get(self, path, query=None):
        query = dict(query or {})
        if path not in ALLOWED or not set(query) <= ALLOWED[path]:
            raise ReadRefused("READ_NOT_ALLOWLISTED")
        if path in VENUE_REQUIRED and query.get("venue") != "sim":
            raise ReadRefused("SIM_VENUE_REQUIRED")
        if any(type(v) is not str for v in query.values()):
            raise ReadRefused("READ_NOT_ALLOWLISTED")
        transport = self._transport or httpx.HTTPTransport(retries=0, trust_env=False)
        started = time.monotonic()
        with httpx.Client(transport=transport, trust_env=False, follow_redirects=False,
                          timeout=httpx.Timeout(self._timeout)) as client:
            with client.stream("GET", ORIGIN + path, params=query, headers={
                    "Authorization": "Bearer " + self._key, "Accept": "application/json",
                    "Accept-Encoding": "identity"}) as response:
                data = bytearray()
                if response.status_code == 200:
                    for chunk in response.iter_raw():
                        data.extend(chunk)
                        if len(data) > MAX_BODY:
                            raise ReadRefused("READ_TOO_LARGE")
                status = response.status_code
                rate = {h: response.headers[h] for h in RATE_HEADERS if h in response.headers}
        body = None
        if status == 200:
            try:
                body = json.loads(bytes(data))
            except ValueError:
                raise ReadRefused("READ_NOT_JSON") from None
            if type(body) is not dict:
                raise ReadRefused("READ_NOT_OBJECT")
        observation = Observation(path, status, body, rate, int((time.monotonic() - started) * 1000))
        self.observations.append(observation)
        return observation

    def document(self, path, query=None):
        """Return the JSON object or refuse: a non-200 is never treated as data."""
        observation = self.get(path, query)
        if observation.status != 200:
            raise ReadRefused("HTTP_%d" % observation.status)
        return observation.body
