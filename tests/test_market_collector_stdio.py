"""MCP protocol exercise against a local providerless fixture; no network."""
from datetime import datetime, timedelta, timezone
import json
import unittest

from mcp_wire_clients import create_connected_server_and_client_session

from simmer_master.events.collector import Collector, Frame, Stream, Transport
from simmer_master.events.collector_stdio import TOOL, market_data_server
from simmer_master.multiprovider.core import Environment, MarketKey, Profile


class CollectorStdioTest(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_exact_scope_and_stale_redaction(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        wall = [now]
        c = Collector(max_age=timedelta(seconds=1))
        key = Stream(MarketKey(Profile("fixture", Environment.FIXTURE), "x"), "book", Transport.WEBSOCKET)
        generation = c.subscribe(key)
        c.ingest(Frame(key, 1, True, now, (("bid:0.23000000001", "18"),)), generation=generation, received_at=now)
        server = market_data_server(c, [key], clock=lambda: wall[0])
        args = dict(provider="fixture", environment="FIXTURE", market_id="x", feed="book", transport="websocket")
        async with create_connected_server_and_client_session(server) as client:
            self.assertEqual([x.name for x in (await client.list_tools()).tools], [TOOL])
            ok = await client.call_tool(TOOL, args)
            self.assertFalse(ok.is_error)
            good = json.loads(ok.content[0].text)
            self.assertEqual(good["scope"], args)
            self.assertEqual(good["source_at"], now.isoformat())
            self.assertEqual(good["received_at"], now.isoformat())
            self.assertEqual(good["values"], {"bid:0.23000000001": "18"})
            wrong = await client.call_tool(TOOL, {**args, "environment": "LIVE"})
            self.assertTrue(wrong.is_error)
            wall[0] += timedelta(seconds=1)
            stale = json.loads((await client.call_tool(TOOL, args)).content[0].text)
            self.assertEqual(stale["status"], "stale")
            self.assertIsNone(stale["values"])
            self.assertIsNone(stale["field_source_at"])
            self.assertNotIn("0.23000000001", json.dumps(stale))
            self.assertEqual(stale["oldest_source_at"], now.isoformat())
            self.assertEqual(good["field_source_at"], {"bid:0.23000000001": now.isoformat()})
            wall[0] = now
            rewind = json.loads((await client.call_tool(TOOL, args)).content[0].text)
            self.assertEqual(rewind["status"], "clock_error")
            self.assertIsNone(rewind["values"])
            wall[0] += timedelta(seconds=2)
            still_closed = json.loads((await client.call_tool(TOOL, args)).content[0].text)
            self.assertEqual(still_closed["status"], "clock_error")
            c.ingest(Frame(key, 2, True, wall[0], (("bid", "0.3"),)),
                     generation=generation, received_at=wall[0])
            recovery = json.loads((await client.call_tool(TOOL, args)).content[0].text)
            self.assertEqual(recovery["status"], "fresh")
            self.assertEqual(recovery["values"], {"bid": "0.3"})

    async def test_protocol_recovery_exposes_no_pre_restart_data(self):
        from tempfile import TemporaryDirectory
        from simmer_master.events.collector_recovery import open_collector

        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        max_age = timedelta(seconds=5)
        key = Stream(MarketKey(Profile("fixture", Environment.FIXTURE), "x"), "book", Transport.WEBSOCKET)
        args = dict(provider="fixture", environment="FIXTURE", market_id="x", feed="book", transport="websocket")
        with TemporaryDirectory() as path:
            with open_collector(path, max_age=max_age, initialize=True) as c:
                generation = c.subscribe(key)
                c.ingest(Frame(key, 1, True, now, (("bid", "old"),)),
                         generation=generation, received_at=now)
                c.ingest(Frame(key, 3, False, now, (("bid", "gap"),)),
                         generation=generation, received_at=now)
            with open_collector(path, max_age=max_age) as reopened:
                generation = reopened.subscribe(key)
                server = market_data_server(reopened, [key], clock=lambda: now)
                async with create_connected_server_and_client_session(server) as client:
                    self.assertEqual([x.name for x in (await client.list_tools()).tools], [TOOL])
                    cold = json.loads((await client.call_tool(TOOL, args)).content[0].text)
                    self.assertEqual(cold["status"], "awaiting_recovery_snapshot")
                    self.assertEqual(cold["continuity"], "gap_observed")
                    self.assertIsNone(cold["values"])
                    self.assertIsNone(cold["field_source_at"])
                    reopened.ingest(Frame(key, 4, True, now, (("bid", "new"),)),
                                    generation=generation, received_at=now)
                    recovered = json.loads((await client.call_tool(TOOL, args)).content[0].text)
                    self.assertEqual(recovered["status"], "fresh")
                    self.assertEqual(recovered["values"], {"bid": "new"})
                    self.assertEqual(recovered["continuity"], "gap_observed")
                    reopened._db.execute("CREATE TRIGGER broken_mcp BEFORE UPDATE ON fences "
                                         "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
                    failed = await client.call_tool(TOOL, args)
                    self.assertTrue(failed.is_error)
                    self.assertNotIn('"bid": "new"', failed.content[0].text)
