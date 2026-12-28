"""Scoped provider metadata for operator-selected, explicit Correct Score candidates.

This is not event discovery, a payout-rule proof, or a SIM trade quote.
"""
from dataclasses import dataclass

from simmer_master.catalog import CatalogReads, ident, rows
from simmer_master.markets.correct_score import _SCORE, deny
from simmer_master.projections import fields, page, typed


@dataclass(frozen=True)
class ScoreCandidate:
    market_id: str
    outcome: str


@dataclass(frozen=True)
class SelectedScoreGroup:
    event_ref: str
    candidates: tuple[ScoreCandidate, ...]
    completeness: str = "NOT_ESTABLISHED"
    simulation_price: None = None
    execution_permitted: bool = False
    source: str = "local_fixture"


class ScoreCatalogReads:
    def __init__(self, base: CatalogReads):
        if type(base) is not CatalogReads:
            raise ValueError("A scoped catalog must be configured")
        self.base = base

    def catalog(self, *, event_id, market_ids, only_complete=True, venue=None):
        if type(only_complete) is not bool:
            deny("VALIDATION_ERROR")
        if only_complete:
            # Sibling aggregation does not prove a payout partition, even with
            # an option labelled "other". Do not attempt discovery by text.
            deny("BLOCKED_PROVIDER_CONTRACT")
        group = self.observe_selected(event_ref=event_id, market_ids=market_ids, venue=venue)
        records = [dict(record_id=row.market_id, fields=fields(
            outcome=("string", row.outcome, None),
            event_ref=("string", group.event_ref, None),
            selection_only=("boolean", True, None),
            completeness=("string", group.completeness, None),
            execution_permitted=("boolean", False, None),
        )) for row in group.candidates]
        return typed("correct-score.candidates-v1", records, page(len(records), more=True))

    def observe_selected(self, *, event_ref, market_ids, venue=None):
        expected_event = ident(event_ref)
        if venue is not None and venue not in ("polymarket", "kalshi"):
            deny("VALIDATION_ERROR")
        if type(market_ids) not in (tuple,list) or not 2 <= len(market_ids) <= 20:
            deny("VALIDATION_ERROR")
        ids=tuple(ident(x) for x in market_ids)
        if len(set(ids))!=len(ids):
            deny("VALIDATION_ERROR")
        # Use the existing configured provider identity/GET allowlist and one bounded
        # exact-IDs lookup. Do not query by free text, infer siblings, or follow links.
        data=self.base._read("/api/sdk/markets", ids=",".join(sorted(ids)),limit=len(ids),offset=0)
        if any(data.get(k,False) is not False for k in ("truncated","capped_at_limit")):
            deny("BLOCKED_PROVIDER_CONTRACT")
        observed=rows(data,"markets",max_items=len(ids))
        by_id={}
        seen_outcomes=set()
        for row in observed:
            mid=row.get("id")
            outcome=row.get("outcome_name")
            if (type(mid) is not str or mid not in ids or mid in by_id
                    or row.get("event_ref")!=expected_event or row.get("status")!="active"):
                deny("SCOPE_DENIED")
            if venue is not None and row.get("import_source") != venue:
                deny("SCOPE_DENIED")
            if (type(outcome) is not str or (outcome!="other" and not _SCORE.fullmatch(outcome))
                    or outcome in seen_outcomes):
                deny("BLOCKED_PROVIDER_CONTRACT")
            seen_outcomes.add(outcome)
            by_id[mid]=ScoreCandidate(mid,outcome)
        if set(by_id)!=set(ids):
            deny("BLOCKED_PROVIDER_CONTRACT")
        return SelectedScoreGroup(expected_event,tuple(by_id[k] for k in sorted(by_id)),
                                  source="local_fixture" if self.base.client.fixture_mode else "simmer_rest")
