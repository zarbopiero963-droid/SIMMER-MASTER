"""Deterministic cent allocation. No dispatcher, provider orders or wallet."""
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import re

from ..markets.correct_score import ScoreBook, deny, positive, ref
from ..storage.journal import Journal, JournalDenied
from .dutching_optimal import Leg, SCALE, maximize_worst_payout
from .fee_review import venue_fee_component

_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
_CENT = Decimal("0.01")


def decimal_text(value):
    return format(value,"f")


def quote_plan(book, market_ids, budget_sim, *, now):
    exhaustive_book = book.checked(now=now)
    if type(market_ids) is not list or not 2<=len(market_ids)<=20:
        deny("VALIDATION_ERROR")
    ids = sorted(map(ref,market_ids))
    if len(set(ids))!=len(ids):
        deny("VALIDATION_ERROR")
    index = {x.market_id:x for x in book.quotes}
    if not set(ids)<=set(index):
        deny("SCOPE_DENIED")
    budget=positive(budget_sim,Decimal(".02"),Decimal("500"))
    if budget!=budget.quantize(_CENT):
        deny("VALIDATION_ERROR")
    cents = int(budget*100)
    prices={mid:Fraction(index[mid].yes_price)*(1+Fraction(index[mid].fee_rate)) for mid in ids}
    total = sum(prices.values())
    ideal={mid:cents*prices[mid]/total for mid in ids}
    allotted={mid:int(ideal[mid]) for mid in ids}
    residue = cents-sum(allotted.values())
    for mid in sorted(ids,key=lambda i:(-(ideal[i]-allotted[i]),i))[:residue]:
        allotted[mid]+=1
    if any(n==0 for n in allotted.values()):
        deny("VALIDATION_ERROR")
    complete=exhaustive_book and len(ids)==len(index)
    rows=[]
    for mid in ids:
        amount=Decimal(allotted[mid])/100
        shares=Fraction(amount)/prices[mid]
        row=index[mid]
        if shares>Fraction(row.depth_shares):
            deny("BLOCKED_PROVIDER_CONTRACT")
        # Round estimates toward zero, never suggest receiving fractional cents.
        gross=Decimal(int(shares*100))/100
        rows.append({"leg_ref":mid,"outcome":row.outcome,"stake_sim":format(amount,".2f"),
                     "unit_cost_sim":decimal_text(Decimal(prices[mid].numerator)/Decimal(prices[mid].denominator)),
                     "estimated_gross_sim":format(gross,".2f"),
                     "estimated_net_sim":format(gross-budget,".2f")})
    return {"event_id":book.event_id,"budget_sim":format(budget,".2f"),"currency":"SIM",
            "exhaustive":complete,"outside_selected_max_loss_sim":None if complete else format(budget,".2f"),
            "partial_fill_possible":True,
            "assumption":"all modeled legs fill at snapshot cost; actual fills can differ",
            "rows":rows}


MAXIMIN_VERSION = "fixture-maximin-v1"


def quote_plan_maximin(book, market_ids, budget_sim, *, now):
    """Same offline market fixture, a conservative upper unit cost and exact maximin.

    The explicit fixture surcharge is not the documented zero SIM LMSR base
    fee. No live venue, executable price or real commission defaults are used.
    """
    exhaustive = book.checked(now=now)
    if type(market_ids) is not list or not 2 <= len(market_ids) <= 20:
        deny("VALIDATION_ERROR")
    ids = sorted(map(ref, market_ids))
    if len(set(ids)) != len(ids):
        deny("VALIDATION_ERROR")
    by_id = {q.market_id:q for q in book.quotes}
    if not set(ids) <= set(by_id):
        deny("SCOPE_DENIED")
    budget = positive(budget_sim, Decimal(".02"), Decimal("500"))
    if budget != budget.quantize(_CENT):
        deny("VALIDATION_ERROR")
    cents = int(budget * 100)
    legs = []
    for mid in ids:
        q = by_id[mid]
        sim_base = venue_fee_component(venue="offline_sim", market_ref=mid, maker_taker="lmsr",
                                       shares="1", price=q.yes_price, market_rate=None)
        raw_cost = Fraction(q.yes_price) * (1 + Fraction(q.fee_rate)) + sim_base.exact_model_fee
        scaled = raw_cost * SCALE
        upper = -((-scaled.numerator) // scaled.denominator)
        cap = min(cents, int(Fraction(q.depth_shares) * raw_cost * 100))
        if cap < 1:
            deny("BLOCKED_PROVIDER_CONTRACT")
        legs.append(Leg(mid, upper, 1, cap, 0))
    complete = exhaustive and len(ids) == len(by_id)
    try:
        optimum = maximize_worst_payout(legs, remaining_cents=cents, spent_cents=0,
                                        coverage="exhaustive_fixture" if complete else "uncovered_possible")
    except ValueError:
        deny("BLOCKED_PROVIDER_CONTRACT")
    costs = {leg.outcome:leg.upper_unit_cost_micros for leg in legs}
    return {"event_id":book.event_id,"budget_sim":format(budget,".2f"),"currency":"SIM",
            "exhaustive":complete,
            "outside_selected_max_loss_sim":None if complete else format(budget,".2f"),
            "partial_fill_possible":True,"algorithm_version":MAXIMIN_VERSION,
            "assumption":"fixture cost bound and depth; no actual quote, commission or fill",
            "rows":[{"leg_ref":mid,"outcome":by_id[mid].outcome,
                "stake_sim":format(Decimal(stake)/100,".2f"),
                "unit_cost_sim":decimal_text(Decimal(costs[mid])/SCALE),
                "estimated_gross_sim":format(Decimal(net+cents)/100,".2f"),
                "estimated_net_sim":format(Decimal(net)/100,".2f")}
                    for mid,stake,net in optimum.rows]}


def reconcile_fixture_legs(plan, observations):
    """Pure synthetic check: only explicit evidence sets a leg's state.

    "unknown" is preserved; pending/missing legs never become fills. Never
    resubmit, compensate or mutate a provider account.
    """
    if type(observations) is not list:
        deny("VALIDATION_ERROR")
    if (type(plan) is not dict or plan.get("currency") != "SIM"
            or type(plan.get("rows")) is not list or not 2 <= len(plan["rows"]) <= 20):
        deny("BLOCKED_PROVIDER_CONTRACT")
    budget = positive(plan.get("budget_sim"), Decimal(".02"), Decimal("500"))
    expected = {}
    for leg in plan["rows"]:
        if type(leg) is not dict:
            deny("BLOCKED_PROVIDER_CONTRACT")
        mid = ref(leg.get("leg_ref"))
        stake = positive(leg.get("stake_sim"), _CENT, budget)
        if mid in expected or (Fraction(stake) * 100).denominator != 1:
            deny("BLOCKED_PROVIDER_CONTRACT")
        expected[mid] = stake
    if sum(map(Fraction, expected.values())) != Fraction(budget):
        deny("BLOCKED_PROVIDER_CONTRACT")
    observed = {}
    seen_receipts = set()
    for row in observations:
        if type(row) is not dict or set(row)!={"leg_ref","state","spent_sim","receipt_ref"}:
            deny("VALIDATION_ERROR")
        mid = ref(row["leg_ref"])
        if mid in observed or mid not in expected or row["state"] not in ("filled","partial","canceled"):
            deny("BLOCKED_PROVIDER_CONTRACT")
        limit = expected[mid]
        spent = positive(row["spent_sim"],Decimal(0),limit)
        r = row["receipt_ref"]
        if row["state"]=="canceled":
            if spent!=0 or r is not None:
                deny("BLOCKED_PROVIDER_CONTRACT")
        else:
            if spent<=0 or (row["state"]=="filled")!=(spent==limit) or ref(r) in seen_receipts:
                deny("BLOCKED_PROVIDER_CONTRACT")
            seen_receipts.add(r)
        observed[mid]=row["state"]
    return {mid:observed.get(mid,"unknown") for mid in sorted(expected)}


class ScorePreview:
    def __init__(self, book, journal, *, clock=lambda:datetime.now(timezone.utc), maximin_fixture=False):
        if type(book) is not ScoreBook or type(journal) is not Journal:
            raise ValueError("Verified score book and scoped preview journal required")
        if type(maximin_fixture) is not bool:
            raise ValueError("Trusted fixture switch must be boolean")
        self.book,self.journal,self.clock=book,journal,clock
        self._plan = quote_plan_maximin if maximin_fixture else quote_plan

    def catalog(self, *, event_id, only_complete=True):
        if ref(event_id)!=self.book.event_id:
            deny("SCOPE_DENIED")
        return self.book.catalog(now=self.clock(),only_complete=only_complete)

    def preview(self, *, market_ids, budget_sim, venue, dry_run, idempotency_key):
        if venue!="sim" or type(dry_run) is not bool:
            deny("POLICY_DENIED")
        if not dry_run:
            deny("BLOCKED_AUTHORIZATION")
        if type(idempotency_key) is not str or not _KEY.fullmatch(idempotency_key):
            deny("VALIDATION_ERROR")
        plan=self._plan(self.book,market_ids,budget_sim,now=self.clock())
        # Canonical, separate preview-only key; never consumable by order
        # adapters. Repeated equivalent plans bind to the same journal intent.
        envelope={"plan":plan,"rule_ref":self.book.rule_ref,
                  "observed_at":self.book.observed_at.isoformat(),
                  "quotes":[asdict(x) for x in sorted(self.book.quotes,key=lambda r:r.market_id)]}
        wire=json.dumps(envelope,sort_keys=True,separators=(",",":")).encode()
        key="dutch-preview-"+hashlib.sha256(idempotency_key.encode()).hexdigest()
        try:
            self.journal.prepare(key,hashlib.sha256(wire).hexdigest(),venue="sim")
        except JournalDenied:
            deny("IDEMPOTENCY_CONFLICT")
        legs=[dict(leg_ref=x["leg_ref"],state="preview",receipt_ref=None,
                   filled_shares=None,fill_price=None) for x in plan["rows"]]
        return dict(state="preview",currency="SIM",request_key=idempotency_key,legs=legs,
                    receipt_ref=None,reconciliation="not_applicable",atomicity="not_asserted",plan=plan)
