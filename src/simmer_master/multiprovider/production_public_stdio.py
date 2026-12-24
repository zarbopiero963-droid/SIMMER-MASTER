"""Private P2 public production data MCP; explicitly select one profile.

No keys, HTTP listener, write tools, account binding or execution eligibility.
"""
import argparse
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
import re
from time import monotonic
from uuid import uuid4

import jsonschema
from mcp import types
from mcp.server.stdio import stdio_server

from simmer_master.mcp import sdk_compat
from . import production_public as p2
from . import kalshi_public as kalshi
from . import polymarket_public as poly
from .core import Market
from .sx_mcp import _query_schema, _wire

MAX_CURSORS = 128
CURSOR_TTL = 900
MAX_OUTPUT = 2 * 1024 * 1024
MAX_TRACKED_STATE_BYTES = 16 * 1024 * 1024
_SELECT = {p.provider: p for p in (p2.SX_MAINNET, p2.SIMMER_PRODUCTION,
                                   poly.PRODUCTION_PUBLIC, kalshi.PRODUCTION_PUBLIC)}
_CURSOR = {"type":"string","pattern":"^[a-f0-9]{32}$"}
_CONDITION = {"type":"string","pattern":"^0x[0-9a-fA-F]{64}$"}
_ASSET = {"type":"string","pattern":"^[1-9][0-9]{0,77}$"}
_VERSION = {"enum":["v1","v2"]}
_LIMIT = {"type":"integer","minimum":1,"maximum":poly.MAX_PAGE}


def _schema(properties, required=()):
    return {"type":"object","properties":deepcopy(properties),"required":list(required),
            "additionalProperties":False}


def _definitions(profile):
    if profile == p2.SX_MAINNET:
        for op, (_, _, spec, _, _) in p2.SX_PUBLIC.items():
            properties = {k:_query_schema(kind,rules) for k,(kind,_,rules) in spec.items()
                          if k not in {"paginationKey","nextKey"}}
            if op in {"getActiveMarkets","getPublicTradesV3"}:
                properties["cursor"] = _CURSOR
            yield op, _schema(properties,[k for k,(_,required,_) in spec.items() if required])
    elif profile == kalshi.PRODUCTION_PUBLIC:
        for op, (_, spec, _) in kalshi.ROUTES.items():
            properties = {}
            for k,(loc,kind,rules) in spec.items():
                schema={"type":kind}
                if k=="cursor":
                    schema=_CURSOR
                else:
                    schema.update({r:v for r,v in rules.items() if r in {"minimum","maximum","enum","default"}})
                    if kind=="string":
                        schema["maxLength"]=8192
                    if loc=="path":
                        schema["pattern"]="^[A-Za-z0-9][A-Za-z0-9_.-]{0,255}$"
                properties[k]=schema
            # Existing contract accepts explicit empty market status as well.
            if op=="GetMarkets":
                properties["status"]["enum"]=[*properties["status"]["enum"],""]
            yield op,_schema(properties,[k for k,(loc,_,_) in spec.items() if loc=="path"])
    elif profile == poly.PRODUCTION_PUBLIC:
        yield "events",_schema({"version":_VERSION,"closed":{"type":"boolean"},"limit":_LIMIT,"cursor":_CURSOR})
        yield "markets",_schema({"version":_VERSION,"closed":{"anyOf":[{"type":"boolean"},{"const":"any"}]},
                                 "condition":_CONDITION,"limit":_LIMIT,"cursor":_CURSOR})
        inst={"version":_VERSION,"condition":_CONDITION,"asset_id":_ASSET}
        yield "book",_schema(inst,inst.keys())
        yield "price",_schema({**inst,"side":{"enum":["BUY","SELL"]}},[*inst,"side"])
        yield "trades",_schema({"condition":_CONDITION,"limit":_LIMIT,"cursor":_CURSOR},["condition"])
        yield "resolution",_schema({"condition":_CONDITION},["condition"])
    elif profile == p2.SIMMER_PRODUCTION:
        yield "health",_schema({})


def _name(provider, op):
    return "sm_prod_public_"+provider+"_"+re.sub(r"(?<=[a-z0-9])(?=[A-Z])","_",op).lower()


def _err(code):
    return types.CallToolResult(isError=True,content=[types.TextContent(type="text",text=code)])


def _project(value):
    if type(value) is Market:
        return {"provider":value.key.profile.provider,"environment":value.key.profile.environment.value,
                "native_id":value.key.native_id,"title":value.title,
                "outcomes":[{"native_id":v.native_id,"label":v.label} for v in value.outcomes]}
    if type(value) is dict:
        return {k:_project(v) for k,v in value.items()}
    if type(value) in (tuple,list):
        return [_project(x) for x in value]
    return value


def _page_ids(profile,op,data):
    if profile==kalshi.PRODUCTION_PUBLIC:
        fields={"GetEvents":("events","event_ticker"),"GetMarkets":("markets","ticker"),
                "GetTrades":("trades","trade_id")}
    elif profile==poly.PRODUCTION_PUBLIC:
        fields={"events":("events","id"),"markets":("markets","id")}
    else:
        # SX direct reader already tracks its documented traversal IDs.
        return frozenset()
    if op not in fields:return frozenset()
    rows,key=fields[op]
    return frozenset(sha256(row[key].encode()).digest() for row in data[rows])


def _cursor_cost(entry):
    cursor,_,tokens,ids=entry
    # Conservative per-entry bound including duplicated persistent sets.
    return 4096+128*(len(tokens)+len(ids)+len(getattr(cursor,"seen_tokens",()))
                      +len(getattr(cursor,"seen_ids",())))


def build_server(reader):
    readers={p2.SXMainnetPublicRead:p2.SX_MAINNET, p2.SimmerProductionPublicRead:p2.SIMMER_PRODUCTION,
             p2.KalshiProductionPublicRead:kalshi.PRODUCTION_PUBLIC,
             poly.PolymarketProductionPublicRead:poly.PRODUCTION_PUBLIC}
    profile=readers.get(type(reader))
    if profile is None or reader.profile != profile:
        raise ValueError("PRODUCTION_PROFILE_NOT_ENABLED")
    schemas={_name(profile.provider,op):(op,schema) for op,schema in _definitions(profile)}
    server=sdk_compat.new_server("simmer-master-production-public-"+profile.provider)
    cursors={}
    lock=asyncio.Lock()
    retry_until=0.0

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return [types.Tool(name=name,description=f"{profile.provider} production public read: {op}. "
                           "No account, execution or production certification.",
                           inputSchema=deepcopy(schema),annotations=types.ToolAnnotations(
                               readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=True))
                for name,(op,schema) in schemas.items()]

    def read(op,args):
        if profile == poly.PRODUCTION_PUBLIC and op in {"book","price"}:
            # Resolve identity from a fresh provider catalog observation, not an
            # arbitrary client-authored Market or PAPER snapshot. No auto-page.
            condition,version=args.pop("condition"),args.pop("version")
            found=reader.read("markets",version=version,closed="any",condition=condition)
            rows=found.data["markets"]
            if found.cursor is not None or len(rows)!=1 or "market" not in rows[0]:
                raise p2.ReadError("INSTRUMENT_IDENTITY_UNPROVEN")
            args["market"]=rows[0]["market"]
        return reader.read(op,**args)

    @sdk_compat.register_call_tool(server,validate_input=False)
    async def call(name,args):
        nonlocal retry_until
        if name not in schemas or type(args) is not dict:
            return _err("PRODUCTION_PUBLIC_DENIED")
        op,schema=schemas[name]
        try:
            jsonschema.validate(args,schema)
        except (jsonschema.ValidationError,TypeError,ValueError):
            return _err("INVALID_PARAMETERS")
        # Serialized single process, no automatic retries or provider fallback.
        # The in-flight GET may finish if the client drops; no state mutation.
        async with lock:
            now=monotonic()
            if now<retry_until:
                return _err("PROVIDER_RATE_LIMIT")
            for key,entry in tuple(cursors.items()):
                if entry[1]<=now:
                    del cursors[key]
            args=dict(args)
            old=args.get("cursor")
            seen_tokens=seen_ids=frozenset()
            if old is not None:
                if old not in cursors:
                    return _err("CURSOR_SCOPE_DENIED")
                cursor,_,seen_tokens,seen_ids=cursors[old]
                if cursor.operation!=op or cursor.profile!=profile:
                    return _err("CURSOR_SCOPE_DENIED")
                args["cursor"]=cursor
            try:
                # Synchronous bounded reads under the lock: no second request
                # starts while a cancelled tool's read remains in flight.
                snap=read(op,args)
                if snap.profile!=profile:
                    raise p2.ReadError("PROFILE_MISMATCH")
                data=snap.data
                if profile==p2.SX_MAINNET and type(data) is dict:
                    data={k:v for k,v in data.items() if k!="nextKey"}
                next_id=None
                new_entry=None
                ids=_page_ids(profile,op,data)
                if seen_ids & ids:
                    return _err("TRAVERSAL_DUPLICATE_ID")
                if len(seen_ids)+len(ids)>p2.MAX_TRAVERSAL_IDS:
                    return _err("TRAVERSAL_LIMIT_INCOMPLETE")
                seen_ids=seen_ids|ids
                if snap.cursor is not None:
                    digest=sha256(snap.cursor.token.encode()).digest()
                    if digest in seen_tokens:
                        return _err("TRAVERSAL_CURSOR_CYCLE")
                    if len(seen_tokens)>=p2.MAX_TRAVERSAL_TOKENS:
                        return _err("TRAVERSAL_LIMIT_INCOMPLETE")
                    next_id=uuid4().hex
                    new_entry=(snap.cursor,monotonic()+CURSOR_TTL,seen_tokens|{digest},seen_ids)
                    if _cursor_cost(new_entry)+(_cursor_cost(cursors[old]) if old else 0)>MAX_TRACKED_STATE_BYTES:
                        return _err("TRAVERSAL_LIMIT_INCOMPLETE")
                result={"provider":profile.provider,"environment":"LIVE","operation":op,
                        "source":snap.source,"received_at":snap.received_at.isoformat(),
                        "execution":"DISABLED","certification":"NOT_RUN",
                        "data":_wire(_project(data)),"next_cursor":next_id,
                        "coverage":"NON_ATOMIC_PROVIDER_PAGE; NOT_COMPLETE_SNAPSHOT",
                        "filter_evidence":dict(getattr(snap,"filter_evidence",()))}
                if len(json.dumps(result,ensure_ascii=True).encode())>MAX_OUTPUT:
                    return _err("RESULT_TOO_LARGE_REDUCE_PAGE")
                # A lone surrogate survives JSON escapes but not the UTF-8
                # STDIO frame, where it would end the process: refuse it here.
                json.dumps(result,ensure_ascii=False).encode()
                if next_id is not None:
                    # Preserve the input cursor for a lost-response retry.
                    # Evict only the least recently used *other* handle; a
                    # sequential walk is never limited to MAX_CURSORS pages.
                    if old is not None:
                        cursors[old]=cursors.pop(old)
                    while (len(cursors)>=MAX_CURSORS or sum(_cursor_cost(v) for v in cursors.values())
                           +_cursor_cost(new_entry)>MAX_TRACKED_STATE_BYTES):
                        victim=next((key for key in cursors if key!=old),None)
                        if victim is None:
                            return _err("TRAVERSAL_LIMIT_INCOMPLETE")
                        del cursors[victim]
                    cursors[next_id]=new_entry
                return result
            except (p2.ReadError,poly.ReadError,kalshi.ReadError) as e:
                if e.http_status==429:
                    retry_until=monotonic()+max(60.0,e.retry_after)
                return _err(e.code)
            except (ValueError,TypeError,KeyError,RecursionError,OverflowError):
                return _err("INVALID_RESPONSE")
    delegate=sdk_compat.call_tool_delegate(server)
    async def dispatch(ctx,params):
        if params.name not in schemas:
            return _err("PRODUCTION_PUBLIC_DENIED")
        return await delegate(ctx,params)
    sdk_compat.set_call_tool_delegate(server,dispatch)
    return server


async def _serve(reader):
    server=build_server(reader)
    async with stdio_server() as (r,w):
        await server.run(r,w,server.create_initialization_options())


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--production-public-read",required=True,choices=sorted(_SELECT))
    args=cli.parse_args(argv)
    asyncio.run(_serve(p2.direct_reader(_SELECT[args.production_public_read])))


if __name__=="__main__":
    main()
