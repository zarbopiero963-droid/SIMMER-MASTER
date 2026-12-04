"""Measure checked local audit and immutable REST fixtures, never provider latency."""
import json
import os
import resource
import time
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit.drift_report import Source, diff
from simmer_master.adapters.sdk_read import OfflineSdkReadGuard
from simmer_master.rest_reads import HttpResponse, SimmerRestReads


def measure(action, valid):
    result = []
    for _ in range(3):
        data = []
        for i in range(1050):
            start = time.perf_counter_ns()
            out = action()
            elapsed = (time.perf_counter_ns()-start)/1e6
            if not valid(out):
                raise ValueError("Benchmark produced an unexpected observation")
            if i>=50:
                data.append(elapsed)
        data.sort()
        result.append(dict(n=1000,p50_ms=round(data[499],3),p95_ms=round(data[949],3),p99_ms=round(data[989],3)))
    return result


def rest(method,url,headers,timeout):
    if (method,url)!=("GET","https://api.simmer.markets/api/sdk/health") or "Authorization" in headers:
        raise ValueError("No external or authenticated benchmark")
    return HttpResponse(200,{"content-type":"application/json"},b'{"ok":true}')


def main():
    old={"fixture-openapi":Source("fixture-openapi","json",b'{"paths":{"/sample":{"get":{"required":true}}}}')}
    new={"fixture-openapi":Source("fixture-openapi","json",b'{"paths":{"/sample":{"get":{"required":false}}}}')}
    fixture = {"checked_at":"2026-12-03T00:00:00Z","venues":{"sim":{}}}
    sdk = OfflineSdkReadGuard(Path(os.environ["SIMMER_SDK_SDIST"]),fixture)
    cases={"sdk_pinned_source_fixture":measure(sdk.briefing,lambda x:x==fixture),
           "drift_compare_fixture":measure(lambda:diff(old,new), lambda x:len(x["sources"][0]["nodes"])==1),
           "rest_read_fixture":measure(SimmerRestReads(transport=rest).health,
                                       lambda x:x=={"up":True,"http_status":200})}
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps({"scope":"local_fixture", "warmup":50,"cases":cases,"rss_kib":rss},sort_keys=True))
    assert rss<=512*1024 and all(s["p95_ms"]<=100 and s["p99_ms"]<=250 for group in cases.values() for s in group)


if __name__=="__main__":
    main()
