"""MCP protocol exercise against a local providerless fixture; no network."""
from datetime import datetime, timedelta, timezone
import json
import unittest

from mcp.shared.memory import create_connected_server_and_client_session

from simmer_master.events.collector import Collector, Frame, Stream, Transport
from simmer_master.events.collector_stdio import TOOL, market_data_server
from simmer_master.multiprovider.core import Environment, MarketKey, Profile


class CollectorStdioTest(unittest.IsolatedAsyncioTestCase):
    async def test_protocol_exact_scope_and_stale_redaction(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        wall = [now]
        c = Collector(max_age=timedelta(seconds=1))
        key = Stream(MarketKey(Profile("fixture", Environment.FIXTURE), "x"), "book", Transport.WEBSOCKET)
        c.subscribe(key)
        c.ingest(Frame(key, 1, True, now, (("bid", "0.23000000001"),)), received_at=now)
        server = market_data_server(c, [key], clock=lambda: wall[0])
        args = dict(provider="fixture", environment="FIXTURE", market_id="x", feed="book", transport="websocket")
        async with create_connected_server_and_client_session(server) as client:
            self.assertEqual([x.name for x in (await client.list_tools()).tools], [TOOL])
            ok = await client.call_tool(TOOL, args)
            self.assertFalse(ok.isError)
            good = json.loads(ok.content[0].text)
            self.assertEqual(good["scope"], args)
            self.assertEqual(good["source_at"], now.isoformat())
            self.assertEqual(good["received_at"], now.isoformat())
            self.assertEqual(good["values"], {"bid": "0.23000000001"})
            wrong = await client.call_tool(TOOL, {**args, "environment": "LIVE"})
            self.assertTrue(wrong.isError)
            wall[0] += timedelta(seconds=1)
            stale = json.loads((await client.call_tool(TOOL, args)).content[0].text)
            self.assertEqual(stale["status"], "stale")
            self.assertIsNone(stale["values"])
