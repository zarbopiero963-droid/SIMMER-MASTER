"""Local event journal and signed-delivery fixture. No provider alert or webhook."""
from tempfile import TemporaryDirectory
from pathlib import Path
import hmac
import hashlib

from ..projections import fields, page, typed
from ..provider_http import ProviderError
from .feed import EventFeed, EventRejected
from .webhooks import accept_fixture

EVENT_DISPATCH = {"sm_events_replay": "replay", "sm_webhook_lifecycle": "lifecycle"}


class LocalEvents:
    def __init__(self, feed=None):
        if feed is not None and type(feed) is not EventFeed:
            raise ValueError("Exact local event journal required")
        self.feed = feed

    def replay(self,cursor=None,limit=50):
        if self.feed is None:
            raise ProviderError("POLICY_DENIED","The local event journal is not configured")
        return self.feed.replay(cursor,limit)

    @staticmethod
    def lifecycle(fixture_ref):
        if fixture_ref!="pr11-signed-v1":
            raise ProviderError("VALIDATION_ERROR","Unknown fixture")
        with TemporaryDirectory() as work:
            feed=EventFeed(Path(work)/"events.db")
            body=b'{"delivery_id":"fixture-event","kind":"price.movement","sent_at":12345}'
            key=b"fixture-secret-only-not-for-production"
            sign=hmac.new(key,body,hashlib.sha256).hexdigest()
            first=accept_fixture(feed,key=key,body=body,signature=sign,now_epoch=12345)
            dup=accept_fixture(feed,key=key,body=body,signature=sign,now_epoch=12346)
            try:
                accept_fixture(feed,key=key,body=body,signature="0"*64,now_epoch=12345)
            except EventRejected:
                bad=True
            else:
                bad=False
        content=fields(accepted=("boolean",first==(1,True),None),
                       duplicate_suppressed=("boolean",dup==(1,False),None),
                       bad_signature_rejected=("boolean",bad,None),
                       source=("string","local_fixture",None))
        return typed("local-webhook-lifecycle.v1",[dict(record_id=fixture_ref,fields=content)],page(1,total=1))
