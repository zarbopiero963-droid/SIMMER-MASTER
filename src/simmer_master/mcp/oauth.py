"""Small resource-server boundary; no OAuth authorization server or client registration."""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import json
import math
import re
from time import time
from urllib.parse import quote_plus, urlsplit

import anyio
import httpx

SCOPE = "simmer:read"
HTTP_READ_TOOLS = frozenset({"sm_agent_status", "sm_briefing", "sm_get_health", "sm_get_version_check"})
HTTP_PUBLIC_CATALOG_TOOLS = frozenset({"sm_leaderboards", "sm_public_venue_leaderboard", "sm_public_sdk_agent_leaderboard", "sm_public_featured_skill_weather"})
HTTP_PUBLIC_SKILL_TOOLS = frozenset({"sm_skill_catalog"})
HTTP_EXPLICIT_READ_TOOLS = HTTP_READ_TOOLS | HTTP_PUBLIC_CATALOG_TOOLS | HTTP_PUBLIC_SKILL_TOOLS
HEALTH_ONLY = frozenset({"sm_get_health"})


def _check_tool_scope(value):
    if (type(value) is not frozenset or not value or any(type(name) is not str for name in value)
            or not value <= HTTP_EXPLICIT_READ_TOOLS):
        raise ValueError("An explicit bounded MCP read allowlist is required")

TOKEN = re.compile(rb"[A-Za-z0-9._~+/-]{1,2048}={0,2}\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def bearer(header):
    if not isinstance(header, bytes):
        return None
    kind, separator, token = header.partition(b" ")
    return token if separator and kind.lower() == b"bearer" and TOKEN.fullmatch(token) else None


def _numeric(value):
    return type(value) in (int, float) and abs(value) <= 10**12 and math.isfinite(value)


@dataclass(frozen=True)
class LocalGrant:
    """One loopback development credential, never an upstream/API token."""
    digest: str
    expires_at: int
    tools: frozenset[str] = HTTP_READ_TOOLS

    def __post_init__(self):
        _check_tool_scope(self.tools)
        now = time()
        if (type(self.digest) is not str or not DIGEST.fullmatch(self.digest)
                or type(self.expires_at) is not int or not now < self.expires_at <= now + 3600):
            raise ValueError("A local credential digest and expiry within one hour are required")

    async def verify(self, token: bytes) -> int:
        if len(token) < 32 or self.expires_at <= time():
            return 401
        return 200 if compare_digest(sha256(token).hexdigest(), self.digest) else 401


@dataclass(frozen=True)
class OAuthGrant:
    """Match a trusted issuer's resource-specific, freshly introspected token.

    introspect is a trusted async transport supplied by the embedding operator,
    never a URL, callback, or assertion selected by a client. No deployment
    or authorization server is included in this development profile.
    """
    issuer: str
    resource: str
    subject: str = field(repr=False)
    introspect: object = field(repr=False)
    clock: object = time
    tools: frozenset[str] = HEALTH_ONLY

    def __post_init__(self):
        _check_tool_scope(self.tools)
        uri = urlsplit(self.issuer)
        if (uri.scheme != "https" or not uri.hostname or uri.username or uri.password
                or uri.query or uri.fragment or not callable(self.introspect)
                or type(self.subject) is not str or not self.subject.strip()):
            raise ValueError("An exact HTTPS authorization server and trusted verifier are required")

    async def verify(self, token: bytes) -> int:
        try:
            with anyio.fail_after(2):
                info = await self.introspect(token)
            now = self.clock()
        except Exception:
            return 401
        if type(info) is not dict:
            return 401
        audience = info.get("aud")
        matched_resource = audience == self.resource or (type(audience) is list and audience == [self.resource])
        exp, nbf = info.get("exp"), info.get("nbf", now)
        if (info.get("active") is not True or info.get("iss") != self.issuer or not matched_resource
                or not (_numeric(exp) and _numeric(nbf) and _numeric(now) and nbf <= now < exp)
                or info.get("sub") != self.subject):
            return 401
        scopes = info.get("scope")
        return 200 if type(scopes) is str and SCOPE in scopes.split(" ") else 403

@dataclass(frozen=True)
class HTTPSIntrospection:
    """RFC 7662 adapter for a single authorized HTTPS introspection endpoint."""
    url: str
    client_id: str = field(repr=False)
    client_secret: str = field(repr=False)

    def __post_init__(self):
        uri = urlsplit(self.url)
        if (uri.scheme != "https" or not uri.hostname or uri.username or uri.password
                or uri.query or uri.fragment or not self.client_id or not self.client_secret):
            raise ValueError("An exact HTTPS introspection configuration is required")

    async def __call__(self, token: bytes):
        # RFC 6749 §2.3.1 applies form encoding to each component before HTTP Basic.
        # In particular the colon inside a URI client ID is not the Basic separator.
        auth = (quote_plus(self.client_id), quote_plus(self.client_secret))
        async with httpx.AsyncClient(timeout=1.5, follow_redirects=False, trust_env=False,
                                     auth=auth) as client:
            async with client.stream("POST", self.url, headers={"Accept": "application/json"},
                                     data={"token": token.decode("ascii"),
                                           "token_type_hint": "access_token"}) as response:
                if (response.status_code != 200
                        or response.headers.get("content-type", "").split(";", 1)[0] != "application/json"):
                    return None
                raw = bytearray()
                async for part in response.aiter_bytes(chunk_size=4096):
                    raw.extend(part)
                    if len(raw) > 16384:
                        return None
        return json.loads(raw, object_pairs_hook=_unique)


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Ambiguous introspection response")
        result[key] = value
    return result
