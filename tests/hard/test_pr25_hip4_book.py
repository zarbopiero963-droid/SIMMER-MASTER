from decimal import Decimal
import json
import unittest

import httpx
from simmer_master.provider_http import ProviderError
from simmer_master.venues.hyperliquid import PublicHip4Book, URL


def shape():
    return {"coin":"#291","time":1781123123876,"levels":[[{"px":"0.4100","sz":"11.9","n":1}],
                                                       [{"px":"0.580001","sz":"24","n":2}]]}


class VenueBook(unittest.IsolatedAsyncioTestCase):
    async def test_only_read_discriminator_no_signer_or_credential(self):
        async def handler(req):
            self.assertEqual((req.method, str(req.url)), ("POST", URL))
            self.assertEqual(json.loads(req.content), {"type":"l2Book","coin":"#291"})
            self.assertNotIn("authorization", req.headers)
            self.assertNotIn("cookie", req.headers)
            return httpx.Response(200, json=shape())
        observed = await PublicHip4Book(enabled=True,transport=httpx.MockTransport(handler)).get(29,"NO")
        self.assertEqual(observed.bids[0].price, Decimal(".41"))
        self.assertEqual(observed.asks[0].contracts, Decimal("24"))
        self.assertEqual(observed.source, "local_fixture")

    async def test_no_default_enable_or_false_identifiers(self):
        async def handler(_):
            self.fail("Unexpected network")
        transport = httpx.MockTransport(handler)
        with self.assertRaises(ProviderError):
            await PublicHip4Book(transport=transport).get(29,"NO")
        for a,b in ((True,"NO"),(29,"LIVE"),(-1,"YES"),(29,"yes")):
            with self.assertRaises(ProviderError):
                await PublicHip4Book(enabled=True,transport=transport).get(a,b)

    async def test_scope_and_nonconcordant_shape_rejected(self):
        for bad in (shape()|{"coin":"#290"}, shape()|{"time":True},
                    shape()|{"levels":[[{"px":"0.9","sz":"1","n":1}],shape()["levels"][1]]},
                    shape()|{"levels":[[], [{"px":".12","sz":"1","n":1}]]}):
            async def handler(_):
                return httpx.Response(200, json=bad)
            with self.assertRaises(ProviderError):
                await PublicHip4Book(enabled=True,transport=httpx.MockTransport(handler)).get(29,"NO")

    async def test_redirect_timeout_and_retry_after(self):
        for status, error in ((302,"POLICY_DENIED"),(429,"RATE_LIMITED"),(503,"UPSTREAM_UNAVAILABLE"),(408,"TIMEOUT")):
            calls = []
            async def handler(req):
                calls.append(req)
                if status == 408:
                    raise httpx.ReadTimeout("not passed through",request=req)
                return httpx.Response(status,headers={"location":"https://example.invalid","retry-after":"70"})
            book = PublicHip4Book(enabled=True,transport=httpx.MockTransport(handler))
            with self.assertRaises(ProviderError) as found:
                await book.get(29,"NO")
            self.assertEqual(found.exception.code,error)
            if status == 429:
                with self.assertRaises(ProviderError):
                    await book.get(29,"NO")
            self.assertEqual(len(calls),1)
