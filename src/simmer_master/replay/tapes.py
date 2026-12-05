"""Bounded, content-addressed offline datasets; no egress or arbitrary paths."""
from collections import defaultdict
from dataclasses import dataclass
import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
import re
import stat


class TapeError(ValueError):
    """Fixed diagnostic only."""


_REF=re.compile(r"[0-9a-f]{64}")
_ID=re.compile(r"[a-z0-9_-]{1,64}")
_MAX=1024*1024
PRICE=1_000_000
_SAMPLE_SHA256="e7c81510c2d75494ea42057eb5b09274ebe9e8db3a6b56c766fd2982c1ba370a"


def ident(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise TapeError("Invalid local identifier")
    return value


def bounded(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:
        raise TapeError("Invalid integer or units")
    return value


def strict(items):
    mapping=dict(items)
    if len(mapping)!=len(items):
        raise TapeError("Duplicate JSON field")
    return mapping


@dataclass(frozen=True)
class Quote:
    ts: int
    market: str
    bid: int
    ask: int
    bid_qty: int
    ask_qty: int


@dataclass(frozen=True)
class Signal:
    ts: int
    market: str
    action: str
    quantity: int
    deadline: int


@dataclass(frozen=True)
class Dataset:
    digest: str
    source: str
    quote_rows: tuple[Quote,...]
    signals: tuple[Signal,...]
    starting_cash: int
    fee_bps: int


def parse(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=_MAX:
        raise TapeError("Dataset size out of bounds")
    try:
        body=json.loads(raw,object_pairs_hook=strict)
    except (ValueError,TypeError,RecursionError):
        raise TapeError("Dataset is not valid bounded JSON") from None
    if (type(body) is not dict or set(body)!={"version","source","quotes","signals","starting_cash_micros","fee_bps"}
            or type(body["version"]) is not int or body["version"]!=1
            or body["source"] not in ("synthetic","historical_import")):
        raise TapeError("Unknown schema or source")
    cash,fee=bounded(body["starting_cash_micros"],1,10**15),bounded(body["fee_bps"],0,10000)
    quotes,signals=body["quotes"],body["signals"]
    if type(quotes) is not list or not 1<=len(quotes)<=5000 or type(signals) is not list or len(signals)>2000:
        raise TapeError("Dataset rows out of bounds")
    out=[]; prev=None; markets=set()
    for line in quotes:
        if type(line) is not list or len(line)!=6:
            raise TapeError("Invalid quote row")
        ts,m,bid,ask,bq,aq=line
        ts,m=bounded(ts,1,4_102_444_800),ident(m)
        bid,ask=bounded(bid,0,PRICE),bounded(ask,1,PRICE)
        bq,aq=bounded(bq,0,10**6),bounded(aq,0,10**6)
        order=(ts,m)
        if bid>ask or (prev is not None and order<=prev):
            raise TapeError("Unsorted, duplicated or crossed quotes")
        prev=order;markets.add(m);out.append(Quote(ts,m,bid,ask,bq,aq))
    schedule=[]; order=None
    for line in signals:
        if type(line) is not list or len(line)!=5:
            raise TapeError("Invalid signal row")
        ts,m,action,q,end=line
        ts,m=bounded(ts,1,4_102_444_800),ident(m); q=bounded(q,1,10**6)
        end=bounded(end,ts+1,min(ts+3600,4_102_444_800))
        if (m not in markets or action not in ("buy","sell") or
                (order is not None and (ts,m)<=order)):
            raise TapeError("Unknown market, action or duplicate/unsorted signal")
        order=(ts,m);schedule.append(Signal(ts,m,action,q,end))
    return Dataset(hashlib.sha256(raw).hexdigest(),body["source"],tuple(out),tuple(schedule),cash,fee)


def load(dataset_ref,folder=None):
    if dataset_ref=="pr14-synthetic-v1":
        try:
            raw=files("simmer_master.replay").joinpath("synthetic-v1.json").read_bytes()
        except OSError:
            raise TapeError("Bundled tape unavailable") from None
        if hashlib.sha256(raw).hexdigest()!=_SAMPLE_SHA256:
            raise TapeError("Bundled tape digest mismatch")
        return parse(raw)
    if type(dataset_ref) is not str or not _REF.fullmatch(dataset_ref) or folder is None:
        raise TapeError("Unknown dataset reference")
    # Open a bounded regular file from the owner-approved private directory.
    path=Path(folder)/(dataset_ref+".json")
    if path.is_symlink() or not hasattr(os,"O_NOFOLLOW"):
        raise TapeError("Secure dataset open unavailable")
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as stream:
            meta=os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or not 1<=meta.st_size<=_MAX:
                raise TapeError("Dataset is not a bounded regular file")
            raw=stream.read(_MAX+1)
    except OSError:
        raise TapeError("Dataset not available") from None
    data=parse(raw)
    if data.digest!=dataset_ref:
        raise TapeError("Dataset digest mismatch")
    return data


def candles(data, market):
    ident(market)
    buckets=defaultdict(list)
    for q in data.quote_rows:
        if q.market==market:
            buckets[q.ts-q.ts%60].append(q.bid+q.ask)
    return [(b,v[0],max(v),min(v),v[-1],len(v)) for b,v in sorted(buckets.items())]
