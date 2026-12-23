import json
import unittest

from simmer_master.multiprovider.sx_realtime import Lease, TorontoBook, TorontoFixtureSubscription
from simmer_master.multiprovider.sx_v3_read import SXV3Read, TORONTO


def payload(version, size="100"):
    return {"marketHash":"0x"+"1"*64,"eventId":"e","version":version,
            "outcomeOne":[{"percentageOdds":"40000000000000000000",
                           "size":size,"newestOrderCreatedAtMs":1}],"outcomeTwo":[]}


def scope(checkpoint=None):
    return TorontoBook(profile=TORONTO, account="a", market="0x"+"1"*64, event="e",
                       freshness_ms=20, checkpoint=checkpoint)


class Tests(unittest.TestCase):
    def setUp(self):
        self.b = scope()
        self.g = self.b.start(Lease("a", 100), now=1)

    def push(self, version, offset, now, epoch="e1", size="100"):
        return self.b.publication(payload(version,size), generation=self.g,
                                  epoch=epoch, offset=offset, now=now)

    def reader(self, transport, account="a"):
        return SXV3Read(TORONTO, public_transport=lambda *_: None, account=account,
                        scoped_transport=transport, scopes={"MARKET_DATA_READ"})

    def test_duplicates_ordering_gap_and_expiry(self):
        self.assertEqual(self.push("001",1,2), "STREAM")
        self.assertEqual(self.push("005",2,3), "STREAM")
        self.assertEqual(self.push("001",3,4), "OLDER")
        self.assertEqual(self.push("005",4,5), "DUPLICATE")
        self.assertEqual(self.b.view(now=23), ("STALE",None))
        self.assertEqual(self.push("010",6,24), "GAP")
        self.assertEqual(self.b.view(now=24), ("GAP",None))
        self.assertEqual(self.push("011",7,25), "INACTIVE")
        self.g = self.b.start(Lease("a", 27), now=25)
        self.assertEqual(self.push("012",23,27), "INACTIVE")
        self.assertEqual(self.b.view(now=27), ("EXPIRED",None))

    def test_epoch_and_conflict(self):
        self.push("001", 1, 2)
        self.assertEqual(self.push("001", 1, 3, size="101"), "CONFLICT")
        self.g = self.b.start(Lease("a",100), now=4)
        self.push("002", 1, 5)
        self.assertEqual(self.push("003", 2, 6, epoch="e2"), "GAP")

    def test_slow_snapshot_cannot_overwrite(self):
        def read(url, query):
            self.assertTrue(url.endswith("/orderbook-v3/snapshot/market"))
            self.assertIn(("showTakerPerspective", "false"), query)
            self.push("003", 10, 4)
            return 200, json.dumps({"status":"success","data":payload("002")}).encode()
        self.assertEqual(self.b.snapshot(self.reader(read), generation=self.g,
                                        requested_ms=2, clock=lambda:5), "OLDER")
        self.assertEqual(self.b.view(now=5)[1].version,"003")

    def test_restart_read_seed_is_not_stream(self):
        self.push("002", 5, 2)
        b = scope(self.b.checkpoint())
        self.assertEqual(b.view(now=3), ("DISCONNECTED",None))
        g = b.start(Lease("a", 50), now=3)
        f = lambda *_: (200, json.dumps({"status":"success","data":payload("002")}).encode())
        self.assertEqual(b.snapshot(self.reader(f), generation=g, requested_ms=4,
                                    clock=lambda:5), "REST_SEED")
        self.assertEqual(b.publication(payload("003"), generation=g, epoch="new",
                                       offset=90,now=6),"STREAM")
        with self.assertRaises(ValueError):
            b.snapshot(self.reader(f,"b"), generation=g, requested_ms=6,clock=lambda:7)
        with self.assertRaises(ValueError):
            b.view(now=4)
        self.assertEqual(b.view(now=7),("CLOCK_REGRESSION",None))

    def test_rest_seed_without_event_requires_catalog_binding(self):
        raw=payload("003");raw.pop("eventId")
        def scoped(url,query):
            return 200,json.dumps({"status":"success","data":raw}).encode()
        def public(url,query):
            self.assertTrue(url.endswith("/markets/find"))
            self.assertEqual(dict(query),{"marketHashes":self.b.market})
            return 200,json.dumps({"status":"success","data":[
                {"marketHash":self.b.market,"sportXeventId":"e"}]}).encode()
        r=SXV3Read(TORONTO,public_transport=public,account="a",
                    scoped_transport=scoped,scopes={"MARKET_DATA_READ"})
        self.assertEqual(self.b.snapshot(r,generation=self.g,requested_ms=2,clock=lambda:3),"REST_SEED")
        self.assertNotIn("eventId",raw)
        # A conflicting catalog must invalidate an old visible book.
        def wrong(url,query):
            return 200,json.dumps({"status":"success","data":[
                {"marketHash":self.b.market,"sportXeventId":"other"}]}).encode()
        r=SXV3Read(TORONTO,public_transport=wrong,account="a",
                    scoped_transport=scoped,scopes={"MARKET_DATA_READ"})
        with self.assertRaises(ValueError):
            self.b.snapshot(r,generation=self.g,requested_ms=4,clock=lambda:5)
        self.assertEqual(self.b.view(now=5),("INVALID_FRAME",None))

    def test_disconnect_and_invalid_frame(self):
        self.push("001",1,2)
        self.b.disconnect(self.g)
        self.assertEqual(self.b.view(now=2),("DISCONNECTED",None))
        self.g = self.b.start(Lease("a",100),now=3)
        with self.assertRaises(ValueError):
            self.push("002",10,4,size="x")
        self.assertEqual(self.b.view(now=4),("INVALID_FRAME",None))

    def test_slow_snapshot_stale_and_owner_clock(self):
        def read(*_):
            return 200, json.dumps({"status":"success","data":payload("002")}).encode()
        with self.assertRaises(ValueError):
            self.b.start(Lease("other", 100), now=2)
        self.assertEqual(self.b.snapshot(self.reader(read), generation=self.g,
                                         requested_ms=2, clock=lambda:22), "STALE_SNAPSHOT")
        self.assertEqual(self.b.view(now=22), ("NEED_SEED",None))
        old = self.g
        self.g = self.b.start(Lease("a",200),now=23)
        self.assertEqual(self.b.publication(payload("003"), generation=old, epoch="e1",
                                           offset=1,now=24), "INACTIVE")
        self.assertEqual(self.push("003",10,24),"STREAM")

    def test_fence_scope_and_same_version_content(self):
        self.push("001",1,2)
        f = self.b.checkpoint()
        with self.assertRaises(ValueError):
            TorontoBook(profile=TORONTO,account="other",market="0x"+"1"*64,event="e",
                        freshness_ms=20,checkpoint=f)
        b = scope(f)
        g = b.start(Lease("a",100),now=3)
        response = lambda *_: (200, json.dumps({"status":"success","data":payload("001","101")}).encode())
        self.assertEqual(b.snapshot(self.reader(response), generation=g, requested_ms=4,
                                    clock=lambda:5),"CONFLICT")

    def test_injected_subscriber_reseeds_after_gap_without_old_callbacks(self):
        local = []
        now = [2]
        book = self.b

        class Fixture:
            def subscribe(inner, name, on_publication):
                self.assertEqual(name, "orderbook_v3:0x"+"1"*64)
                inner.publish = on_publication
                inner.closed = False
                return None

            def close(inner):
                inner.closed = True

        def connect(profile, account):
            self.assertEqual((profile,account),(TORONTO,"a"))
            local.append(Fixture())
            return local[-1]

        def read(*_):
            version = "001" if len(local) == 1 else "005"
            if len(local) == 1:
                self.assertEqual(local[-1].publish(payload("002"),"old",3),"STREAM")
            return 200, json.dumps({"status":"success","data":payload(version)}).encode()

        worker = TorontoFixtureSubscription(book, self.reader(read),connect=connect,clock=lambda:now[0])
        self.assertEqual(worker.connect_and_seed(Lease("a",30)),"OLDER")
        now[0] = 3
        self.assertEqual(local[0].publish(payload("003"),"old",5),"GAP")
        self.assertEqual(book.view(now=3),("GAP",None))
        now[0] = 4
        self.assertEqual(worker.connect_and_seed(Lease("a",35)),"REST_SEED")
        self.assertTrue(local[0].closed)
        self.assertEqual(local[0].publish(payload("099"),"old",6),"INACTIVE")
        self.assertEqual(book.view(now=4)[1].version,"005")
        worker.close()
        self.assertTrue(local[1].closed)

    def test_bad_best_first_denied(self):
        p = payload("002")
        p["outcomeOne"].append({"percentageOdds":"50000000000000000000","size":"50"})
        with self.assertRaises(ValueError):
            self.b.publication(p,generation=self.g,epoch="e",offset=1,now=3)
        self.assertEqual(self.b.view(now=3),("INVALID_FRAME",None))

    def test_competing_connect_and_close_during_seed(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event, Lock

        class Fixture:
            def subscribe(inner, name, publish):
                inner.publish = publish
            def close(inner):
                inner.closes += 1

        sessions = []
        locked = Lock()
        first_connect, release_first = Event(), Event()
        third_seed, release_third = Event(), Event()
        seeds = 0

        def connect(*_):
            with locked:
                f = Fixture()
                f.closes = 0
                sessions.append(f)
                index = len(sessions)
            if index == 1:
                first_connect.set()
                if not release_first.wait(3):
                    raise AssertionError("fixture blocked")
            return f

        def read(*_):
            nonlocal seeds
            with locked:
                seeds += 1
                index = seeds
            if index == 2:
                third_seed.set()
                if not release_third.wait(3):
                    raise AssertionError("fixture blocked")
            return 200,json.dumps({"status":"success","data":payload("005")}).encode()

        worker = TorontoFixtureSubscription(self.b,self.reader(read),connect=connect,clock=lambda:2)
        with ThreadPoolExecutor() as pool:
            a = pool.submit(worker.connect_and_seed, Lease("a",30))
            try:
                self.assertTrue(first_connect.wait(3))
                self.assertEqual(worker.connect_and_seed(Lease("a",31)),"REST_SEED")
            finally:
                release_first.set()
            self.assertEqual(a.result(3),"INACTIVE")
            self.assertEqual([x.closes for x in sessions],[1,0])
            c = pool.submit(worker.connect_and_seed, Lease("a",32))
            try:
                self.assertTrue(third_seed.wait(3))
                worker.close()
            finally:
                release_third.set()
            self.assertEqual(c.result(3),"INACTIVE")
        self.assertEqual([x.closes for x in sessions],[1,1,1])
        self.assertEqual(self.b.view(now=2),("DISCONNECTED",None))
