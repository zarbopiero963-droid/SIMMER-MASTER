"""Shared local accounting of simulated strategies. No provider agent or roster."""
import hashlib
import sqlite3

from .projections import fields,page,typed
from .provider_http import ProviderError
from .risk.policy import RiskRefusal
from .strategy_jobs import accounting_rows

AGENT_DISPATCH={"sm_sim_fleet_accounting":"accounting"}


class AgentViews:
    def __init__(self, path=None):
        self.path=path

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
