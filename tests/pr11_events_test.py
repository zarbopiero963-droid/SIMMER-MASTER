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

from simmer_master.events.local import EVENT_DISPATCH
from simmer_master.events.feed import EventFeed,EventRejected
from simmer_master.events.webhooks import accept_fixture
from simmer_master.provider_http import ProviderError

STAMP="2026-01-01T00:00:00Z"
KEY=b"offline-test-material-not-provider"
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


class LocalEventTools(unittest.TestCase):
    def test_mcp_stdio_lifecycle_replay_scope_and_no_relay(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)/"stream"
            folder.mkdir(mode=0o700)
            f=EventFeed(folder/"events.sqlite")
            deliver(f)
            config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
               "--event-feed-dir",str(folder)],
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
                            for n in ("sm_get_alerts","sm_get_webhooks","sm_post_webhooks"):
                                o=await client.call_tool(n,{})
                                self.assertTrue(o.is_error)
                                self.assertEqual(o.structured_content["error"]["code"],"POLICY_DENIED")
            anyio.run(go)
