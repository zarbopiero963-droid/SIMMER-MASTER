"""Reproducible synthetic HARD_MATHEMATICAL corpus; never accesses Simmer."""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import random

from simmer_master.execution.dutching import quote_plan
from simmer_master.markets.correct_score import Quote, ScoreBook
from simmer_master.rest_reads import ProviderError
from simmer_master.settlement_sim import SettlementObservation, reconcile_settlement

SEED = 248377917
NOW = datetime(2026,1,1,tzinfo=timezone.utc)
SCALE = 100_000_000  # price p/10000 times (10000+fee)/10000


def fmt(number, places):
    div = 10**places
    return f"{number//div}.{number%div:0{places}d}"


def integer_oracle(total, prices):
    """Integer division/remainders, independent from product Fraction arithmetic."""
    denominator = sum(prices)
    pieces = [divmod(total * p, denominator) for p in prices]
    remaining = total - sum(base for base, _ in pieces)
    rank = {i:j for j,i in enumerate(sorted(range(len(pieces)),key=lambda i:(-pieces[i][1],i)))}
    stakes = [base+int(rank[i]<remaining) for i,(base,_) in enumerate(pieces)]
    # In integer cents: floor of total shares (or cash if a synthetic win).
    return [(stake,stake*SCALE//price,stake*SCALE//price-total) for stake,price in zip(stakes,prices)]


def check_dutch(rng, seq):
    n = 2 + seq % 19
    budget = rng.randrange(12000,50001)
    quote_inputs = [(rng.randrange(1000,9501),rng.randrange(0,2001)) for _ in range(n)]
    exhaustive = bool(seq%2)
    quotes = tuple(Quote(f"leg-{i:02}","fixture-event","other" if exhaustive and i==n-1 else f"{i}-0",
                         "sim",fmt(price,4),fmt(fee,4),"100000") for i,(price,fee) in enumerate(quote_inputs))
    book=ScoreBook("fixture-event","fixture-rules",NOW,quotes,
                   tuple(f"{i}-0" for i in range(n-1)) if exhaustive else None)
    normalized=(budget,quote_inputs,exhaustive)
    ids=[q.market_id for q in quotes]
    rng.shuffle(ids)
    expected=integer_oracle(budget,[p*(10_000+f) for p,f in quote_inputs])
    plan=quote_plan(book,ids,fmt(budget,2),now=NOW)
    def cents(v):
        return int(v.replace(".",""))
    observed=[(cents(r["stake_sim"]),cents(r["estimated_gross_sim"]),cents(r["estimated_net_sim"])) for r in plan["rows"]]
    if (expected!=observed or sum(s for s,_,_ in observed)!=budget or plan["exhaustive"]!=exhaustive
            or plan["outside_selected_max_loss_sim"]!=(None if exhaustive else fmt(budget,2))
            or plan["partial_fill_possible"] is not True):
        raise AssertionError(dict(suite="DUTCHING",index=seq,input=normalized,expected=expected,
                                  observed=observed,formula="integer remainder allocation and gross floor",
                                  tolerance="0 cents"))
    return normalized,expected,observed


def check_settlement(rng, seq):
    side = ("yes","no")[seq%2]
    outcome=("yes","no","void")[seq%3]
    shares=rng.randrange(1,10**11)
    balance=rng.randrange(1,10**12)
    cost=rng.randrange(1,shares+1)
    expected=cost if outcome=="void" else shares*int(outcome==side)
    after=balance+expected
    observation=SettlementObservation("fixture-account",f"fixture-{seq}",side,outcome,fmt(shares,8),"0",
                                     fmt(balance,8),fmt(after,8),fmt(expected,8),
                                     fmt(cost,8) if outcome=="void" else None)
    inputs=(side,outcome,shares,balance,cost if outcome=="void" else None)
    try:
        actual=reconcile_settlement(observation,expected_scope="fixture-account",observed_receipts=set())
    except ProviderError as err:
        raise AssertionError(dict(suite="SETTLEMENT",index=seq,input=inputs,expected=expected,
                                  observed=err.code,tolerance="0 in 1e-8 units")) from None
    if seq%17==0:
        wrong=replace(observation,balance_after=fmt(after+1,8))
        try:
            reconcile_settlement(wrong,expected_scope="fixture-account",observed_receipts=set())
        except ProviderError:
            pass
        else:
            raise AssertionError(dict(suite="SETTLEMENT",index=seq,input=inputs,expected="DENIED",
                                      observed="accepted 1e-8 discrepancy",tolerance="0 in 1e-8 units"))
    return inputs,expected,actual


def run(dutch=60000, settlement=40000):
    summary={}
    for label,count,fn,offset in (("dutching",dutch,check_dutch,0),("settlement",settlement,check_settlement,1)):
        rng=random.Random(SEED+offset)
        result_digest=sha256()
        seen=set()
        for i in range(count):
            inputs,expected,actual=fn(rng,i)
            seen.add(sha256(json.dumps(inputs,separators=(",",":")).encode()).digest())
            result_digest.update((json.dumps([i,inputs,expected,actual],separators=(",",":"))+"\n").encode())
        if len(seen)!=count:
            raise AssertionError(dict(suite=label,expected=count,unique=len(seen)))
        summary[label]={"inputs":count,"unique":len(seen),"sha256":result_digest.hexdigest(),"seed":SEED+offset}
    return {"scope":"synthetic_only","total_distinct":dutch+settlement,"cases":summary,
            "formula_version":"integer-oracle-v1","tolerance":"zero at modeled integer resolution",
            "authentic_provider":"NOT_RUN","status":"PASS"}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    parser.add_argument("--expect",type=Path)
    parser.add_argument("--smoke",action="store_true")
    args=parser.parse_args()
    report=run(100,100) if args.smoke else run()
    actual=json.dumps(report,indent=2,sort_keys=True)+"\n"
    if args.expect and json.loads(args.expect.read_text())!=report:
        raise SystemExit("Synthetic corpus result changed; examine differences and preserve counterexamples.")
    if args.out:
        args.out.write_text(actual,encoding="utf-8")
    print(actual,end="")
