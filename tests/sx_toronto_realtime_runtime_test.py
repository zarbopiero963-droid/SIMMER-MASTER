import asyncio
from contextlib import asynccontextmanager
import json
import ssl
import threading
import unittest
from unittest.mock import patch

from simmer_master.multiprovider import sx_toronto_realtime_runtime as rt
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO

M = "0x" + "a" * 64
N = "0x" + "b" * 64
SECRET = "dummy.toronto.token"
AT = 1_798_000_000_000


def book(market=M, version="002", level="5", event="L123"):
    return {"marketHash": market, "eventId": event, "version": version,
            "outcomeOne": [] if level is None else [{"percentageOdds": "1", "size": level, "newestOrderCreatedAtMs": AT}],
            "outcomeTwo": []}


def pub(offset, market=M, version="003", *, level="7", event="L123", stamp=AT):
    return {"offset": offset, "data": book(market, version, level, event),
            "tags": {"publishedAt": str(stamp)}}


def push(publication, channel=M):
    return {"push": {"channel": f"orderbook_v3:{channel}", "pub": publication}}


def ack(ident=2, offset=10, *, epoch="E", **fields):
    return {"id": ident, "subscribe": {"epoch": epoch, "offset": offset,
                                       "recoverable": True, **fields}}


class Socket:
    def __init__(self):
        self.incoming, self.sent = asyncio.Queue(), asyncio.Queue()
        self.closing, self.allow_close = asyncio.Event(), asyncio.Event()
        self.allow_close.set()

    @asynccontextmanager
    async def open(self):
        try:
            yield self
        finally:
            self.closing.set()
            await self.allow_close.wait()

    async def send(self, raw):
        await self.sent.put(json.loads(raw))

    async def recv(self):
        item = await self.incoming.get()
        if isinstance(item, Exception):
            raise item
        return item

    async def reply(self, *messages):
        await self.incoming.put("\n".join(map(json.dumps, messages)))

    async def sent_next(self):
        return await asyncio.wait_for(self.sent.get(), 1)


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.socket = Socket()
        self.seeds = {M: book(), N: book(N, event="L456")}
        self.mono = 100
        self.feed = rt.Feed({M: "L123", N: "L456"}, seed=self.seeds.__getitem__,
                            token=lambda: SECRET, socket=self.open, freshness_ms=1000,
                            now=lambda: self.mono, wall=lambda: AT)
        self.tasks = []

    async def asyncTearDown(self):
        self.socket.allow_close.set()
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    @asynccontextmanager
    async def open(self):
        async with self.socket.open() as sock:
            yield sock

    async def wait_count(self, key, value):
        async with asyncio.timeout(1):
            while self.feed.metrics[key] < value:
                await asyncio.sleep(.001)

    async def connect(self, *, offsets=(10, 4), recovered=None):
        task = asyncio.create_task(self.feed.session())
        self.tasks.append(task)
        self.assertEqual(await self.socket.sent_next(), {"id": 1, "connect": {"token": SECRET}})
        self.assertEqual(self.feed.view(M), ("UNAVAILABLE", None))
        await self.socket.reply({"id": 1, "connect": {"client": "client", "ping": 25, "pong": True}})
        commands = [await self.socket.sent_next(), await self.socket.sent_next()]
        for cmd, market, intro in zip(commands, (M, N), (2, 3)):
            self.assertEqual(cmd["id"], intro)
            self.assertEqual(cmd["subscribe"]["channel"], f"orderbook_v3:{market}")
            self.assertTrue(cmd["subscribe"]["recoverable"])
        keys = {} if recovered is None else recovered
        await self.socket.reply(ack(offset=offsets[0], **keys), ack(3, offset=offsets[1]))
        return task, commands

    async def test_rest_missing_event_requires_independent_binding(self):
        raw=book();raw.pop("eventId")
        # Trusted production callback delivers the verified scope separately;
        # the raw snapshot remains untouched. WS event scope remains strict.
        self.feed.seed=lambda market: (rt.VerifiedRestSeed(M,"L123",raw)
                     if market==M else self.seeds[N])
        task,_=await self.connect()
        await self.wait_count("rest_seed",2)
        self.assertEqual(self.feed.view(M)[0],"REST_SEED")
        self.assertNotIn("eventId",raw)
        invalid=pub(11);invalid["data"].pop("eventId")
        await self.socket.reply(push(invalid))
        with self.assertRaises(rt.FeedError):
            await task
        self.assertIsNone(self.feed.view(M)[1])

    async def test_unbound_missing_event_seed_is_denied(self):
        self.seeds[M].pop("eventId")
        task,_=await self.connect()
        with self.assertRaises(rt.FeedDenied):
            await asyncio.wait_for(task, 1)
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.metrics["rest_seed"],0)

    async def test_terminal_seed_denial_latched_during_multiline_ack_and_pong(self):
        for failure in ("none","pong","close"):
            with self.subTest(failure=failure):
                class SlowPongSocket(Socket):
                    def __init__(self):
                        super().__init__()
                        self.pong_entered,self.pong_release=asyncio.Event(),asyncio.Event()
                        self.opens=0
                    @asynccontextmanager
                    async def open(self):
                        self.opens+=1
                        try:
                            async with super().open() as sock:
                                yield sock
                        finally:
                            if failure=="close": raise OSError("fixture close failure")
                    async def send(self, raw):
                        if json.loads(raw)=={}:
                            self.pong_entered.set()
                            await self.pong_release.wait()
                            if failure=="pong": raise OSError("fixture pong failure")
                        await super().send(raw)
                sock=SlowPongSocket()
                def denied(_):
                    raise rt.FeedDenied("MARKET_EVENT_BINDING_UNVERIFIED")
                feed=rt.Feed({M:"L123"},seed=denied,token=lambda:SECRET,socket=sock.open)
                reports=[]
                task=asyncio.create_task(feed.run(lambda *x:reports.append(x)))
                try:
                    self.assertEqual((await sock.sent_next())["id"],1)
                    await sock.reply({"id":1,"connect":{"client":"client","ping":25,"pong":True}})
                    self.assertEqual((await sock.sent_next())["id"],2)
                    # ACK and ping are read together. Seed fails while pong is
                    # suspended; a following push must never be processed.
                    await sock.reply(ack(),{},push(pub(11)))
                    await asyncio.wait_for(sock.pong_entered.wait(),1)
                    async with asyncio.timeout(1):
                        while feed.metrics["seed_denied"]!=1:
                            await asyncio.sleep(.001)
                    self.assertIsNone(feed.view(M)[1])
                    sock.pong_release.set()
                    self.assertEqual(await asyncio.wait_for(task,1),2)
                    self.assertEqual(sock.opens,1)
                    self.assertEqual([x[0] for x in reports],["DENIED"])
                    self.assertEqual(feed.metrics["stream_publications"],0)
                    self.assertIsNone(feed.view(M)[1])
                finally:
                    sock.pong_release.set()
                    if not task.done():
                        task.cancel()
                    await asyncio.gather(task,return_exceptions=True)

    async def test_multiplex_seed_full_replace_no_quote_in_ack_and_age(self):
        task, commands = await self.connect()
        self.assertNotIn("recover", commands[0]["subscribe"])
        await self.wait_count("rest_seed", 2)
        self.assertEqual(self.feed.view(M)[0], "REST_SEED")
        self.assertEqual(self.feed.metrics["stream_updates"], 0)
        await self.socket.reply({}, push(pub(11, level=None, stamp=AT-400)))
        self.assertEqual(await self.socket.sent_next(), {})
        await self.wait_count("stream_updates", 1)
        self.assertEqual(self.feed.view(M)[1].sides, ((), ()))
        self.assertEqual(self.feed.view(N)[1].version, "002")
        self.mono = 700
        self.assertEqual(self.feed.view(M), ("STALE", None))
        self.assertEqual(self.feed.view(N)[0], "REST_SEED")
        self.assertFalse(task.done())

    async def test_reconnect_resume_no_publication_then_real_replay_and_gap(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        self.socket.allow_close.clear()
        await self.socket.incoming.put(OSError("fixture stopped"))
        await asyncio.wait_for(self.socket.closing.wait(), 1)
        self.assertIsNone(self.feed.view(M)[1])
        self.socket.allow_close.set()
        with self.assertRaises(OSError):
            await task
        self.socket = Socket()
        task, cmds = await self.connect(recovered={"recovered": True, "was_recovering": True})
        self.assertEqual(cmds[0]["subscribe"]["offset"], 10)
        await self.wait_count("rest_seed", 4)
        self.assertEqual(self.feed.metrics["transport_recovered"], 1)
        self.assertEqual(self.feed.metrics["replayed_publications"], 0)
        self.assertEqual(self.feed.metrics["stream_updates"], 0)
        await self.socket.incoming.put(OSError())
        with self.assertRaises(OSError):
            await task
        self.socket = Socket()
        self.seeds[M] = book(version="003", level="7")
        task, _ = await self.connect(offsets=(11, 4), recovered={
            "recovered": True, "was_recovering": True, "publications": [pub(11)]})
        await self.wait_count("rest_seed", 6)
        self.assertEqual(self.feed.metrics["replayed_publications"], 1)
        self.assertEqual(self.feed.view(M)[1].version, "003")
        await self.socket.reply(push(pub(13, version="004")))
        with self.assertRaisesRegex(rt.FeedError, "BOOK_CURSOR_GAP"):
            await task
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.slots[M].cursor, ("E", 11))

    async def test_recovery_miss_requires_fresh_rest_seed_and_reset_cursor(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.incoming.put(OSError())
        with self.assertRaises(OSError):
            await task
        self.socket = Socket()
        self.seeds[M] = book(version="004")
        task, _ = await self.connect(offsets=(32, 4), recovered={"recovered": False})
        self.assertIsNone(self.feed.view(M)[1])
        await self.wait_count("rest_seed", 4)
        self.assertEqual(self.feed.metrics["transport_recovery_missed"], 2)
        self.assertEqual(self.feed.slots[M].cursor, ("E", 32))
        self.assertEqual(self.feed.view(M)[1].version, "004")
        await self.socket.reply(push(pub(33, version="005")))
        await self.wait_count("stream_updates", 1)
        self.assertEqual(self.feed.view(M)[1].version, "005")

    async def test_older_rest_seed_cannot_mask_newer_valid_live_book(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.reply(push(pub(11, version="010")))
        await self.wait_count("stream_updates", 1)
        await self.socket.incoming.put(OSError())
        with self.assertRaises(OSError):
            await task
        self.socket = Socket()
        _, _ = await self.connect(offsets=(11, 4), recovered={"recovered": True})
        await self.wait_count("seed_older_than_fence", 1)
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.metrics["stream_updates"], 1)
        await self.socket.reply(push(pub(12, version="011", stamp=AT-2000)))
        await self.wait_count("stale_publications", 1)
        self.assertIsNone(self.feed.view(M)[1])
        await self.socket.reply(push(pub(13, version="012")))
        await self.wait_count("stream_updates", 2)
        self.assertEqual(self.feed.view(M)[1].version, "012")
        self.assertEqual(self.feed.metrics["stream_baseline"], 1)

    async def test_expired_seed_allows_only_a_fresh_newer_live_baseline(self):
        ready, release = threading.Event(), threading.Event()

        def slow_seed(market):
            if market == M:
                ready.set()
                release.wait(2)
            return self.seeds[market]

        self.feed.seed = slow_seed
        try:
            await self.connect()
            self.assertTrue(await asyncio.to_thread(ready.wait, 1))
            self.mono += 1500
            release.set()
            await self.wait_count("stale_seed", 1)
            self.assertIsNone(self.feed.view(M)[1])
            await self.socket.reply(push(pub(11, version="001")))
            await asyncio.sleep(.01)
            self.assertIsNone(self.feed.view(M)[1])
            self.assertEqual(self.feed.metrics["stream_updates"], 0)
            await self.socket.reply(push(pub(12, version="003")))
            await self.wait_count("stream_updates", 1)
            self.assertEqual(self.feed.view(M)[1].version, "003")
            self.assertEqual(self.feed.metrics["stream_baseline"], 1)
        finally:
            release.set()

    async def test_terminal_and_transient_application_disconnect_advice(self):
        for code, error in ((3503, rt.FeedDenied), (3010, rt.FeedError)):
            with self.subTest(code=code):
                self.socket = Socket()
                task, _ = await self.connect()
                await self.socket.reply({"push": {"disconnect": {"code": code}}})
                with self.assertRaises(error) as outcome:
                    await asyncio.wait_for(task, .5)
                self.assertIs(type(outcome.exception), error)
                self.assertIsNone(self.feed.view(M)[1])

    async def test_terminal_unsubscribe_halts_without_replaying(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.reply(
            {"push": {"channel": f"orderbook_v3:{M}",
                      "unsubscribe": {"code": 2000, "reason": "PRIVATE"}}},
            push(pub(11)))
        with self.assertRaisesRegex(rt.FeedDenied, "FEED_UNSUBSCRIBE_DENIED"):
            await asyncio.wait_for(task, .5)
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.metrics["stream_updates"], 0)

    async def test_temporary_server_invalidation_drops_only_affected_cursor(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.reply(
            {"push": {"channel": f"orderbook_v3:{M}", "unsubscribe": {"code": 2502}}})
        with self.assertRaisesRegex(rt.FeedError, "FEED_SUBSCRIPTION_RETRY"):
            await asyncio.wait_for(task, .5)
        self.assertIsNone(self.feed.slots[M].cursor)
        self.assertEqual(self.feed.slots[N].cursor, ("E", 4))
        self.assertIsNone(self.feed.view(N)[1])
        self.socket = Socket()
        _, commands = await self.connect()
        self.assertNotIn("recover", commands[0]["subscribe"])
        self.assertTrue(commands[1]["subscribe"]["recover"])

    async def test_wrong_book_scope_fails_closed(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.reply(push(pub(11, event="L456")))
        with self.assertRaises(rt.FeedError):
            await task
        self.assertIsNone(self.feed.view(M)[1])
        self.assertIsNone(self.feed.view(N)[1])

    async def test_duplicate_and_stale_publication_cannot_refresh_an_old_book(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.reply(push(pub(11, stamp=AT-500)), push(pub(11, stamp=AT)))
        await self.wait_count("cursor_duplicate", 1)
        self.mono = 600
        self.assertIsNone(self.feed.view(M)[1])
        await self.socket.reply(push(pub(12, version="004", stamp=AT-2000)))
        await self.wait_count("stale_publications", 1)
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.slots[M].fence.version, "004")
        self.assertFalse(task.done())

    async def test_replay_claim_without_sufficient_publications_fails_closed(self):
        task, _ = await self.connect()
        await self.wait_count("rest_seed", 2)
        await self.socket.incoming.put(OSError())
        with self.assertRaises(OSError):
            await task
        self.socket = Socket()
        task, _ = await self.connect(offsets=(12, 4), recovered={
            "recovered": True, "publications": [pub(11)]})
        with self.assertRaisesRegex(rt.FeedError, "INCOMPLETE_RECOVERY_RANGE"):
            await asyncio.wait_for(task, .5)
        self.assertIsNone(self.feed.view(M)[1])
        self.assertEqual(self.feed.metrics["transport_recovered_declared"], 1)
        self.assertEqual(self.feed.metrics["transport_recovered"], 0)

    async def test_old_seed_cannot_publish_after_socket_loss(self):
        release = threading.Event()
        started, returned = threading.Event(), threading.Event()

        def seed(market):
            started.set()
            release.wait(2)
            returned.set()
            return self.seeds[market]

        self.feed.seed = seed
        try:
            task, _ = await self.connect()
            self.assertTrue(await asyncio.to_thread(started.wait, 1))
            self.socket.allow_close.clear()
            await self.socket.incoming.put(OSError())
            await asyncio.wait_for(self.socket.closing.wait(), 1)
            release.set()
            self.assertTrue(await asyncio.to_thread(returned.wait, 1))
            await asyncio.sleep(.01)
            self.assertIsNone(self.feed.view(M)[1])
            self.assertEqual(self.feed.metrics["rest_seed"], 0)
            self.socket.allow_close.set()
            with self.assertRaises(OSError):
                await task
            self.socket = Socket()
            await self.connect()
            await self.wait_count("rest_seed", 2)
            self.assertEqual(self.feed.metrics["rest_seed"], 2)
        finally:
            release.set()

    async def test_connect_policy_denied_never_sends_subscription(self):
        task = asyncio.create_task(self.feed.session())
        self.tasks.append(task)
        await self.socket.sent_next()
        await self.socket.reply({"id": 1, "connect": {"client": "client", "subs": {"unexpected": {}}}})
        with self.assertRaises(rt.FeedDenied):
            await task
        self.assertTrue(self.socket.sent.empty())
        self.assertIsNone(self.feed.view(M)[1])


class BoundaryTests(unittest.TestCase):
    def test_exact_secure_transport_and_no_redirects(self):
        try:
            from websockets.datastructures import Headers
            from websockets.exceptions import InvalidStatus
            from websockets.http11 import Response
        except ImportError:
            self.skipTest("Toronto realtime optional dependency")
        connection = rt._open_socket()
        self.assertEqual(connection.uri, "wss://realtime.toronto.sx.bet/connection/websocket")
        self.assertIs(connection.proxy, None)
        self.assertTrue(connection.connection_kwargs["ssl"].check_hostname)
        self.assertEqual(connection.connection_kwargs["ssl"].verify_mode, ssl.CERT_REQUIRED)
        for loc in ("wss://host.invalid/elsewhere", "/elsewhere", "ws://host.invalid"):
            redirect = InvalidStatus(Response(307, "Redirect", Headers(Location=loc)))
            self.assertIs(connection.process_redirect(redirect), redirect)
        self.assertFalse(connection.logger.isEnabledFor(50))

    def test_route_and_binding_use_only_approved_exact_read_paths(self):
        class Config:
            key = "PRIVATE-NOT-TOKEN"
        account = Account(TORONTO, "account", "account", "USDC")
        seen = []

        def fixture(url, key):
            seen.append((url, key))
            return 200, json.dumps({"token": SECRET}).encode()

        calls = []
        raw_book = book()
        raw_book.pop("eventId")
        def public(url, query):
            calls.append(url)
            self.assertEqual(url, ORIGIN + "/markets/find")
            self.assertEqual(dict(query), {"marketHashes": M})
            return 200, json.dumps({"status":"success","data":[
                {"marketHash":M,"sportXeventId":"L123"}]}).encode()

        def reads(url, query):
            calls.append(url)
            self.assertEqual(url, ORIGIN + "/orderbook-v3/snapshot/market")
            self.assertEqual(dict(query), {"marketHash": M, "showTakerPerspective": "false"})
            return 200, json.dumps({"status": "success", "data": raw_book}).encode()

        with patch.object(rt, "_binding", return_value=dict(profile=TORONTO, account=account,
                    public_transport=public, scoped_transport=reads, scopes={"MARKET_DATA_READ"})):
            token, seed = rt._startup(Config(), fixture, {M:"L123"})
        self.assertEqual(token(), SECRET)
        self.assertEqual(seen, [(ORIGIN + "/user/realtime-token-v3/api-key", Config.key)])
        self.assertEqual(seed(M), rt.VerifiedRestSeed(M,"L123",raw_book))
        self.assertNotIn("eventId", raw_book)
        self.assertEqual(calls, [ORIGIN+"/markets/find",ORIGIN+"/orderbook-v3/snapshot/market"])
        # The catalog binding is renewed for every seed, not cached forever.
        self.assertEqual(seed(M).payload, raw_book)
        self.assertEqual(calls, [ORIGIN+"/markets/find",ORIGIN+"/orderbook-v3/snapshot/market"]*2)
        with self.assertRaises(rt.FeedDenied):
            seed(N)
        self.assertEqual(len(calls),4)
        for books in ([f"{M}=L123", f"{M}=L456"], ["any=L1"], [f"{M}=bad/value"], []):
            with self.assertRaises(ValueError):
                rt.routes(books)

    def test_seed_binding_rejects_missing_wrong_conflicting_or_ambiguous_catalog(self):
        class Config: key="synthetic-key"
        account=Account(TORONTO,"account","account","USDC")
        valid={"marketHash":M,"sportXeventId":"L123"}
        for rows in ([],[{"sportXeventId":"L123"}],[{"marketHash":"malformed","sportXeventId":"L123"}],
                     [{"marketHash":M}],[valid|{"sportXEventId":"L456"}],
                     [valid|{"sportXeventId":"L456"}],[valid|{"marketHash":N}],
                     [valid,valid],[valid,valid|{"marketHash":N}]):
            with self.subTest(rows=rows):
                reads=[]
                def public(url,query):
                    return 200,json.dumps({"status":"success","data":rows}).encode()
                def scoped(url,query):
                    reads.append(url)
                    return 200,json.dumps({"status":"success","data":book()}).encode()
                with patch.object(rt,"_binding",return_value=dict(profile=TORONTO,account=account,
                        public_transport=public,scoped_transport=scoped,scopes={"MARKET_DATA_READ"})):
                    _,seed=rt._startup(Config(),lambda *_:None,{M:"L123"})
                with self.assertRaisesRegex(rt.FeedDenied,"MARKET_EVENT_BINDING_UNVERIFIED"):
                    seed(M)
                self.assertEqual(reads,[])

    def test_catalog_binding_retries_only_transient_provider_responses(self):
        class Config: key="synthetic-key"
        account=Account(TORONTO,"account","account","USDC")
        for status in (400,401,403,404,429,503,500):
            def public(url,query):
                return status,b""
            with patch.object(rt,"_binding",return_value=dict(profile=TORONTO,account=account,
                    public_transport=public,scoped_transport=lambda *_:self.fail("book must not be read"),
                    scopes={"MARKET_DATA_READ"})):
                _,seed=rt._startup(Config(),lambda *_:None,{M:"L123"})
            with self.subTest(status=status):
                if status in (429,503,500):
                    with self.assertRaises(rt.ReadError) as err:
                        seed(M)
                    self.assertEqual(err.exception.http_status,status)
                else:
                    with self.assertRaises(rt.FeedDenied):
                        seed(M)

    def test_verified_catalog_does_not_override_explicit_rest_event_mismatch(self):
        class Config: key="synthetic-key"
        account=Account(TORONTO,"account","account","USDC")
        for value in (None,"L456"):
            def public(url,query):
                return 200,json.dumps({"status":"success","data":[
                    {"marketHash":M,"sportXeventId":"L123"}]}).encode()
            def scoped(url,query):
                return 200,json.dumps({"status":"success","data":book()|{"eventId":value}}).encode()
            with patch.object(rt,"_binding",return_value=dict(profile=TORONTO,account=account,
                    public_transport=public,scoped_transport=scoped,scopes={"MARKET_DATA_READ"})):
                _,seed=rt._startup(Config(),lambda *_:None,{M:"L123"})
            with self.assertRaisesRegex(rt.FeedDenied,"REST_BOOK_SCOPE_UNVERIFIED"):
                seed(M)

    def test_ephemeral_token_requested_only_after_verified_socket(self):
        calls = []
        @asynccontextmanager
        async def socket():
            raise OSError("handshake refused")
            yield  # pragma: no cover

        feed = rt.Feed({M: "L123"}, token=lambda: calls.append("requested"), seed=None, socket=socket)
        with self.assertRaises(OSError):
            asyncio.run(feed.session())
        self.assertEqual(calls, [])


class LocalRedirectTest(unittest.IsolatedAsyncioTestCase):
    async def test_pinned_adapter_rejects_real_308_without_following_location(self):
        try:
            from websockets.exceptions import InvalidStatus
        except ImportError:
            self.skipTest("Toronto realtime optional dependency")
        paths = []

        async def handler(reader, writer):
            try:
                request = await reader.readuntil(b"\r\n\r\n")
                paths.append(request.split(b"\r\n", 1)[0])
                writer.write(b"HTTP/1.1 308 Permanent Redirect\r\nLocation: /wrong\r\n"
                             b"Content-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(handler, "127.0.0.1", 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            # Test only the redirect hook via a synthetic loopback WS handshake.
            # Production WSS URL and TLS are tested separately and never configurable.
            factory = type(rt._open_socket())
            with self.assertRaises(InvalidStatus):
                async with factory(f"ws://127.0.0.1:{port}/original", proxy=None,
                                   open_timeout=1):
                    self.fail("Unexpected handshake success")
        self.assertEqual(paths, [b"GET /original HTTP/1.1"])


class RevocationTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_wire_close_codes_do_not_reconnect_or_log_reason(self):
        try:
            from websockets.asyncio.server import serve
        except ImportError:
            self.skipTest("Toronto realtime optional dependency")
        for code in (1008, 3500, 3999, 4500, 4999):
            accepted = []
            observations = []

            async def close_with_advice(ws):
                accepted.append(json.loads(await ws.recv()))
                await ws.close(code, "PRIVATE-provider-reason")

            async with serve(close_with_advice, "127.0.0.1", 0) as listener:
                port = listener.sockets[0].getsockname()[1]
                factory = type(rt._open_socket())
                with patch.object(rt, "_open_socket",
                                  lambda: factory(f"ws://127.0.0.1:{port}/fixture", proxy=None)):
                    feed = rt.Feed({M: "L123"}, token=lambda: SECRET, seed=None,
                                   socket=rt._production_socket)
                    status = await asyncio.wait_for(feed.run(
                        lambda *event: observations.append(event)), .5)
            self.assertEqual(status, 2, code)
            self.assertEqual(len(accepted), 1)
            self.assertEqual(observations[0][0], "DENIED")
            self.assertNotIn("PRIVATE-provider-reason", repr(observations))
            self.assertNotIn(SECRET, repr(observations))
            self.assertIsNone(feed.view(M)[1])

    async def test_real_wire_transient_close_is_retryable(self):
        try:
            from websockets.asyncio.server import serve
        except ImportError:
            self.skipTest("Toronto realtime optional dependency")

        async def close_with_advice(ws):
            await ws.recv()
            await ws.close(3010, "offline transient")

        async with serve(close_with_advice, "127.0.0.1", 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            factory = type(rt._open_socket())
            with patch.object(rt, "_open_socket",
                              lambda: factory(f"ws://127.0.0.1:{port}/fixture", proxy=None)):
                feed = rt.Feed({M: "L123"}, token=lambda: SECRET, seed=None,
                               socket=rt._production_socket)
                with self.assertRaises(rt.FeedError) as outcome:
                    await asyncio.wait_for(feed.session(), .5)
                self.assertIs(type(outcome.exception), rt.FeedError)
                self.assertIsNone(feed.view(M)[1])


class MCPViewTests(unittest.IsolatedAsyncioTestCase):
    # Reuse setup and wire fixture helpers, not inherited test methods.
    asyncSetUp = WireTests.asyncSetUp
    asyncTearDown = WireTests.asyncTearDown
    open = WireTests.open
    wait_count = WireTests.wait_count
    connect = WireTests.connect
    async def test_real_mcp_view_lifecycle_and_exact_scope(self):
        from mcp import Client
        from simmer_master.multiprovider.sx_mcp import BOOK, _book_contract
        from simmer_master.mcp.registry import Registry
        selection = {M: "L123", N: "L456"}
        server = rt._book_server(self.feed, selection)
        selection[M] = "changed-after-registration"
        contract = Registry([_book_contract()], {BOOK: lambda: None}).tools()[0]
        for mode in ("legacy", "auto"):
            async with Client(server, mode=mode) as client:
                self.assertEqual((await client.session.list_tools()).tools, [contract])
                out = await client.session.call_tool(BOOK, {"market_hash": M})
                self.assertFalse(out.is_error)
                self.assertEqual(out.structured_content, {"source":"ISOLATED_BOOK", "state":"UNAVAILABLE", "data":None})
                for name, args in ((BOOK, {"market_hash":"0x"+"c"*64}), (BOOK,{"market_hash":M,"eventId":"L123"}),
                                   (BOOK,{"market_hash":"do-not-echo-this"}), ("sm_sx_get_user_balance_v3",{})):
                    denied = await client.session.call_tool(name,args)
                    self.assertTrue(denied.is_error)
                    self.assertNotIn("do-not-echo-this", str(denied))
                self.assertTrue(self.socket.sent.empty())
        async with Client(server, mode="legacy") as client:
            task,_=await self.connect()
            await self.wait_count("rest_seed",2)
            result=(await client.session.call_tool(BOOK,{"market_hash":M})).structured_content
            self.assertEqual(result["state"],"REST_SEED")
            self.assertEqual(result["data"]["outcomeOne"][0]["size"],"5")
            await self.socket.reply(push(pub(11)))
            await self.wait_count("stream_updates",1)
            result=(await client.session.call_tool(BOOK,{"market_hash":M})).structured_content
            self.assertEqual(result["state"],"STREAM")
            self.assertEqual(result["data"]["outcomeOne"][0]["size"],"7")
            self.mono += 1000
            result=(await client.session.call_tool(BOOK,{"market_hash":M})).structured_content
            self.assertEqual(result,{"source":"ISOLATED_BOOK","state":"STALE","data":None})
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            result=(await client.session.call_tool(BOOK,{"market_hash":M})).structured_content
            self.assertEqual(result["state"],"UNAVAILABLE")
            self.assertIsNone(result["data"])
            self.assertTrue(self.socket.sent.empty())

    async def test_mcp_scope_frozen_and_mismatch_denied(self):
        from mcp import Client
        from simmer_master.multiprovider.sx_mcp import BOOK
        for selected in ({M:"L123"},{M:"wrong",N:"L456"},{M:"L123",N:"L456","0x"+"c"*64:"L3"}):
            with self.assertRaises(rt.FeedDenied):
                rt._book_server(self.feed,selected)
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        self.feed.slots[M].event="different"
        async with Client(server,mode="legacy") as client:
            denied=await client.session.call_tool(BOOK,{"market_hash":M})
            self.assertTrue(denied.is_error)
            self.assertTrue(self.socket.sent.empty())

    async def test_service_terminal_failure_stops_client_no_stdout_or_secrets(self):
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        started,stopped=asyncio.Event(),asyncio.Event()
        async def serve(_):
            started.set()
            try: await asyncio.Future()
            finally: stopped.set()
        task=asyncio.create_task(rt._mcp_service(self.feed,server,serve=serve))
        self.tasks.append(task)
        await started.wait()
        await self.socket.sent_next()
        await self.socket.reply({"id":1,"error":{"code":101,"message":SECRET}})
        self.assertEqual(await asyncio.wait_for(task,1),2)
        self.assertTrue(stopped.is_set())
        self.assertEqual(self.feed.view(M),("UNAVAILABLE",None))

    async def test_service_client_close_stops_collector(self):
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        finish=asyncio.Event()
        async def serve(_): await finish.wait()
        task=asyncio.create_task(rt._mcp_service(self.feed,server,serve=serve))
        self.tasks.append(task)
        await self.socket.sent_next()
        finish.set()
        self.assertEqual(await asyncio.wait_for(task,1),0)
        self.assertTrue(self.socket.closing.is_set())
        self.assertEqual(self.feed.view(M),("UNAVAILABLE",None))

    async def test_service_does_not_mask_terminal_result_during_client_close(self):
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        running=asyncio.Event()
        async def late_terminal(_):
            running.set()
            try: await asyncio.Future()
            except asyncio.CancelledError: return 2  # latched denial wins in Feed.run
        async def serve(_): await running.wait()
        with patch.object(self.feed,"run",side_effect=late_terminal):
            self.assertEqual(await rt._mcp_service(self.feed,server,serve=serve),2)

    async def test_real_feed_terminal_command_survives_client_close_during_socket_close(self):
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        finish=asyncio.Event()
        self.socket.allow_close.clear()
        async def serve(_): await finish.wait()
        task=asyncio.create_task(rt._mcp_service(self.feed,server,serve=serve))
        self.tasks.append(task)
        await self.socket.sent_next()
        await self.socket.reply({"id":1,"error":{"code":101,"message":SECRET}})
        await asyncio.wait_for(self.socket.closing.wait(),1)
        finish.set()
        self.assertEqual(await asyncio.wait_for(task,1),2)
        self.assertEqual(self.feed.view(M),("UNAVAILABLE",None))
        self.assertTrue(self.socket.sent.empty())

    async def test_all_terminal_command_paths_survive_close_error_no_retry(self):
        for path in ("connect", "subscribe", "disconnect", "unsubscribe", "token_ttl", "server_subs"):
            with self.subTest(path=path):
                socket=Socket()
                # Force a close exception even when the body raises.
                @asynccontextmanager
                async def failing_close():
                    try:
                        async with socket.open() as ws: yield ws
                    finally:
                        raise OSError("private close detail")
                feed=rt.Feed({M:"L123"}, token=lambda:SECRET, seed=lambda _:book(), socket=failing_close)
                reports=[]
                task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)))
                self.tasks.append(task)
                await socket.sent_next()
                if path=="connect": await socket.reply({"id":1,"error":{"code":101}})
                elif path=="server_subs": await socket.reply({"id":1,"connect":{"client":"fixture","subs":{"other":{}}}})
                elif path=="token_ttl":
                    await socket.reply({"id":1,"connect":{"client":"fixture","expires":True,"ttl":1}})
                    await socket.sent_next()
                else:
                    await socket.reply({"id":1,"connect":{"client":"fixture"}})
                    await socket.sent_next()
                    if path=="subscribe": await socket.reply({"id":2,"error":{"code":101}})
                    elif path=="disconnect": await socket.reply({"push":{"disconnect":{"code":3500}}})
                    else: await socket.reply(ack(),{"push":{"channel":"orderbook_v3:"+M,"unsubscribe":{"code":3500}}})
                self.assertEqual(await asyncio.wait_for(task,1),2)
                self.assertEqual(reports,["DENIED"])
                self.assertEqual(feed.view(M),("UNAVAILABLE",None))
                self.assertTrue(socket.sent.empty())

    async def test_terminal_wire_close_reason_survives_secondary_close_failure(self):
        from websockets.exceptions import ConnectionClosedError
        from websockets.frames import Close
        socket=Socket()
        @asynccontextmanager
        async def failing_close():
            try:
                async with socket.open() as ws: yield ws
            finally:
                raise OSError("private close detail")
        feed=rt.Feed({M:"L123"},token=lambda:SECRET,seed=lambda _:book(),socket=failing_close)
        reports=[]
        task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)))
        self.tasks.append(task)
        await socket.sent_next()
        await socket.incoming.put(ConnectionClosedError(Close(3500,"private reason"),None))
        self.assertEqual(await asyncio.wait_for(task,1),2)
        self.assertEqual(reports,["DENIED"])
        self.assertEqual(feed.view(M),("UNAVAILABLE",None))

    async def test_shared_terminal_classifier_precedes_close_for_raw_recv_and_send_errors(self):
        from websockets.datastructures import Headers
        from websockets.exceptions import ConnectionClosedError, InvalidStatus
        from websockets.frames import Close
        from websockets.http11 import Response
        errors=(('tls',lambda:ssl.SSLError('private tls detail')),
                ('302',lambda:InvalidStatus(Response(302,'Redirect',Headers()))),
                ('399',lambda:InvalidStatus(Response(399,'Redirect class',Headers()))),
                ('401',lambda:InvalidStatus(Response(401,'Denied',Headers()))),
                ('403',lambda:InvalidStatus(Response(403,'Denied',Headers()))),
                ('ws3500',lambda:ConnectionClosedError(Close(3500,'private reason'),None)))
        for label,factory in errors:
            for direction in ('recv','send'):
                for close in ('normal','error','client'):
                    with self.subTest(kind=label,direction=direction,close=close):
                        error=factory()
                        class ErrorSocket(Socket):
                            async def send(self,raw):
                                if direction=='send':raise error
                                await super().send(raw)
                            async def recv(self):raise error
                        socket=ErrorSocket()
                        if close=='client':socket.allow_close.clear()
                        @asynccontextmanager
                        async def underlying():
                            try:
                                async with socket.open() as ws:yield ws
                            finally:
                                if close=='error':raise OSError('private close detail')
                        feed=rt.Feed({M:'L123'},seed=lambda _:book(),token=lambda:SECRET,socket=rt._production_socket)
                        reports=[]
                        with patch.object(rt,'_open_socket',side_effect=underlying):
                            if close=='client':
                                finish=asyncio.Event()
                                async def serve(_):await finish.wait()
                                server=rt._book_server(feed,{M:'L123'})
                                task=asyncio.create_task(rt._mcp_service(feed,server,serve=serve))
                                self.tasks.append(task)
                                await asyncio.wait_for(socket.closing.wait(),1)
                                finish.set()
                                self.assertEqual(await asyncio.wait_for(task,1),2)
                            else:
                                task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)))
                                self.tasks.append(task)
                                self.assertEqual(await asyncio.wait_for(task,1),2)
                                self.assertEqual(reports,['DENIED'])
                        self.assertEqual(feed.view(M),('UNAVAILABLE',None))

    async def test_shared_classifier_does_not_promote_http_503_to_terminal(self):
        from websockets.datastructures import Headers
        from websockets.exceptions import InvalidStatus
        from websockets.http11 import Response
        for close_error in (False,True):
            with self.subTest(close_error=close_error):
                class ErrorSocket(Socket):
                    async def recv(self):raise InvalidStatus(Response(503,'Unavailable',Headers()))
                socket=ErrorSocket()
                @asynccontextmanager
                async def underlying():
                    try:
                        async with socket.open() as ws:yield ws
                    finally:
                        if close_error:raise OSError('private detail')
                feed=rt.Feed({M:'L123'},seed=lambda _:book(),token=lambda:SECRET,socket=rt._production_socket)
                report=asyncio.Queue()
                with patch.object(rt,'_open_socket',side_effect=underlying):
                    task=asyncio.create_task(feed.run(lambda state, metrics:report.put_nowait(state)))
                    self.tasks.append(task)
                    self.assertEqual(await asyncio.wait_for(report.get(),1),'RECONNECTING')
                    self.assertFalse(task.done())
                    task.cancel();await asyncio.gather(task,return_exceptions=True)
                self.assertEqual(feed.view(M),('UNAVAILABLE',None))

    async def test_terminal_recv_child_observed_before_client_close(self):
        entered,release,observed=asyncio.Event(),asyncio.Event(),asyncio.Event()
        class RaceSocket(Socket):
            async def recv(self):
                entered.set();await release.wait()
                observed.set();raise ssl.SSLError('fixture denial')
        socket=RaceSocket()
        @asynccontextmanager
        async def underlying():
            async with socket.open() as ws:yield ws
        feed=rt.Feed({M:'L123'},seed=lambda _:book(),token=lambda:SECRET,socket=rt._production_socket)
        server=rt._book_server(feed,{M:'L123'})
        async def serve(_):
            await entered.wait();release.set();return
        with patch.object(rt,'_open_socket',side_effect=underlying):
            self.assertEqual(await asyncio.wait_for(rt._mcp_service(feed,server,serve=serve),1),2)
        self.assertTrue(observed.is_set())
        self.assertEqual(feed.view(M),('UNAVAILABLE',None))

    async def test_terminal_pending_recv_during_refresh_close_never_reconnects(self):
        release,observed=asyncio.Event(),asyncio.Event()
        class RefreshSocket(Socket):
            def __init__(self):super().__init__();self.reads=0
            async def recv(self):
                self.reads+=1
                if self.reads<=2:return await super().recv()
                await release.wait();observed.set();raise ssl.SSLError('fixture denial')
        socket=RefreshSocket()
        @asynccontextmanager
        async def close():
            try:
                async with socket.open() as ws:yield ws
            finally:
                release.set();await observed.wait()
        feed=rt.Feed({M:'L123'},seed=lambda _:book(),token=lambda:SECRET,socket=close)
        reports=[]
        task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)));self.tasks.append(task)
        await socket.sent_next()
        await socket.reply({'id':1,'connect':{'client':'fixture','expires':True,'ttl':6}})
        await socket.sent_next();await socket.reply(ack())
        self.assertEqual(await asyncio.wait_for(task,3),2)
        self.assertTrue(observed.is_set())
        self.assertEqual(reports,['DENIED'])
        self.assertEqual(feed.view(M),('UNAVAILABLE',None))

    async def test_seed_callback_denial_during_refresh_is_drained_before_retry(self):
        loop=asyncio.get_running_loop();started,observed=asyncio.Event(),asyncio.Event();release=threading.Event()
        socket=Socket()
        def seed(_):
            loop.call_soon_threadsafe(started.set)
            if not release.wait(3):raise AssertionError('fixture seed never released')
            loop.call_soon_threadsafe(observed.set)
            raise rt.FeedDenied('REST_BOOK_SCOPE_UNVERIFIED')
        @asynccontextmanager
        async def close():
            try:
                async with socket.open() as ws:yield ws
            finally:
                release.set();await observed.wait()
        feed=rt.Feed({M:'L123'},seed=seed,token=lambda:SECRET,socket=close)
        reports=[]
        task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)));self.tasks.append(task)
        try:
            await socket.sent_next()
            await socket.reply({'id':1,'connect':{'client':'fixture','expires':True,'ttl':6}})
            await socket.sent_next();await socket.reply(ack())
            await asyncio.wait_for(started.wait(),1)
            self.assertEqual(await asyncio.wait_for(task,3),2)
            self.assertTrue(observed.is_set())
            self.assertEqual(reports,['DENIED'])
            self.assertEqual(feed.metrics['seed_denied'],1)
            self.assertEqual(feed.view(M),('UNAVAILABLE',None))
        finally:release.set()

    async def test_token_callback_denial_during_client_close_is_drained(self):
        loop=asyncio.get_running_loop();started,observed=asyncio.Event(),asyncio.Event();release=threading.Event()
        socket=Socket()
        def token():
            loop.call_soon_threadsafe(started.set)
            if not release.wait(3):raise AssertionError('fixture token never released')
            loop.call_soon_threadsafe(observed.set)
            raise rt.FeedDenied('TOKEN_ENDPOINT_DENIED')
        @asynccontextmanager
        async def close():
            try:
                async with socket.open() as ws:yield ws
            finally:
                release.set();await observed.wait()
        feed=rt.Feed({M:'L123'},seed=lambda _:book(),token=token,socket=close)
        server=rt._book_server(feed,{M:'L123'})
        async def serve(_):await started.wait()
        try:
            self.assertEqual(await asyncio.wait_for(rt._mcp_service(feed,server,serve=serve),2),2)
            self.assertTrue(observed.is_set())
            self.assertTrue(socket.sent.empty())
            self.assertEqual(feed.view(M),('UNAVAILABLE',None))
        finally:release.set()

    async def test_inflight_callback_timeout_fences_reuse_without_retry(self):
        loop=asyncio.get_running_loop();started=asyncio.Event();release=threading.Event()
        socket=Socket()
        def seed(_):
            loop.call_soon_threadsafe(started.set)
            release.wait(3)
            return book()
        feed=rt.Feed({M:'L123'},seed=seed,token=lambda:SECRET,socket=socket.open)
        reports=[]
        with patch.object(rt,'BLOCKING_DRAIN_SECONDS',.01):
            task=asyncio.create_task(feed.run(lambda state, metrics:reports.append(state)));self.tasks.append(task)
            try:
                await socket.sent_next();await socket.reply({'id':1,'connect':{'client':'fixture'}})
                await socket.sent_next();await socket.reply(ack());await started.wait()
                await socket.incoming.put(OSError('fixture disconnect'))
                self.assertEqual(await asyncio.wait_for(task,1),2)
                self.assertEqual(reports,['DENIED'])
                self.assertEqual(feed.view(M),('UNAVAILABLE',None))
                with self.assertRaisesRegex(rt.FeedDenied,'BLOCKING_CALLBACK_OUTCOME_UNCERTAIN'):
                    await feed.session()
                self.assertTrue(socket.sent.empty())
            finally:release.set()

    async def test_service_both_stopped_on_outer_cancellation(self):
        server=rt._book_server(self.feed,{M:"L123",N:"L456"})
        stopped=asyncio.Event()
        async def serve(_):
            try: await asyncio.Future()
            finally: stopped.set()
        task=asyncio.create_task(rt._mcp_service(self.feed,server,serve=serve))
        self.tasks.append(task)
        await self.socket.sent_next()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task,1)
        self.assertTrue(stopped.is_set())
        self.assertTrue(self.socket.closing.is_set())


class MCPViewCLITests(unittest.TestCase):
    def test_requires_pinned_proxy_before_network_for_mcp_mode(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        with patch.object(rt, "load_read_env", return_value=SimpleNamespace(proxy_address=None)), \
             patch.object(rt,"_startup") as startup, patch("builtins.print") as output:
            self.assertEqual(rt.main(["--read-env","/private/read.env","--book",M+"=L123","--mcp-stdio"]),2)
        startup.assert_not_called()
        self.assertEqual(output.call_args.args,("SX_TORONTO_REALTIME_STARTUP_BLOCKED",))


class MCPViewStdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_entrypoint_with_synthetic_wire(self):
        import os
        import sys
        from pathlib import Path
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from simmer_master.multiprovider.sx_mcp import BOOK
        # Execute the real CLI entrypoint, but inject only synthetic provider
        # callbacks in the child. No real credentials or provider sockets.
        fixture = '''
import asyncio,json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch
from sx_toronto_realtime_runtime_test import M,book,ack,SECRET
from simmer_master.multiprovider import sx_toronto_realtime_runtime as rt
class Wire:
    def __init__(self):self.incoming=asyncio.Queue()
    async def send(self, raw):
        cmd=json.loads(raw)
        if 'connect' in cmd:
            assert cmd=={'id':1,'connect':{'token':SECRET}}
            await self.incoming.put(json.dumps({'id':1,'connect':{'client':'fixture'}}))
        elif 'subscribe' in cmd:
            assert cmd['subscribe']['channel']=='orderbook_v3:'+M
            await self.incoming.put(json.dumps(ack()))
        else: raise AssertionError('unexpected command')
    async def recv(self):return await self.incoming.get()
@asynccontextmanager
async def socket():yield Wire()
def boot(config, request, selected):
    assert selected=={M:'L123'} and config.proxy_address=='synthetic-pin'
    return lambda:SECRET, lambda market:book(market,level=None)
with patch.object(rt,'load_read_env',return_value=SimpleNamespace(proxy_address='synthetic-pin')), \\
     patch.object(rt,'_startup',side_effect=boot),patch.object(rt,'_production_socket',socket):
    raise SystemExit(rt.main(['--read-env','/fixture/read.env','--book',M+'=L123','--mcp-stdio']))
'''
        root=Path(__file__).resolve().parents[1]
        opts=StdioServerParameters(command=sys.executable,args=['-c',fixture],
            env={'PATH':os.defpath,'PYTHONPATH':str(root/'src')+os.pathsep+str(root/'tests')})
        async with stdio_client(opts) as (rd,wr), ClientSession(rd,wr) as client:
            await client.initialize()
            tools=(await client.list_tools()).tools
            self.assertEqual([x.name for x in tools],[BOOK])
            self.assertTrue(tools[0].annotations.read_only_hint)
            async with asyncio.timeout(3):
                while True:
                    r=await client.call_tool(BOOK,{'market_hash':M})
                    self.assertFalse(r.is_error)
                    if r.structured_content['state']=='REST_SEED':break
                    await asyncio.sleep(.01)
            self.assertEqual(r.structured_content['data']['outcomeOne'],[])
            self.assertEqual(r.structured_content['data']['outcomeTwo'],[])
            self.assertTrue((await client.call_tool(BOOK,{'market_hash':N})).is_error)


class MCPViewProcessStopTests(unittest.TestCase):
    # Real subprocess fixtures reproduce the SDK pipe stall, not a mock of serve().
    _CHILD='''
import asyncio,json,sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from sx_toronto_realtime_runtime_test import M,book,ack,SECRET
from simmer_master.multiprovider import sx_toronto_realtime_runtime as rt
trigger=Path(sys.argv[1])
class Wire:
    def __init__(self):self.queue=asyncio.Queue()
    async def send(self, raw):
        cmd=json.loads(raw)
        if 'connect' in cmd:
            await self.queue.put(json.dumps({'id':1,'connect':{'client':'fixture'}}))
        elif 'subscribe' in cmd:
            await self.queue.put(json.dumps(ack()))
        else: raise AssertionError('unexpected command')
    async def recv(self):
        while True:
            if trigger.exists():return json.dumps({'push':{'disconnect':{'code':3500}}})
            try:return self.queue.get_nowait()
            except asyncio.QueueEmpty:await asyncio.sleep(.005)
@asynccontextmanager
async def socket():yield Wire()
def seed(market):
    b=book(market,level=None)
    b['outcomeOne']=[{'percentageOdds':str(i),'size':'1','newestOrderCreatedAtMs':1} for i in range(1024,0,-1)]
    return b
with patch.object(rt,'load_read_env',return_value=SimpleNamespace(proxy_address='synthetic-pin')), \\
     patch.object(rt,'_startup',return_value=(lambda:SECRET,seed)),patch.object(rt,'_production_socket',socket):
    raise SystemExit(rt.main(['--read-env','/fixture/read.env','--book',M+'=L123','--mcp-stdio']))
'''

    def _open(self, directory):
        import os,subprocess,sys
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        self.trigger=Path(directory)/'deny'
        self.buffer=bytearray()
        p=subprocess.Popen([sys.executable,'-c',self._CHILD,str(self.trigger)],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,bufsize=0,
            env={'PATH':os.defpath,'PYTHONPATH':str(root/'src')+os.pathsep+str(root/'tests')})
        def cleanup():
            if p.poll() is None:p.kill();p.wait(timeout=3)
            for fd in (p.stdin,p.stdout,p.stderr):fd.close()
        self.addCleanup(cleanup)
        return p

    def _send(self,p,method,ident=None,params=None):
        row={'jsonrpc':'2.0','method':method}
        if ident is not None:row['id']=ident
        if params is not None:row['params']=params
        p.stdin.write(json.dumps(row).encode()+b'\n')

    def _reply(self,p,ident):
        import os,select,time
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            while b'\n' in self.buffer:
                line,_,remaining=self.buffer.partition(b'\n');self.buffer=bytearray(remaining)
                data=json.loads(line)
                if data.get('id')==ident:return data
            if not select.select([p.stdout],[],[],max(0,deadline-time.monotonic()))[0]:break
            block=os.read(p.stdout.fileno(),65536)
            if not block:break
            self.buffer.extend(block)
        self.fail('expected complete JSON-RPC response')

    def _initialize(self,p):
        self._send(p,'initialize',1,{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'fixture','version':'1'}})
        self.assertIn('result',self._reply(p,1))
        self._send(p,'notifications/initialized')
        self._send(p,'tools/list',2,{})
        self.assertEqual([x['name'] for x in self._reply(p,2)['result']['tools']],['sm_sx_toronto_book_view'])

    def test_terminal_exit_with_stdin_still_open_after_initialize(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p=self._open(d);self._initialize(p)
            self.trigger.touch()
            self.assertEqual(p.wait(timeout=4),2)
            self.assertFalse(p.stdin.closed)

    def test_terminal_exit_with_stdout_backpressure_and_stdin_still_open(self):
        import array,fcntl,os,termios,tempfile,time
        with tempfile.TemporaryDirectory() as d:
            p=self._open(d);self._initialize(p)
            # Prove a valid large response exists before exhausting the pipe.
            args={'name':'sm_sx_toronto_book_view','arguments':{'market_hash':M}}
            for ident in range(10,30):
                self._send(p,'tools/call',ident,args)
                reply=self._reply(p,ident)['result']
                if reply.get('structuredContent',{}).get('state')=='REST_SEED':break
                time.sleep(.025)
            else:self.fail('seed never became available')
            self.assertEqual(len(reply['structuredContent']['data']['outcomeOne']),1024)
            self.assertFalse(self.buffer)
            capacity=fcntl.fcntl(p.stdout.fileno(),fcntl.F_GETPIPE_SZ)
            self._send(p,'tools/call',100,args)
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                size=array.array('i',[0]);fcntl.ioctl(p.stdout.fileno(),termios.FIONREAD,size,True)
                if size[0]>=capacity:break
                time.sleep(.01)
            else:self.fail('stdout pipe did not reach backpressure')
            self.trigger.touch()  # do not drain stdout or close stdin
            self.assertEqual(p.wait(timeout=4),2)
            self.assertFalse(p.stdin.closed)

    def test_clean_eof_exit_zero(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p=self._open(d);self._initialize(p)
            p.stdin.close()
            self.assertEqual(p.wait(timeout=4),0)


class MCPViewDirectionTests(unittest.TestCase):
    def test_inverted_pipe_ends_denied_before_bootstrap(self):
        import os,subprocess,sys
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        code='''
from types import SimpleNamespace
from unittest.mock import patch
from simmer_master.multiprovider import sx_toronto_realtime_runtime as rt
from sx_toronto_realtime_runtime_test import M
with patch.object(rt,'load_read_env',return_value=SimpleNamespace(proxy_address='synthetic-pin')), \\
     patch.object(rt,'_startup',side_effect=AssertionError('BOOTSTRAP_MUST_NOT_RUN')):
    raise SystemExit(rt.main(['--read-env','/fixture/read.env','--book',M+'=L123','--mcp-stdio']))
'''
        for bad_read,bad_write in ((True,False),(False,True),(True,True)):
            with self.subTest(bad_read=bad_read,bad_write=bad_write):
                in_r,in_w=os.pipe();out_r,out_w=os.pipe()
                try:
                    result=subprocess.run([sys.executable,'-c',code],
                        stdin=in_w if bad_read else in_r,
                        stdout=out_r if bad_write else out_w,stderr=subprocess.PIPE,timeout=4,
                        env={'PATH':os.defpath,'PYTHONPATH':str(root/'src')+os.pathsep+str(root/'tests')})
                    self.assertEqual(result.returncode,2)
                    self.assertEqual(result.stderr,b'SX_TORONTO_REALTIME_STARTUP_BLOCKED\n')
                finally:
                    for fd in (in_r,in_w,out_r,out_w):os.close(fd)
