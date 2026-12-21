"""Deterministic virtual fills from explicit instructions, never market forecasts."""
from bisect import bisect_right
from collections import defaultdict
import hashlib
import json


def replay(dataset, *, slippage_bps=0, end_epoch_s=None):
    if type(slippage_bps) is not int or not 0 <= slippage_bps <= 10_000:
        raise ValueError("Invalid slippage bps")
    quotes=defaultdict(list)
    for q in dataset.quote_rows:
        quotes[q.market].append(q)
    times={m:[q.ts for q in group] for m,group in quotes.items()}
    plan=[]
    ledger=[]
    holdings=defaultdict(int)
    depth=defaultdict(int)
    cash=dataset.starting_cash
    fees=0
    slippage_cost=0
    for i,signal in enumerate(dataset.signals):
        idx=bisect_right(times[signal.market],signal.ts)
        group=quotes[signal.market]
        if idx==len(group) or group[idx].ts>signal.deadline:
            state = "censored" if end_epoch_s is not None and signal.deadline >= end_epoch_s else "expired"
            ledger.append((i,state,None,None,0,0))
            continue
        q=group[idx]
        plan.append((q.ts,i,signal,q))
    # Orders can compete across markets for the same cash. Apply by execution
    # time (then input ordinal), not by earlier signal time.
    for ts,i,s,q in sorted(plan):
        buy=s.action=="buy"
        price=q.ask if buy else q.bid
        reference=price
        adverse=(price*slippage_bps+9999)//10_000
        price=min(1_000_000, price+adverse) if buy else max(0, price-adverse)
        max_qty=q.ask_qty if buy else q.bid_qty
        key=(ts,s.market,s.action)
        notion=s.quantity*price
        fee=(notion*dataset.fee_bps+9999)//10_000
        state="virtual_fill"
        if depth[key]+s.quantity>max_qty or reference==0 or price==0:
            state="no_liquidity"
        elif buy and cash<notion+fee:
            state="insufficient_cash"
        elif not buy and holdings[s.market]<s.quantity:
            state="insufficient_position"
        if state=="virtual_fill":
            depth[key]+=s.quantity
            holdings[s.market]+=s.quantity if buy else -s.quantity
            cash+=-notion-fee if buy else notion-fee
            fees+=fee
            slippage_cost+=abs(price-reference)*s.quantity
        ledger.append((i,state,ts,price,s.quantity if state=="virtual_fill" else 0,
                        fee if state=="virtual_fill" else 0))
    mark=sum(quantity*quotes[market][-1].bid for market,quantity in holdings.items())
    report=dict(version=1,dataset_sha256=dataset.digest,dataset_source=dataset.source,
                starting_cash_micros=dataset.starting_cash,ending_cash_micros=cash,
                open_mark_micros=mark,pnl_marked_micros=cash+mark-dataset.starting_cash,
                fee_micros=fees,virtual_fills=sum(x[1]=="virtual_fill" for x in ledger),
                outcomes=sorted(ledger),positions=sorted((m,q) for m,q in holdings.items() if q))
    if slippage_bps:
        report.update(slippage_bps=slippage_bps, slippage_micros=slippage_cost)
    raw=json.dumps(report,sort_keys=True,separators=(",",":")).encode()
    return report|{"report_sha256":hashlib.sha256(raw).hexdigest()}
