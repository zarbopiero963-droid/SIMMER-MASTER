"""PR12 introspection. Nothing registers an agent or mutates a provider account."""
import hashlib
import sqlite3

from .projections import fields,page,typed
from .provider_http import ProviderError
from .risk.policy import RiskRefusal,identifier
from .strategy_jobs import accounting_rows

AGENT_DISPATCH={
    "sm_get_agents":"agents", "sm_get_agents_agent_id_cooldowns":"cooldowns",
    "sm_fleet_summary":"fleet", "sm_sim_fleet_accounting":"accounting",
    "sm_post_agents_register":"review","sm_patch_agents_me_settings":"review",
    "sm_post_agents_agent_id_reactivate":"review","sm_post_agents_agent_id_release":"review",
    "sm_patch_agents_agent_id_settings":"review","sm_post_copytrading_execute":"review",
}
LOCAL_TOOL="sm_sim_fleet_accounting"
_PERIODS={"24h","7d","30d","all"}


class AgentViews:
    def __init__(self, path=None):
        self.path=path

    @staticmethod
    def review(review_ref):
        raise ProviderError("POLICY_DENIED","Provider lifecycle and copying are disabled")

    @staticmethod
    def agents():
        raise ProviderError("BLOCKED_AUTHORIZATION","The agent roster requires an owner JWT scope")

    @staticmethod
    def cooldowns(agent_id):
        try:
            identifier(agent_id)
        except RiskRefusal:
            raise ProviderError("VALIDATION_ERROR","Invalid agent reference") from None
        raise ProviderError("BLOCKED_AUTHORIZATION","No owner-authorized cooldown scope")

    @staticmethod
    def fleet(period="24h"):
        if type(period) is not str or period not in _PERIODS:
            raise ProviderError("VALIDATION_ERROR","Unsupported fleet period")
        raise ProviderError("BLOCKED_AUTHORIZATION","Owner-scoped Elite fleet entitlement has not been verified")

    def accounting(self):
        if self.path is None:
            raise ProviderError("POLICY_DENIED","The isolated SIM accounting ledger is not configured")
        try:
            (cap, halt), used, unattributed, rows=accounting_rows(self.path)
        except (RiskRefusal,sqlite3.Error,OSError):
            raise ProviderError("UPSTREAM_UNAVAILABLE","The SIM accounting snapshot is unavailable") from None
        def number(n):
            return ("integer",n,"SIM_cents")
        records=[dict(record_id="shared-capital",fields=fields(
            global_cap=number(cap), allocated=number(used), available=number(cap-used),
            unattributed=("integer",unattributed,None), halt=("boolean",bool(halt),None),
            source=("string","local_fixture",None)))]
        for a,s,b,reserved,exposure,pnl in rows:
            key=hashlib.sha256((a+":"+s).encode()).hexdigest()
            records.append(dict(record_id=key,fields=fields(
                agent_ref=("string",a,None),strategy_ref=("string",s or None,None),
                scope=("string","strategy" if s else "agent",None), budget=number(b),
                reserved=number(reserved),open_cost_basis=number(exposure),realized_pnl=number(pnl))))
        if len(records)>200:
            raise ProviderError("UPSTREAM_UNAVAILABLE","The SIM accounting snapshot exceeds bounded projection")
        return typed("local-shared-sim-accounting.v1",records,page(200,total=len(records)))
