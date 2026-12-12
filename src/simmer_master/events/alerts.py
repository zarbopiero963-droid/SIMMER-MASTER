"""Read-only account metadata; no alert delivery or provider webhook registration."""
from decimal import Decimal
import re
from tempfile import TemporaryDirectory
from pathlib import Path
import hmac
import hashlib

from ..portfolio import fields, page, typed, timestamp
from ..rest_reads import ProviderError, SimmerRestReads, _json_object
from .feed import EventFeed, EventRejected
from .webhooks import accept_fixture

EVENT_DISPATCH = {
    "sm_alert_list":"alerts", "sm_get_alerts_triggered":"triggered",
    "sm_webhook_list":"webhooks", "sm_events_replay":"replay",
    "sm_webhook_lifecycle":"lifecycle", "sm_native_ws_feed":"no_ws",
    "sm_alert_create":"review", "sm_delete_alerts_alert_id":"review",
    "sm_webhook_register":"review", "sm_delete_webhooks_webhook_id":"review",
    "sm_post_webhooks_test":"review",
}
LOCAL_EVENTS = frozenset({"sm_events_replay","sm_webhook_lifecycle"})
_REPORTABLE_EVENTS = frozenset({"trade.executed","market.resolved","price.movement"})
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CONDITIONS = frozenset({"above","below","crosses_above","crosses_below"})


def invalid():
    return ProviderError("BLOCKED_PROVIDER_CONTRACT","Documented alert/subscription projection not verified")


def ident(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise invalid()
    return value


def rows(payload, name, require_count):
    items=payload.get(name)
    if type(items) is not list or len(items)>200 or any(type(x) is not dict for x in items):
        raise invalid()
    count=payload.get("count")
    if (require_count or "count" in payload) and (type(count) is not int or count!=len(items)):
        raise invalid()
    ids=[ident(item.get("id")) for item in items]
    if len(set(ids))!=len(ids):
        raise invalid()
    return items


def project_alert(row):
    when=timestamp(row["triggered_at"]) if row.get("triggered_at") is not None else None
    val, side, cond = row.get("threshold"), row.get("side"), row.get("condition")
    if (type(val) not in {int,Decimal} or not 0 <= val <= 1 or
            type(side) is not str or side not in ("yes","no") or
            type(cond) is not str or cond not in _CONDITIONS):
        raise invalid()
    if type(val) is Decimal and (len(val.as_tuple().digits)>16 or not -16<=val.as_tuple().exponent<=0
                                or Decimal(str(float(val)))!=val):
        raise invalid()
    created=timestamp(row.get("created_at"))
    if created is None or (row.get("triggered_at") is not None and when is None):
        raise invalid()
    return dict(id=ident(row.get("id")),market_id=ident(row.get("market_id")),side=side,
                condition=cond,threshold=float(val),created_at=created,triggered_at=when)


class AlertReads:
    def __init__(self, client, feed=None):
        if type(client) is not SimmerRestReads or not client.events_enabled:
            raise ValueError("Exact events read transport required")
        if feed is not None and type(feed) is not EventFeed:
            raise ValueError("Exact local journal required")
        self.client,self.feed=client,feed

    def _read(self,path,query=None):
        self.client._verify_sim_identity()
        return _json_object(self.client._get(path,query))

    def alerts(self,include_triggered=False):
        if type(include_triggered) is not bool:
            raise ProviderError("VALIDATION_ERROR","Expected boolean selection")
        items=rows(self._read("/api/sdk/alerts",{"include_triggered":str(include_triggered).lower()}),"alerts",True)
        projection=[project_alert(item) for item in items]
        if not include_triggered and any(item["triggered_at"] is not None for item in projection):
            raise invalid()
        return {"payload":{"alerts":projection,"count":len(items)}}

    def triggered(self,hours=24):
        if type(hours) is not int or not 1<=hours<=168:
            raise ProviderError("VALIDATION_ERROR","Lookback must be 1–168 hours")
        items=rows(self._read("/api/sdk/alerts/triggered",{"hours":str(hours)}),"alerts",False)
        found=[]
        for item in items:
            r=project_alert(item)
            if r["triggered_at"] is None:
                raise invalid()
            found.append(dict(record_id=r["id"],fields=fields(
                market_id=("string",r["market_id"],None), side=("string",r["side"],None),
                condition=("string",r["condition"],None),
                threshold=("decimal",format(item["threshold"],"f") if type(item["threshold"]) is Decimal
                           else str(item["threshold"]),"price_ratio"),
                created_at=("timestamp",r["created_at"],None),
                triggered_at=("timestamp",r["triggered_at"],None))))
        return typed("account-triggered-price-alerts-v1",found,page(200,total=len(found)))

    def webhooks(self):
        items=rows(self._read("/api/sdk/webhooks"),"webhooks",True)
        out=[]
        for item in items:
            events=item.get("events")
            failed=item.get("consecutive_failures",0)
            active=item.get("active")
            created=timestamp(item.get("created_at"))
            if (type(events) is not list or not 1<=len(events)<=len(_REPORTABLE_EVENTS) or
                    any(type(e) is not str or e not in _REPORTABLE_EVENTS for e in events) or
                    len(set(events))!=len(events) or type(failed) is not int or not 0<=failed<=1_000_000 or
                    type(active) is not bool or created is None):
                raise invalid()
            last=timestamp(item["last_delivery_at"]) if item.get("last_delivery_at") is not None else None
            out.append(dict(id=ident(item.get("id")),events=events,active=active,
                            consecutive_failures=failed,created_at=created,last_delivery_at=last))
        return {"payload":{"webhooks":out,"count":len(out)}}

    def replay(self,cursor=None,limit=50):
        if self.feed is None:
            raise ProviderError("POLICY_DENIED","The local event journal is not configured")
        return self.feed.replay(cursor,limit)

    @staticmethod
    def no_ws(feed_id,cursor=None):
        raise ProviderError("BLOCKED_PROVIDER_CONTRACT","No verified provider WebSocket route")

    @staticmethod
    def review(review_ref):
        raise ProviderError("POLICY_DENIED","Alert and webhook mutations are not executable")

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
