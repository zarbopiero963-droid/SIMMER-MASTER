from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.events.alerts import AlertReads,EVENT_DISPATCH
from simmer_master.events.feed import EventFeed,EventRejected
from simmer_master.events.webhooks import accept_fixture
from simmer_master.policy import require_read,PolicyViolation
from simmer_master.rest_reads import HttpResponse,ProviderError,SimmerRestReads,_provider_https

STAMP="2026-01-01T00:00:00Z"
KEY=b"offline-test-material-not-provider"
ALERT=dict(id="a",market_id="m",side="no",condition="crosses_below",
           threshold=0.25,created_at=STAMP,webhook_url="https://invalid.example/private")
WEBHOOK=dict(id="w",url="https://invalid.example/private",events=["trade.executed"],
             active=True,created_at=STAMP,secret="fixture-never-render")
BODY=b'{"delivery_id":"demo","kind":"price.movement","sent_at":600}'


def deliver(feed,body=BODY,now=604,sig=None):
    return accept_fixture(feed,key=KEY,body=body,now_epoch=now,
                          signature=sig if sig is not None else hmac.new(KEY,body,hashlib.sha256).hexdigest())


class PersistentFeed(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/"events.db"
        self.feed=EventFeed(self.db,capacity=4)

    def test_signature_freshness_strict_shape_conflict(self):
        for body,now,sig in ((BODY,901,None),(BODY,590,None),(BODY,602,"a"*64),
            (b'{"delivery_id":"demo","delivery_id":"dup","kind":"price.movement","sent_at":600}',604,None),
            (BODY.replace(b"600",b"true"),604,None),(BODY.replace(b"600",b"600.0"),604,None),
            (BODY.replace(b"}",b',"url":"https://invalid.example"}'),604,None)):
            with self.assertRaises(EventRejected):
                deliver(self.feed,body,now,sig)
        self.assertEqual(deliver(self.feed),(1,True))
        self.assertEqual(deliver(self.feed),(1,False))
        with self.assertRaises(EventRejected):
            deliver(self.feed,BODY.replace(b"price.movement",b"market.resolved"))
        record,=self.feed.replay()["records"]
        self.assertNotIn("demo",str(record))
        self.assertIn(hashlib.sha256(BODY).hexdigest(),str(record))

    def test_concurrent_replay_capacity_and_resume(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _: deliver(self.feed),range(20)))
        self.assertEqual(result.count((1,True)),1)
        self.assertEqual(result.count((1,False)),19)
        for i in range(2,5):
            self.assertEqual(deliver(self.feed,BODY.replace(b"demo",f"demo{i}".encode())),(i,True))
        with self.assertRaises(EventRejected):
            deliver(self.feed,BODY.replace(b"demo",b"fifth"))
        self.assertEqual(deliver(self.feed),(1,False))
        initial=self.feed.replay(limit=2)
        self.assertTrue(initial["page"]["truncated"])
        final=self.feed.replay(initial["page"]["next_cursor"],limit=2)
        self.assertEqual([r["record_id"] for r in final["records"]],["3","4"])
        self.assertFalse(final["page"]["truncated"])
        checkpoint=final["page"]["next_cursor"]
        self.assertEqual(self.feed.replay(checkpoint)["records"],[])
        second=EventFeed(self.db.with_name("second.db"))
        with self.assertRaises(ProviderError):
            second.replay(checkpoint)
        with self.assertRaises(ProviderError):
            self.feed.replay(checkpoint[:-1]+("0" if checkpoint[-1] != "0" else "1"))

    def test_r12_resume_detects_gap_before_checkpoint_after_reopen(self):
        for i in range(1,5):
            self.assertEqual(deliver(self.feed,BODY.replace(b"demo",f"demo{i}".encode())),(i,True))
        checkpoint=self.feed.replay(limit=2)["page"]["next_cursor"]
        with sqlite3.connect(self.db) as db:
            db.execute("DELETE FROM events WHERE seq=1")
        reopened=EventFeed(self.db,capacity=4)
        with self.assertRaises(ProviderError) as err:
            reopened.replay(checkpoint)
        self.assertEqual(err.exception.code,"UPSTREAM_UNAVAILABLE")

    def test_r12_same_offset_replacement_refused_and_legacy_restart_explicit(self):
        deliver(self.feed)
        checkpoint=self.feed.replay()["page"]["next_cursor"]
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE events SET digest=? WHERE seq=1",("a"*64,))
        with self.assertRaises(ProviderError) as err:
            EventFeed(self.db,capacity=4).replay(checkpoint)
        self.assertEqual(err.exception.code,"UPSTREAM_UNAVAILABLE")
        with self.assertRaises(ProviderError) as err:
            self.feed.replay(f"v1.{self.feed.stream}.1")
        self.assertEqual(err.exception.code,"VALIDATION_ERROR")
        self.assertEqual(self.feed.replay()["records"][0]["record_id"],"1")

    def test_process_exit_and_gap_refusal(self):
        child=("from pathlib import Path;import os,sys;"
               "from simmer_master.events.feed import EventFeed;"
               "f=EventFeed(Path(sys.argv[1]),capacity=4);"
               "f.append(source='project',event_ref='resume',kind='price.alert',digest='a'*64);os._exit(79)")
        r=subprocess.run([sys.executable,"-c",child,str(self.db)],capture_output=True,timeout=10)
        self.assertEqual(r.returncode,79,r.stderr)
        f=EventFeed(self.db,capacity=4)
        self.assertEqual(f.append(source="project",event_ref="resume",kind="price.alert",digest="a"*64),(1,False))
        self.assertEqual(deliver(f),(2,True))
        with sqlite3.connect(self.db) as db:
            db.execute("DELETE FROM events WHERE seq=1")
        with self.assertRaises(ProviderError):
            f.replay()


class AlertReadTests(unittest.TestCase):
    def setUp(self):
        self.payload={
            "/api/sdk/agents/me":{"agent_id":"fixture-agent","real_trading_enabled":False},
            "/api/sdk/alerts":{"alerts":[ALERT.copy()],"count":1},
            "/api/sdk/alerts/triggered":{"alerts":[dict(ALERT,triggered_at=STAMP)]},
            "/api/sdk/webhooks":{"webhooks":[WEBHOOK.copy()],"count":1},
        }
        self.calls=[]
        self.reads=AlertReads(SimmerRestReads(api_key="fixture-only",authorised_sim_agent_id="fixture-agent",
             events_enabled=True,transport=self.fake))

    def fake(self,method,url,headers,timeout):
        self.assertEqual(method,"GET")
        u=urlsplit(url)
        self.assertEqual(u.netloc,"api.simmer.markets")
        self.calls.append((u.path,u.query))
        row=self.payload[u.path]
        return row if isinstance(row,HttpResponse) else HttpResponse(
             200,{"content-type":"application/json"},json.dumps(row).encode())

    def test_exact_filters_currency_units_safe_payloads(self):
        alerts=self.reads.alerts()["payload"]["alerts"]
        triggered=self.reads.triggered(hours=168)
        hooks=self.reads.webhooks()["payload"]["webhooks"]
        self.assertEqual(alerts[0]["threshold"],0.25)
        self.assertIn("price_ratio",str(triggered))
        self.assertEqual(hooks[0]["events"],["trade.executed"])
        for attr in ("url","secret","invalid.example","never-render"):
            self.assertNotIn(attr,str((alerts,triggered,hooks)))
        self.assertEqual(self.calls[1::2],[("/api/sdk/alerts","include_triggered=false"),
            ("/api/sdk/alerts/triggered","hours=168"),("/api/sdk/webhooks","")])

    def test_rate_limit_identity_and_malformed_data(self):
        self.payload["/api/sdk/alerts"]["alerts"].append(ALERT.copy())
        self.payload["/api/sdk/alerts"]["count"]=2
        with self.assertRaises(ProviderError) as err:
            self.reads.alerts()
        self.assertEqual(err.exception.code,"BLOCKED_PROVIDER_CONTRACT")
        self.payload["/api/sdk/alerts"]=HttpResponse(429,{"retry-after":"3"},b"")
        with self.assertRaises(ProviderError) as err:
            self.reads.alerts()
        self.assertEqual((err.exception.code,err.exception.retry_after_ms),("RATE_LIMITED",3000))
        self.payload["/api/sdk/agents/me"]["real_trading_enabled"]=True
        with self.assertRaises(ProviderError) as err:
            self.reads.webhooks()
        self.assertEqual(err.exception.code,"SCOPE_DENIED")
        self.assertEqual(self.calls[-1][0],"/api/sdk/agents/me")

    def test_raw_query_methods_and_paths_are_not_relays(self):
        for method,path,q in (("POST","/api/sdk/webhooks",{}),("DELETE","/api/sdk/alerts/x",{}),
              ("GET","/api/sdk/webhooks/test",{}),("GET","/api/sdk/webhooks",{"url":"anything"}),
              ("GET","/api/sdk/alerts",{"include_triggered":"always"}),
              ("GET","/api/sdk/alerts/triggered",{"hours":"169"})):
            with self.assertRaises(PolicyViolation):
                require_read(method,path,q,events=True)
        for query in ("hours=1&hours=2","hours=0","url=anything"):
            with self.assertRaises(PolicyViolation):
                _provider_https("GET","https://api.simmer.markets/api/sdk/alerts/triggered?"+query,{},3,events=True)

    @unittest.skipUnless(os.environ.get("SIMMER_SDK_RUNTIME_TEST")=="1","requires pinned SDK")
    def test_installed_sdk_read_methods_match_exact_fixture_routes(self):
        from socket import socket
        from unittest.mock import patch
        from simmer_master.adapters.sdk_read import _installed_client
        upstream=_installed_client(Path(os.environ["SIMMER_SDK_SDIST"]))
        routes=[]
        def guard(_client,method,path,**options):
            self.assertEqual(method,"GET")
            self.assertIn(path,{"/api/sdk/alerts","/api/sdk/alerts/triggered","/api/sdk/webhooks"})
            routes.append((path,options.get("params")))
            return self.payload[path]
        with patch.object(socket,"connect",side_effect=AssertionError("network denied")), \
             patch.object(upstream,"_request",guard), \
             patch.object(upstream,"_process_risk_alerts",side_effect=AssertionError("risk side effect")), \
             patch.object(upstream,"_verify_skill_integrity",return_value=None):
            sdk=upstream.readonly(api_key="fixture-only",venue="sim",_ignore_env_wallets=True,process_risk_alerts=False)
            try:
                self.assertEqual(sdk.get_alerts()[0]["id"],self.reads.alerts()["payload"]["alerts"][0]["id"])
                self.assertEqual(sdk.get_triggered_alerts(hours=42)[0]["id"],self.reads.triggered(42)["records"][0]["record_id"])
                self.assertEqual(sdk.list_webhooks()[0]["id"],self.reads.webhooks()["payload"]["webhooks"][0]["id"])
            finally:
                sdk._session.close()
        self.assertEqual(routes,[("/api/sdk/alerts",{"include_triggered":False}),
            ("/api/sdk/alerts/triggered",{"hours":42}),("/api/sdk/webhooks",None)])

    def test_mcp_stdio_lifecycle_replay_scope_and_no_relay(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"stream"
            folder.mkdir(mode=0o700)
            f=EventFeed(folder/"events.sqlite")
            deliver(f)
            config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
               "--evidence-dir",str(Path(work)/"ev"),"--build-sha","a"*40,"--event-feed-dir",str(folder)],
               env={**{k:v for k,v in os.environ.items() if k in {"PATH","PYTHONPATH"}},
                    "SIMMER_MASTER_ENABLE_EVENTS":"1"})
            async def go():
                with anyio.fail_after(10):
                    async with stdio_client(config) as (read,write):
                        async with ClientSession(read,write) as client:
                            await client.initialize()
                            names={t.name for t in (await client.list_tools()).tools}
                            self.assertLessEqual(set(EVENT_DISPATCH),names)
                            fixture=await client.call_tool("sm_webhook_lifecycle",{"fixture_ref":"pr11-signed-v1"})
                            self.assertFalse(fixture.is_error)
                            self.assertEqual(fixture.structured_content["provenance"],"fixture")
                            f0=await client.call_tool("sm_events_replay",{})
                            self.assertFalse(f0.is_error)
                            self.assertEqual(f0.structured_content["provenance"],"derived")
                            self.assertEqual(len(f0.structured_content["data"]["records"]),1)
                            for n,lane in EVENT_DISPATCH.items():
                                if lane in {"lifecycle","replay"}: continue
                                a={"review_ref":"fixture"} if lane=="review" else {"feed_id":"unverified"} if lane=="no_ws" else {}
                                o=await client.call_tool(n,a)
                                self.assertTrue(o.is_error)
                                self.assertEqual(o.structured_content["error"]["code"],
                                   "POLICY_DENIED" if lane=="review" else "BLOCKED_PROVIDER_CONTRACT" if lane=="no_ws"
                                   else "BLOCKED_AUTHORIZATION")
            anyio.run(go)
