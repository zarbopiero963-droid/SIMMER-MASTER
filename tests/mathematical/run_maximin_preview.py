"""100k distinct checks of the preview path reused by the opt-in MCP server."""
import argparse
from datetime import datetime,timezone
from fractions import Fraction
import hashlib
import json
from math import ceil,floor
from pathlib import Path
import random

from simmer_master.execution.dutching import quote_plan_maximin
from simmer_master.markets.correct_score import Quote,ScoreBook
from simmer_master.provider_http import ProviderError

SEED=905233
COUNT=100_000
NOW=datetime(2026,1,1,tzinfo=timezone.utc)


def fixed(n,p):
    return f"{n//10**p}.{n%10**p:0{p}d}"


def run(count):
    rng=random.Random(SEED)
    input_hashes=set()
    budgets=set()
    shapes=set()
    digest=hashlib.sha256()
    output={"feasible":0,"infeasible":0,"missing_outcomes":0}
    for case in range(count):
        budget=2+case%49_999
        n=2+case%19
        complete=bool(case%3)
        raw=[(rng.randrange(10_000_000,98_000_001),rng.randrange(0,10_000_001),
              (rng.randrange(1,151) if case%7==0 else rng.randrange(1_000,15_001))) for _ in range(n)]
        rows=tuple(Quote(f"leg-{j:02}","synthetic-event","other" if complete and j==n-1 else f"{j}-0","sim",
                         fixed(p,8),fixed(f,8),str(depth)) for j,(p,f,depth) in enumerate(raw))
        book=ScoreBook("synthetic-event","synthetic-rule",NOW,rows,
                       tuple(f"{j}-0" for j in range(n-1)) if complete else None)
        chosen=[q.market_id for q in rows]
        rng.shuffle(chosen)
        vector=[budget,n,complete,raw]
        input_hashes.add(hashlib.sha256(json.dumps(vector,separators=(",",":")).encode()).digest())
        budgets.add(budget)
        shapes.add(n)
        unrounded=[Fraction(p*(100_000_000+f),10**16) for p,f,_ in raw]
        prices=[Fraction(ceil(p*10**6),10**6) for p in unrounded]
        caps=[min(budget,floor(p*row[2]*100)) for p,row in zip(unrounded,raw)]
        feasible=all(c>=1 for c in caps) and n<=budget<=sum(caps)
        bad={"case":case,"input":vector}
        try:
            actual=quote_plan_maximin(book,chosen,fixed(budget,2),now=NOW)
        except ProviderError as err:
            if feasible or err.code!="BLOCKED_PROVIDER_CONTRACT":
                raise AssertionError(dict(bad,expected="feasible" if feasible else "capacity refusal",actual=err.code)) from None
            output["infeasible"]+=1
            actual={"status":"capacity refusal"}
        else:
            if not feasible:
                raise AssertionError(dict(bad,expected="capacity refusal",actual=actual))
            stakes=[int(Fraction(row["stake_sim"])*100) for row in actual["rows"]]
            gross=[floor(a/p) for a,p in zip(stakes,prices)]
            checks=(sum(stakes)==budget,all(1<=n0<=c for n0,c in zip(stakes,caps)),
                    len(stakes)==n,actual["algorithm_version"]=="fixture-maximin-v1",
                    actual["outside_selected_max_loss_sim"]==(None if complete else fixed(budget,2)),
                    [Fraction(k["unit_cost_sim"]) for k in actual["rows"]]==prices,
                    [Fraction(k["estimated_gross_sim"])*100 for k in actual["rows"]]==gross,
                    [Fraction(k["estimated_net_sim"])*100 for k in actual["rows"]]==[g-budget for g in gross])
            # Independent certificate: to improve the minimum by a cent, each leg
            # would need at least one cent stake (and enough to pay for that target).
            # Verify with exact fractions instead of rerunning the production search.
            target=min(gross)+1
            required=[max(1,ceil(p*target)) for p in prices]
            unfundable=sum(required)>budget or any(x>c for x,c in zip(required,caps))
            if not all(checks) or not unfundable:
                raise AssertionError(dict(bad,expected="model feasibility and exact upper certificate",actual=actual))
            output["feasible"]+=1
            output["missing_outcomes"]+=not complete
        digest.update((json.dumps([vector,actual],separators=(",",":"),sort_keys=True)+"\n").encode())
    if len(input_hashes)!=count or (count==COUNT and (len(budgets)!=49999 or shapes!=set(range(2,21)))):
        raise ValueError("Corpus does not cover the expected distinct inputs or domains.")
    return {"algorithm_version":"fixture-maximin-v1","seed":SEED,"distinct":len(input_hashes),
            "budget_min_cents":min(budgets),"budget_max_cents":max(budgets),"distinct_budgets":len(budgets),
            "outcome_counts":sorted(shapes),"provenance":"OFFLINE_SYNTHETIC","provider_certification":"NOT_RUN",
            "expected_tolerance_cents":0,"checks":output,"result_sha256":digest.hexdigest()}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    p.add_argument("--expect",type=Path)
    p.add_argument("--smoke",action="store_true")
    args=p.parse_args()
    result=run(100 if args.smoke else COUNT)
    if args.expect and result!=json.loads(args.expect.read_text(encoding="utf-8")):
        raise SystemExit("Unexpected maximin result digest/count; preserve any counterexample.")
    report=json.dumps(result,sort_keys=True,indent=2)+"\n"
    if args.out:
        args.out.write_text(report,encoding="utf-8")
    print(report,end="")
