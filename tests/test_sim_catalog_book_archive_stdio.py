"""Both upstream transports stubbed; exercise the real native MCP server locally."""
from pathlib import Path
import tempfile
import sys
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

COND = "0x" + "a"*64
STAMP = 1776000000000
LIVE = "sm_sim_venue_book"
LOCAL = "sm_sim_venue_book_local"
SERVER = r"""
import anyio,json,sys
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from simmer_master import mcp_stdio
from simmer_master.rest_reads import HttpResponse
from simmer_master.sim_catalog_polymarket_book import validate_book
from simmer_master.sim_catalog_book_archive import SimCatalogBookArchive
mode, root = sys.argv[1:]
root=Path(root)
stamp=1776000000000
cond="0x"+"a"*64
capture=stamp+3000
row={"id":"known","question":"Fixture market","status":"active","import_source":"polymarket","current_probability":0.5}
def wire(method,url,headers,timeout,**ignored):
    assert mode!="local" and method=="GET"
    target=urlsplit(url)
    assert target.netloc=="api.simmer.markets"
    with (root/"wire").open("a") as out: out.write(target.path+"\n")
    if target.path=="/api/sdk/agents/me":
        data={"agent_id":"fixture-agent","real_trading_enabled":True}
    elif target.path=="/api/sdk/markets":
        assert "venue=sim" in target.query and "ids=known" in target.query
        data={"markets":[row],"total":1}
    elif target.path=="/api/sdk/markets/known":
        data={"market":{**row,"polymarket_token_id":"111","polymarket_no_token_id":"112"}}
    else: raise AssertionError("Unexpected provider dispatch")
    return HttpResponse(200,{"content-type":"application/json"},json.dumps(data).encode())
def book(*,yes_token,no_token):
    assert mode!="local" and (yes_token,no_token)==("111","112")
    with (root/"wire").open("a") as out: out.write("stub-public-book\n")
    books=[]
    change=(root/"change").exists()
    for token,outcome,i in (("111","YES",0),("112","NO",1)):
        payload={"market":cond,"asset_id":token,"timestamp":str(stamp+i),
                 "bids":[{"price":"0.41" if change else "0.40","size":"50"}],
                 "asks":[{"price":"0.55","size":"100"}]}
        books.append(validate_book(payload,condition=cond,token=token,outcome=outcome,as_of_ms=capture))
    return {"source":"polymarket_clob_public_book","acquisition_utc_unix_ms":capture,
            "snapshot_simultaneous_attested":False,"market_condition_id":cond,"books":books}
with patch("simmer_master.rest_reads._provider_https",wire),patch("simmer_master.sim_catalog_venue_book.read_binary_books",book):
    if mode=="fixture":
        archive=SimCatalogBookArchive(root/"archive")
        from simmer_master.rest_reads import SimmerRestReads
        reads=SimmerRestReads(transport=wire,catalog_enabled=True,api_key="fixture-only",authorised_sim_agent_id="fixture-agent")
        anyio.run(mcp_stdio.serve,mcp_stdio.build_server(reads,sim_venue_book_enabled=True,sim_market_book_archive=archive))
    else:
        sys.argv=["mcp_stdio","--build-sha","a"*40,"--evidence-dir",str(root/"ev"),"--sim-market-book-dir",str(root/"archive")]
        if mode=="capture": sys.argv.append("--sim-public-venue-book")
        mcp_stdio.main()
"""


class LocalBookNative(unittest.TestCase):
    def test_native_same_call_capture_and_new_offline_process_range(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            (root/"archive").mkdir(mode=0o700)
            async def run():
                from contextlib import asynccontextmanager

                @asynccontextmanager
                async def connected(mode):
                    import os
                    env={"PYTHONPATH":os.environ["PYTHONPATH"],"PYTHONDONTWRITEBYTECODE":"1"}
                    if mode=="capture":
                        env.update(SIMMER_MASTER_READ_API_KEY="fixture-only",SIMMER_MASTER_READ_AGENT_ID="fixture-agent")
                    async with stdio_client(StdioServerParameters(command=sys.executable,args=["-c",SERVER,mode,work],env=env)) as pair:
                        async with ClientSession(*pair) as client:
                            await client.initialize()
                            yield client

                query={"venue":"polymarket","market_id":"known","condition":COND,"outcome":"YES",
                       "start_ms":STAMP-1,"end_ms":STAMP+10}
                async with connected("fixture") as client:
                    result=await client.call_tool(LIVE,{"market_id":"known","venue":"sim"})
                    self.assertFalse(result.is_error,result.structured_content)
                    self.assertNotIn("evidence_ref",result.structured_content)
                    none=await client.call_tool(LOCAL,query)
                    self.assertEqual(none.structured_content["data"]["observations"],[])
                async with connected("capture") as client:
                    refs=set()
                    calls=[{}, {}, {"change": True}]
                    for mode in calls:
                        if mode: (root/"change").touch()
                        result=await client.call_tool(LIVE,{"market_id":"known","venue":"sim"})
                        self.assertFalse(result.is_error,result.structured_content)
                        self.assertFalse(any("not archived" in x for x in result.structured_content["warnings"]))
                        refs.add(result.structured_content["evidence_ref"][7:])
                    self.assertEqual(len(refs),3)
                trace=(root/"wire").read_bytes()
                archive=root/"archive"/"sim-catalog-book.sqlite3"
                before=(archive.read_bytes(),archive.stat().st_mtime_ns,archive.stat().st_ino,
                        sorted(p.name for p in archive.parent.iterdir()))
                async with connected("local") as client:
                    tools={t.name:t for t in (await client.list_tools()).tools}
                    self.assertTrue(tools[LOCAL].annotations.read_only_hint)
                    variants = tools[LOCAL].output_schema["oneOf"]
                    self.assertEqual(len(variants), 2)
                    local, = (v for v in variants if v["properties"]["status"] == {"const": "partial"})
                    self.assertEqual(local["properties"]["data"]["properties"]["schema_id"],
                                     {"const": "sim-market-venue-book-local-v1"})
                    self.assertEqual(sum(v["properties"]["status"] == {"const": "error"} for v in variants), 1)
                    self.assertNotIn(LIVE,tools)
                    self.assertNotIn("sm_sim_order",tools)
                    self.assertTrue((await client.call_tool(LOCAL,{**query,"limit":11})).is_error)
                    r=await client.call_tool(LOCAL,{**query,"limit":1})
                    self.assertFalse(r.is_error,r.structured_content)
                    Draft202012Validator(tools[LOCAL].output_schema).validate(r.structured_content)
                    first=r.structured_content["data"]
                    next_page=(await client.call_tool(LOCAL,{**query,"local_after":first["local_after"]})).structured_content["data"]
                    rows=first["observations"]+next_page["observations"]
                    self.assertEqual({row["book"]["bids"][0]["price"] for row in rows},{"0.40","0.41"})
                    self.assertEqual(sorted(row["receipt_count"] for row in rows),[1,2])
                    self.assertEqual({p["receipt_sha256"] for row in rows for p in row["lineage"]},refs)
                    self.assertFalse(first["provider_coverage_attested"])
                self.assertEqual((root/"wire").read_bytes(),trace)
                self.assertEqual((archive.read_bytes(),archive.stat().st_mtime_ns,archive.stat().st_ino,
                                  sorted(p.name for p in archive.parent.iterdir())),before)
            anyio.run(run)

    def test_local_cli_with_missing_db_refuses_without_creating_files(self):
        import os
        import subprocess
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"private"
            folder.mkdir(mode=0o700)
            proc=subprocess.run([sys.executable,"-m","simmer_master.mcp_stdio",
                "--sim-market-book-dir",str(folder),"--build-sha","a"*40,
                "--evidence-dir",str(Path(work)/"ev")],
                env={"PYTHONPATH":os.environ["PYTHONPATH"],"PYTHONDONTWRITEBYTECODE":"1"},
                capture_output=True,timeout=10)
            self.assertEqual(proc.returncode,2,proc.stderr)
            self.assertIn(b"Could not open private market book archive",proc.stderr)
            self.assertEqual(list(folder.iterdir()),[])


    def test_existing_book_never_creates_evidence_directory_in_archive_only_cli(self):
        import os
        import subprocess
        from simmer_master.sim_catalog_book_archive import SimCatalogBookArchive
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"private"
            folder.mkdir(mode=0o700)
            evidence=Path(work)/"missing"/"ev"
            book=SimCatalogBookArchive(folder)
            before=(book.path.read_bytes(),book.path.stat().st_mtime_ns)
            proc=subprocess.run([sys.executable,"-m","simmer_master.mcp_stdio",
                "--sim-market-book-dir",str(folder),"--build-sha","a"*40,
                "--evidence-dir",str(evidence)],
                env={"PYTHONPATH":os.environ["PYTHONPATH"],"PYTHONDONTWRITEBYTECODE":"1"},
                capture_output=True,timeout=10)
            self.assertEqual(proc.returncode,2,proc.stderr)
            self.assertIn(b"Archive-only mode requires an existing private evidence directory",proc.stderr)
            self.assertFalse(evidence.parent.exists())
            self.assertEqual((book.path.read_bytes(),book.path.stat().st_mtime_ns),before)
