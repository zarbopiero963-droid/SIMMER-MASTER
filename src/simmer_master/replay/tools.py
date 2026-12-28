"""PR14 local replay, closed diagnostics, and optional minimized public metadata."""
import re

from ..projections import fields,page,typed
from ..rest_reads import ProviderError,_json_object,SimmerRestReads
from .tapes import load,candles,TapeError
from .backtest import replay


REPLAY_DISPATCH={
    "sm_backtest_report":"report","sm_replay_candles":"candles",
    "sm_replay_tape":"tape","sm_replay_tape_coverage":"coverage",
    "sm_experiment_init":"review","sm_experiment_run":"review","sm_experiment_log":"review",
    "sm_post_troubleshoot":"troubleshoot","sm_post_skills":"review","sm_capabilities":"capabilities",
    "sm_skill_catalog":"skill_catalog","sm_skill_details":"blocked_contract",
    "sm_get_skills_featured":"blocked_contract","sm_get_skill_leaderboard":"blocked_contract",
    "sm_get_skills_mine":"blocked_auth","sm_get_skills_mine_metrics":"blocked_auth",
    "sm_get_skills_mine_metrics_slug_trend":"blocked_auth",
    "sm_get_skills_mine_metrics_slug_insights":"blocked_auth","sm_get_skill_rewards":"blocked_auth",
}
LOCAL_REPLAY=set(REPLAY_DISPATCH)-{"sm_skill_catalog"}
_CATEGORY=frozenset({"weather","copytrading","news","analytics","trading","utility"})
_SLUG=re.compile(r"[A-Za-z0-9_-]{1,128}")
_DIAG={
    "timeout":"Read the provider status; do not retry an uncertain write.",
    "rate_limited":"Respect Retry-After and the local quota; do not retry an uncertain write.",
    "schema_mismatch":"Keep the input isolated and compare with the pinned schema.",
    "auth_denied":"Confirm authorized account scope without exposing any credentials.",
    "unknown":"Inspect sanitized local logs; no provider diagnostics were sent.",
}


def row(record,**attrs):
    return dict(record_id=record,fields=fields(**attrs))


def number(value,unit=None):
    return "integer",value,unit


def string(value):
    return "string",value,None


def block(schema,rows):
    return typed(schema,rows[:200],page(200,total=len(rows),more=len(rows)>200))


class ReplayTools:
    def __init__(self,client,folder=None):
        if type(client) is not SimmerRestReads:
            raise ValueError("Exact read gateway required")
        self.client,self.folder=client,folder

    def _load(self,ref):
        try:
            return load(ref,self.folder)
        except TapeError:
            raise ProviderError("VALIDATION_ERROR","Dataset unavailable, malformed or digest invalid") from None

    def report(self,fixture_ref):
        d=self._load(fixture_ref)
        r=replay(d)
        out=[row("summary",dataset_sha256=string(d.digest),dataset_source=string(d.source),
                 report_sha256=string(r["report_sha256"]),
                 virtual_fills=number(r["virtual_fills"]),starting_cash=number(r["starting_cash_micros"],"virtual_sim_micros"),
                 ending_cash=number(r["ending_cash_micros"],"virtual_sim_micros"),
                 position_mark=number(r["open_mark_micros"],"virtual_sim_micros"),
                 marked_pnl=number(r["pnl_marked_micros"],"virtual_sim_micros"),
                 fees=number(r["fee_micros"],"virtual_sim_micros"))]
        out.extend(row("signal-"+str(i),state=string(state),quote_epoch=number(t,"unix_s") if t else ("null",None,None),
                       price=number(price,"probability_micros") if price is not None else ("null",None,None),
                       quantity=number(q,"shares"),fee=number(fee,"virtual_sim_micros"))
                   for i,state,t,price,q,fee in r["outcomes"])
        return block("offline-backtest.v1",out)

    def tape(self,dataset_ref):
        d=self._load(dataset_ref)
        return block("offline-tape.v1",[row(str(i),epoch=number(q.ts,"unix_s"),market=string(q.market),
                     bid=number(q.bid,"probability_micros"),ask=number(q.ask,"probability_micros"),
                     bid_depth=number(q.bid_qty,"shares"),ask_depth=number(q.ask_qty,"shares"),
                     dataset_sha256=string(d.digest),dataset_source=string(d.source))
                     for i,q in enumerate(d.quote_rows)])

    def candles(self,dataset_ref,market_id):
        d=self._load(dataset_ref)
        try:
            series=candles(d,market_id)
        except TapeError:
            raise ProviderError("VALIDATION_ERROR","Invalid local market identifier") from None
        return block("offline-midpoint-candles-60s.v1",[row(str(t),epoch=number(t,"unix_s"),
                     open=number(o,"half_probability_micros"),high=number(h,"half_probability_micros"),
                     low=number(l,"half_probability_micros"),close=number(c,"half_probability_micros"),
                     quote_count=number(n),dataset_sha256=string(d.digest),dataset_source=string(d.source)) for t,o,h,l,c,n in series])

    def coverage(self,dataset_ref):
        d=self._load(dataset_ref)
        return block("offline-tape-coverage.v1",[row("tape",dataset_sha256=string(d.digest),
                     dataset_source=string(d.source),quote_count=number(len(d.quote_rows)),
                     signal_count=number(len(d.signals)),market_count=number(len({q.market for q in d.quote_rows})),
                     first=number(d.quote_rows[0].ts,"unix_s"),last=number(d.quote_rows[-1].ts,"unix_s"))])

    @staticmethod
    def review(review_ref):
        raise ProviderError("POLICY_DENIED","Not executable: no skill submission or arbitrary experiment runner")

    @staticmethod
    def blocked_contract(**arguments):
        raise ProviderError("BLOCKED_PROVIDER_CONTRACT","Provider response projection not independently established")

    @staticmethod
    def blocked_auth(**arguments):
        raise ProviderError("BLOCKED_AUTHORIZATION","Private or payout-related provider metadata is outside this scope")

    @staticmethod
    def capabilities():
        return dict(component="sm_capabilities",role="SUPPORT_ONLY")

    @staticmethod
    def troubleshoot(error_class):
        if type(error_class) is not str or error_class not in _DIAG:
            raise ProviderError("VALIDATION_ERROR","Unsupported local diagnostic class")
        return block("closed-offline-diagnostic.v1",[
            row(error_class,action=string(_DIAG[error_class]),cost=number(0,"USD"))])

    def skill_catalog(self,category=None,q=None,source=None):
        if not self.client.skills_enabled:
            raise ProviderError("POLICY_DENIED","Public skill metadata reads are disabled")
        if (category is not None and (type(category) is not str or category not in _CATEGORY)
                or q is not None and (type(q) is not str or not re.fullmatch(r"[A-Za-z0-9 _-]{1,120}",q))
                or source is not None):
            raise ProviderError("VALIDATION_ERROR","Invalid local filters; telemetry source not supported")
        raw=_json_object(self.client._get("/api/sdk/skills",{"category":category} if category is not None else {}))
        skills,total=raw.get("skills"),raw.get("total")
        if type(skills) is not list or len(skills)>200 or type(total) is not int or not len(skills)<=total<=10**7:
            raise ProviderError("BLOCKED_PROVIDER_CONTRACT","Unknown public skill response")
        results=[]
        seen=set()
        for data in skills:
            if type(data) is not dict:
                raise ProviderError("BLOCKED_PROVIDER_CONTRACT","Unknown public skill row")
            key,cat=data.get("id"),data.get("category")
            if (type(key) is not str or not _SLUG.fullmatch(key) or key in seen or
                    type(cat) is not str or cat not in _CATEGORY or (category and cat!=category)):
                raise ProviderError("BLOCKED_PROVIDER_CONTRACT","Unknown or duplicated skill attributes")
            seen.add(key)
            slug=data.get("slug")
            safe_slug=slug if type(slug) is str and _SLUG.fullmatch(slug) else None
            if q is None or q.casefold() in " ".join((key,safe_slug or "",cat)).casefold():
                results.append(dict(id=key,slug=safe_slug,category=cat))
        return {"payload":{"skills":results,"total":total}}
