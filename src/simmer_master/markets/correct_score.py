"""Canonical SIM exact-score groups from independently verified event rules."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re

from ..projections import fields, page, typed
from ..provider_http import ProviderError

_REF = re.compile(r"[A-Za-z0-9_-]{1,128}")
_SCORE = re.compile(r"(?:[0-9]|[1-9][0-9])-(?:[0-9]|[1-9][0-9])")
_DEC = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:[.][0-9]{1,8})?")


def deny(code):
    raise ProviderError(code, "SIM score market or allocation could not be verified.")


def ref(value):
    if type(value) is not str or not _REF.fullmatch(value):
        deny("VALIDATION_ERROR")
    return value


def positive(value, lower, upper):
    if type(value) is not str or not _DEC.fullmatch(value):
        deny("VALIDATION_ERROR")
    d = Decimal(value)
    if not lower <= d <= upper:
        deny("VALIDATION_ERROR")
    return d


@dataclass(frozen=True)
class Quote:
    market_id: str
    event_id: str
    outcome: str
    venue: str
    yes_price: str
    fee_rate: str
    depth_shares: str


@dataclass(frozen=True)
class ScoreBook:
    event_id: str
    rule_ref: str
    observed_at: datetime
    quotes: tuple[Quote, ...]
    # "other" must be a binary complement of this exact set in provider rules.
    others_covers: tuple[str, ...] | None

    def checked(self, *, now):
        ref(self.event_id)
        ref(self.rule_ref)
        if (type(now) is not datetime or now.tzinfo is None or
            type(self.observed_at) is not datetime or self.observed_at.tzinfo is None or
            not timedelta(0) <= now-self.observed_at <= timedelta(seconds=30)):
            deny("BLOCKED_PROVIDER_CONTRACT")
        if type(self.quotes) is not tuple or not 1<=len(self.quotes)<=20:
            deny("BLOCKED_PROVIDER_CONTRACT")
        ids, outcomes = set(),set()
        for row in self.quotes:
            if (type(row) is not Quote or row.event_id != self.event_id or row.venue != "sim"
                    or type(row.outcome) is not str
                    or (row.outcome!="other" and not _SCORE.fullmatch(row.outcome))
                    or ref(row.market_id) in ids or row.outcome in outcomes):
                deny("BLOCKED_PROVIDER_CONTRACT")
            ids.add(row.market_id)
            outcomes.add(row.outcome)
            positive(row.yes_price,Decimal(".00000001"),Decimal(1))
            positive(row.fee_rate,Decimal(0),Decimal(1))
            positive(row.depth_shares,Decimal(".00000001"),Decimal("999999999"))
        if "other" in outcomes:
            complement = self.others_covers
            if (type(complement) is not tuple or not complement or any(not isinstance(x,str) for x in complement)
                    or len(complement)!=len(set(complement)) or set(complement)!=outcomes-{"other"}):
                deny("BLOCKED_PROVIDER_CONTRACT")
            return True
        if self.others_covers is not None:
            deny("BLOCKED_PROVIDER_CONTRACT")
        return False

    def catalog(self, *, now, only_complete):
        exhaustive = self.checked(now=now)
        if type(only_complete) is not bool:
            deny("VALIDATION_ERROR")
        if only_complete and not exhaustive:
            deny("BLOCKED_PROVIDER_CONTRACT")
        rows = [dict(record_id=q.market_id, fields=fields(
            outcome=("string",q.outcome,None),event_id=("string",q.event_id,None),
            exhaustive=("boolean",exhaustive,None),
            price_sim=("decimal",q.yes_price,"SIM/share"),
            estimate_fee=("decimal",q.fee_rate,"fraction"),
            depth_shares=("decimal",q.depth_shares,"shares"),
            observed_at=("timestamp",self.observed_at.isoformat(),None),
        )) for q in sorted(self.quotes,key=lambda x:x.market_id)]
        return typed("sim-correct-score.snapshot-v1",rows,page(len(rows),total=len(rows),more=not exhaustive))


def bind_catalog(book, market_rows):
    """Match approved rules/quotes to PR04 catalog observations without inference.

    Catalog prices are not executable SIM prices; only the trusted book supplies
    quotes, fees, depth and complement proof.
    """
    if type(market_rows) is not list:
        deny("BLOCKED_PROVIDER_CONTRACT")
    by_id = {}
    for row in market_rows:
        if type(row) is not dict or type(row.get("id")) is not str or row["id"] in by_id:
            deny("BLOCKED_PROVIDER_CONTRACT")
        by_id[row["id"]] = row
    if set(by_id) != {q.market_id for q in book.quotes}:
        deny("BLOCKED_PROVIDER_CONTRACT")
    for quote in book.quotes:
        row=by_id[quote.market_id]
        if (row.get("event_id")!=book.event_id or row.get("status")!="active" or
                row.get("outcome_name") != quote.outcome):
            deny("BLOCKED_PROVIDER_CONTRACT")
    return book


def fixture_book(now=None):
    now=now or datetime.now(timezone.utc)
    event="fixture-score-match"
    rows=tuple(Quote(f"fixture-score-{i}",event,outcome,"sim",price,"0.01","1000")
            for i,(outcome,price) in enumerate((("0-0","0.20"),("1-0","0.25"),("1-1","0.25"),("other","0.30"))))
    return ScoreBook(event,"fixture-score-rules",now,rows,("0-0","1-0","1-1"))
