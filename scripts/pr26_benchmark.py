"""Measure non-executing local receipt readback."""
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from simmer_master.mcp.review_gateway import ReviewGateway
from simmer_master.wallet.profiles import ManagedSIMProfile

with tempfile.TemporaryDirectory() as d:
    agent="agent_"+"a"*32
    ref="req_"+"d"*32
    profile=ManagedSIMProfile("tenant_"+"1"*32,"ledger_"+"2"*32,frozenset({agent}))
    gate=ReviewGateway(d,profile,clock=lambda:1000,create=True)
    intent=gate.preview(agent,{"request_ref":ref,"action":"TRADE_PARAMETERS","mode":"fixture","expires_utc_seconds":1200})
    expected=gate.record_fixture_receipt(agent,ref,intent.digest)
    series=[]
    for _ in range(3):
        values=[]
        for i in range(1050):
            start=time.perf_counter_ns()
            observed=gate.read_fixture_receipt(agent,ref)
            elapsed=(time.perf_counter_ns()-start)/1e6
            if observed!=expected:
                raise RuntimeError("Offline receipt drift")
            if i>=50:
                values.append(elapsed)
        values.sort()
        scores={f"p{p}_ms":round(values[p*10-1],4) for p in (50,95,99)}
        if scores["p95_ms"]>100 or scores["p99_ms"]>250:
            raise RuntimeError("Receipt read exceeded latency ceiling.")
        series.append(scores)
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if rss>512*1024:
        raise RuntimeError("Receipt store exceeded RSS ceiling.")
    print(json.dumps({"scope":"offline_receipt_read","n_per_series":1000,"warmup":50,"peak_rss_kib":rss,
                      "series":series},sort_keys=True))
