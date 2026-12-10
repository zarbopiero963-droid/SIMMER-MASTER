"""Offline local boundary for credential-scoped strategy reports."""
from dataclasses import dataclass, field

import anyio

from . import oauth

from .oauth import LocalGrant, bearer
from ..risk.policy import RiskRefusal, identifier
from ..strategy_jobs import StrategyJobs


@dataclass(frozen=True)
class StrategyGrantBinding:
    """Trusted local configuration; never deserialize from a tool request."""

    grant: LocalGrant = field(repr=False)
    tenant_ref: str = field(repr=False)
    principal: str = field(repr=False)
    strategies: frozenset[str] = field(repr=False)

    def __post_init__(self):
        if type(self.grant) is not LocalGrant:
            raise ValueError("An explicit local credential verifier is required")
        identifier(self.tenant_ref)
        identifier(self.principal)
        if type(self.strategies) is not frozenset or not 1 <= len(self.strategies) < 200:
            raise ValueError("An explicit bounded strategy grant is required")
        for strategy in self.strategies:
            identifier(strategy)


class StrategyGrantReports:
    """Authenticate and project in one operation, before any ledger access.

    The transport must supply raw Authorization header values, and must never
    populate this configuration from JSON-RPC, query parameters, or other
    client headers. Grant membership explicitly confers this *local* read;
    LocalGrant.tools does not itself confer it. This adapter does not publish a tool, a route, or a token-issuer. The private
    fixture dispatcher may attach the verified operation to one request.
    """

    def __init__(self, *, jobs: StrategyJobs, bindings: tuple[StrategyGrantBinding, ...]):
        if type(jobs) is not StrategyJobs:
            raise ValueError("An explicit local strategy ledger is required")
        if (type(bindings) is not tuple or not 1 <= len(bindings) <= 64
                or any(type(entry) is not StrategyGrantBinding for entry in bindings)):
            raise ValueError("An explicit bounded binding roster is required")
        if len({item.grant.digest for item in bindings}) != len(bindings):
            raise ValueError("Ambiguous strategy credential configuration")
        if len({item.tenant_ref for item in bindings}) != 1:
            raise ValueError("Only one tenant is supported by this local ledger adapter")
        self.__bindings = bindings
        self.__jobs = jobs

    async def authorize(self, *, authorization_values: tuple[bytes, ...]):
        """Return a request-local operation bound to the verified configuration."""
        token = (bearer(authorization_values[0])
                 if type(authorization_values) is tuple and len(authorization_values) == 1
                 else None)
        if token is None:
            raise RiskRefusal("Strategy report not authorized")
        matches = []
        # Examine the whole bounded trusted roster; never use first-match semantics.
        for binding in self.__bindings:
            if await binding.grant.verify(token) == 200:
                matches.append(binding)
        if len(matches) != 1:
            raise RiskRefusal("Strategy report not authorized")
        binding = matches[0]
        def project():
            if binding.grant.expires_at <= oauth.time():
                raise RiskRefusal("Strategy report not authorized")
            try:
                return self.__jobs.strategy_report(
                    tenant_ref=binding.tenant_ref, principal=binding.principal,
                    allowed_strategies=binding.strategies,
                )
            except RiskRefusal:
                raise RiskRefusal("Strategy report not authorized") from None

        async def operation():
            return await anyio.to_thread.run_sync(project)
        return operation

    async def report(self, *, authorization_values: tuple[bytes, ...]):
        operation = await self.authorize(authorization_values=authorization_values)
        return await operation()
