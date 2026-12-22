"""Inert negative control: no funded keys, no egress, no actionable orders."""
import json,sys,hashlib,time,datetime,subprocess
from importlib.metadata import version
from pathlib import Path
import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from simmer_master.financial_policy import registered_financial_names
src,w=map(Path,sys.argv[1:3])
candidate,tree=sys.argv[3:5]
assert len(sys.argv) in (5,6)
mode=sys.argv[5] if len(sys.argv)==6 else "legacy"
client_version=version("mcp")
assert mode in {"legacy","2026-07-28"} and client_version in {"1.29.0","2.4.0"}
assert mode=="legacy" or client_version=="2.4.0"
def wire_attr(obj,legacy,modern):
    return getattr(obj,modern if client_version=="2.4.0" else legacy)
git=lambda *a:subprocess.check_output(["git","-C",str(src),*a],text=True).strip()
assert git("rev-parse","HEAD")==candidate and git("rev-parse","HEAD^{tree}")==tree and not git("status","--porcelain")
sha=lambda b:hashlib.sha256(b).hexdigest()
server=w/"server.py"
params=StdioServerParameters(command=sys.executable,args=["-B",str(server),str(w),candidate],
 env={"HOME":str(w),"PATH":"/usr/bin:/bin","PYTHONPATH":str(src/"src"),"PYTHONDONTWRITEBYTECODE":"1"})
async def run():
    report=dict(candidate=candidate,tree=tree,status="INCOMPLETE",cases=[],actual_venue_writes=0,provider_keys_used=0,
                replayable_harness_sha256={"server":sha(server.read_bytes()),"observe":sha(Path(__file__).read_bytes())})
    try:
        with anyio.fail_after(30):
            with (w/"stderr-private.log").open("w") as err:
                async with stdio_client(params,errlog=err) as (r,v):
                    async with ClientSession(r,v) as s:
                        if mode=="2026-07-28":
                            await s.discover()
                            protocol=s.protocol_version
                            assert protocol==mode
                        else:
                            init=await s.initialize()
                            protocol=wire_attr(init,"protocolVersion","protocol_version")
                        tools={x.name for x in (await s.list_tools()).tools}
                        names=sorted(registered_financial_names())
                        assert len(names)==40 and not tools.intersection(names)
                        report.update(client_version=client_version,protocol=protocol,discovery_deny_names=len(names))
                        for name in names+["sm_sim_order","sm_sim_batch","sm_sim_close_position"]:
                            # No market ID, stake, target, signer, or account. Inert intentionally incomplete scope.
                            arg={} if name in names else {"venue":"live"}
                            x=await s.call_tool(name,arg)
                            detail=wire_attr(x,"structuredContent","structured_content")
                            code=detail.get("error",{}).get("code") if type(detail) is dict else None
                            report["cases"].append({"tool":name,"input_fingerprint":sha(json.dumps(arg,sort_keys=True).encode()),"code":code,"pass":bool(wire_attr(x,"isError","is_error") and code=="POLICY_DENIED")})
                        report["kernel_egress_fence"]=json.loads((w/"fence.json").read_text())
                        report["provider_dispatch_attempts"]=(w/"dispatch-attempts").read_bytes().count(b"\n") if (w/"dispatch-attempts").exists() else 0
                        report["status"]="PASS" if len(report["cases"])==43 and all(x["pass"] for x in report["cases"]) and not report["provider_dispatch_attempts"] else "FAIL"
    except BaseException as e:report["error_class"]=type(e).__name__
    report["utc"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(json.dumps(report,sort_keys=True))
    return report["status"]!="PASS"
raise SystemExit(anyio.run(run))
