"""Offline integer maximin allocation under explicit synthetic cost/receipt bounds.

No provider profile, route, credentials, or execution interface is accepted.
"""
from dataclasses import dataclass
import re

SCALE=1_000_000  # explicit millionths of SIM per share; not a provider tick
_MAX=50_000     # cents: local test model, not an account limit
_REF=re.compile(r"[A-Za-z0-9_-]{1,64}\Z",re.ASCII)


@dataclass(frozen=True)
class Leg:
    outcome: str
    upper_unit_cost_micros: int
    minimum_cents: int
    capacity_cents: int
    confirmed_credit_cents: int


@dataclass(frozen=True)
class Allocation:
    rows: tuple[tuple[str,int,int], ...]  # outcome, additional cents staked, modeled net cents
    worst_covered_net_cents: int
    uncovered_net_cents: int | None
    committed_cents: int
    model: str = "offline_maximin_with_explicit_bounds"
    execution_permitted: bool = False


def _bounded_int(value, low, high):
    if type(value) is not int or not low<=value<=high:
        raise ValueError("Invalid bounded integer input in the offline model.")
    return value


def maximize_worst_payout(legs, *, remaining_cents, spent_cents, coverage):
    """Maximize floor worst covered net, with fixed remaining spend.

    Costs must be explicit conservative modeled all-in unit prices for the
    available tranche (not inferred from a snapshot). Confirmed credits are
    already rounded down and belong to disjoint named scenarios. Missing
    receipts and unknown costs must be resolved outside this solver. A caller
    supplying 'exhaustive_fixture' must already provide independent fixture
    proof; there is no event-title or complement inference.
    """
    budget=_bounded_int(remaining_cents,0,_MAX)
    sunk=_bounded_int(spent_cents,0,_MAX-budget)
    if type(coverage) is not str or coverage not in ("exhaustive_fixture","uncovered_possible"):
        raise ValueError("Explicit modeled outcome coverage is required.")
    if type(legs) not in (tuple,list) or not 2<=len(legs)<=20:
        raise ValueError("The offline model needs two to twenty disjoint named scenarios.")
    used=set()
    for leg in legs:
        if (type(leg) is not Leg or type(leg.outcome) is not str or not _REF.fullmatch(leg.outcome)
                or leg.outcome in used):
            raise ValueError("Invalid or duplicate outline of a disjoint outcome.")
        used.add(leg.outcome)
        _bounded_int(leg.upper_unit_cost_micros,1,2*SCALE)
        _bounded_int(leg.minimum_cents,0,_MAX)
        _bounded_int(leg.capacity_cents,leg.minimum_cents,_MAX)
        _bounded_int(leg.confirmed_credit_cents,0,_MAX*SCALE)
        if sunk==0 and leg.confirmed_credit_cents!=0:
            raise ValueError("Prior modeled credit requires a reconciled prior debit.")
    parts=sorted(legs,key=lambda l:l.outcome)
    if not sum(x.minimum_cents for x in parts)<=budget<=sum(x.capacity_cents for x in parts):
        raise ValueError("No feasible allocation at the fixed remaining stake.")

    def needs(target):
        result=[]
        for x in parts:
            beyond=max(0,target-x.confirmed_credit_cents)
            need=max(x.minimum_cents,(beyond*x.upper_unit_cost_micros+SCALE-1)//SCALE)
            if need>x.capacity_cents:
                return None
            result.append(need)
        return result if sum(result)<=budget else None

    # Monotone feasibility: the threshold imposes one independent lower bound per
    # leg. Binary search never assumes a proportional cent-allocation optimum.
    lo=0
    hi=1+min(x.confirmed_credit_cents+x.capacity_cents*SCALE//x.upper_unit_cost_micros for x in parts)
    while hi-lo>1:
        mid=(lo+hi)//2
        if needs(mid) is None:
            hi=mid
        else:
            lo=mid
    positions=needs(lo)
    assert positions is not None
    left=budget-sum(positions)
    for i,x in enumerate(parts):
        extra=min(left,x.capacity_cents-positions[i])
        positions[i]+=extra
        left-=extra
    assert left==0
    invested=budget+sunk
    rows=tuple((x.outcome,stake,x.confirmed_credit_cents+stake*SCALE//x.upper_unit_cost_micros-invested)
               for x,stake in zip(parts,positions))
    return Allocation(rows,min(r[2] for r in rows),
                      -invested if coverage=="uncovered_possible" else None,invested)
