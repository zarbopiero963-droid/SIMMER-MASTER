"""Private SIMMER qualification: real MCP STDIO observations, never a write client."""
import anyio,hashlib,json,math,os,sys,time,fcntl
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from jsonschema import Draft202012Validator

candidate="699041678ce92a4343677360342cf508379c3fe6"
root=Path(sys.argv[1])
journal=root/"soak.jsonl"
status=root/"soak-status.json"
clean={"HOME":str(root),"PATH":"/usr/bin:/bin","PYTHONPATH":str(root/"exact/src"),
       "PYTHONDONTWRITEBYTECODE":"1","SIMMER_MASTER_ENABLE_CATALOG":"0"}
def durable(path,line):
    with open(path,"a",encoding="ascii") as f:
        f.write(json.dumps(line,sort_keys=True)+"\n")
        f.flush();os.fsync(f.fileno())
def write_status(line):
    tmp=root/"status-next.json"
    durable(tmp,line)
    os.replace(tmp,status)
    fd=os.open(root,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
async def run():
    params=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
      "--build-sha",candidate,"--evidence-dir",str(root/"public-evidence"),"--sdk-adapter-status"],env=clean)
    start=time.monotonic(); utc=int(time.time())
    serial=0
    try:
        # Keep one real client/server session running independently of any AI conversation.
        async with stdio_client(params) as (r,w):
            async with ClientSession(r,w) as s:
                with anyio.fail_after(15):
                    await s.initialize()
                    tools={t.name:t for t in (await s.list_tools()).tools}
                    assert set(tools)=={"sm_get_health","sm_get_version_check","sm_agent_status","sm_briefing","sm_sdk_adapter_status"}
                    async def call(name):
                        t=tools[name]
                        out=await s.call_tool(name,{})
                        assert isinstance(out.structuredContent,dict) and t.outputSchema
                        Draft202012Validator(t.outputSchema).validate(out.structuredContent)
                        return out.structuredContent,out.isError
                    anon,error=await call("sm_agent_status")
                    assert error and anon["error"]["code"]=="BLOCKED_AUTHORIZATION"
                    try:
                        health,err=await call("sm_get_health")
                        public="PASS" if not err and health["source"]=="simmer_rest" and health["data"]["http_status"]==200 else "NO_PROOF"
                    except Exception:
                        public="NO_PROOF"
                period=900
                while True:
                    with anyio.fail_after(15):
                        then=time.monotonic()
                        data,error=await call("sm_sdk_adapter_status")
                        assert not error and data["source"]=="project" and data["data"]["observed_provider_parity"]=="NOT_RUN"
                        now=time.monotonic()
                    line={"candidate":candidate,"live_or_sim_write_calls":0,"authenticated_provider_calls":0,
                          "kind":"REAL_MCP_STDIO_LOCAL_DIAGNOSTIC","anonymous_identity":"BLOCKED_AUTHORIZATION",
                          "initial_public_health":public,"seq":serial,"utc":int(time.time()),"pid":os.getpid(),
                          "elapsed_s":int(now-start),"latency_ms":round((now-then)*1000,3),
                          "validated_tool_count":len(tools),"transport":"stdio"}
                    durable(journal,line)
                    if now-start>=86400:
                        assert serial>=96
                        write_status(dict(line,state="COMPLETE_LOCAL_MCP_OBSERVATION"))
                        return
                    write_status(dict(line,state="OBSERVING"))
                    serial+=1
                    await anyio.sleep(max(0,start+period*serial-time.monotonic()))
    except BaseException as e:
        write_status({"state":"ABORTED","candidate":candidate,"elapsed_s":int(time.monotonic()-start),
                      "failure_class":type(e).__name__,"seq":serial,"utc":int(time.time())})
        raise SystemExit(2)
with open(root/"soak.lock","a",encoding="ascii") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if journal.exists() or status.exists():raise SystemExit(4)
    anyio.run(run)
