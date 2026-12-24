"""Opt-in Toronto order-book realtime. No HTTP listener, MCP mutations or writes."""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack, asynccontextmanager, contextmanager
from dataclasses import dataclass
import json
import logging
import os
import re
import ssl
import stat
import sys
import threading
import time

from .sx_realtime import _book, _integer, _text, _verify_market_event
from .sx_toronto_runtime import _binding, _curl_get, _transport, load_read_env
from .sx_v3_read import ORIGIN, ReadError, SXV3Read, _finite, _unique

WSS = "wss://realtime.toronto.sx.bet/connection/websocket"
TOKEN_PATH = "/user/realtime-token-v3/api-key"
HASH = re.compile(r"0x[0-9a-f]{64}")
TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,8192}")
MAX_BOOKS = 32  # Local initial seed work/concurrency bound, not a provider quota.
MAX_WS = 1024 * 1024
MAX_STDIO_LINE = 4 * MAX_WS  # accommodates the structured and text copies of a bounded read
MAX_SKEW_MS = 5_000
BLOCKING_DRAIN_SECONDS = 40  # two bounded GETs per seed plus rate gate/cleanup


class FeedError(ValueError):
    pass


class FeedDenied(FeedError):
    """Stop rather than repeatedly contacting an unauthorized service."""


@dataclass
class Slot:
    event: str
    cursor: tuple | None = None
    fence: object = None
    book: object = None
    source: str | None = None
    valid_until: int = 0
    generation: object = None
    live_book: bool = False
    stream_baseline_needed: bool = False


def routes(values):
    result = {}
    for value in values:
        market, sep, event = value.partition("=")
        if not sep or not HASH.fullmatch(market) or market in result:
            raise FeedError("INVALID_BOOK_SELECTION")
        result[market] = _text(event)
    if not 1 <= len(result) <= MAX_BOOKS:
        raise FeedError("INVALID_BOOK_COUNT")
    return result


def _json(raw):
    try:
        if not isinstance(raw, (str, bytes)) or len(raw) > MAX_WS:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=_unique, parse_constant=_finite)
        if type(data) is dict:
            return data
    except (ValueError, RecursionError):
        pass
    raise FeedError("INVALID_FEED_JSON") from None


@dataclass(frozen=True)
class VerifiedRestSeed:
    """Raw REST book plus a separately verified catalog binding.

    REST market snapshots need not carry eventId. The original payload is
    never amended; a caller-supplied event alone is not evidence.
    """
    market: str
    event: str
    payload: dict


def _startup(config, request, selection):
    if type(selection) is not dict:
        raise FeedError("INVALID_BOOK_SELECTION")
    selection = routes(f"{market}={event}" for market, event in selection.items())
    options = _binding(config, request)  # checks the Toronto chain and exact owner
    account = options["account"].account
    reader = SXV3Read(options["profile"], public_transport=options["public_transport"],
                      account=account, scoped_transport=options["scoped_transport"],
                      scopes=options["scopes"])
    get = _transport(frozenset({TOKEN_PATH}), [threading.Lock(), 0.0, 0.0], request,
                     config.key)

    def get_token():
        status, body = get(ORIGIN + TOKEN_PATH, ())
        if status in (401, 403):
            raise FeedDenied("TOKEN_ENDPOINT_DENIED")
        if status != 200:
            raise FeedError("TOKEN_ENDPOINT_UNAVAILABLE")
        token = _json(body).get("token")
        if type(token) is not str or not TOKEN.fullmatch(token):
            raise FeedError("INVALID_FEED_TOKEN")
        return token

    def snapshot(market):
        if market not in selection:
            raise FeedDenied("UNAPPROVED_BOOK_SEED")
        event = selection[market]
        # The market snapshot is scoped by hash, not event. Establish the
        # hash-to-event relationship independently from official catalog on
        # every REST seed, including after reconnect. No invented eventId.
        try:
            _verify_market_event(reader, market, event)
        except ReadError as exc:
            # Only transport loss, throttling or server failure are retryable.
            # A structurally invalid catalog response cannot attest identity.
            if (exc.code == "TRANSPORT_FAILED" or exc.http_status == 429
                    or type(exc.http_status) is int and 500 <= exc.http_status <= 599):
                raise
            raise FeedDenied("MARKET_EVENT_BINDING_UNVERIFIED") from None
        except ValueError:
            raise FeedDenied("MARKET_EVENT_BINDING_UNVERIFIED") from None
        payload = reader.read("getMarketOrderbookSnapshotV3", account=account,
                              marketHash=market, showTakerPerspective=False)["data"]
        # Explicit mismatches still fail, including an explicit null eventId.
        # Full book/level/version validation remains in Feed._seed.
        if (type(payload) is not dict or payload.get("marketHash") != market
                or ("eventId" in payload and payload["eventId"] != event)):
            raise FeedDenied("REST_BOOK_SCOPE_UNVERIFIED")
        return VerifiedRestSeed(market, event, payload)

    return get_token, snapshot


def _open_socket():
    # Version and handshake integration tests pin this library's redirect hook.
    from websockets.asyncio.client import connect

    class NoRedirect(connect):
        def process_redirect(self, exc):
            return exc  # rejects even same-origin redirects / path changes

    if not hasattr(connect, "process_redirect"):
        raise FeedDenied("INCOMPATIBLE_WEBSOCKET")
    logger = logging.Logger("sx_toronto_private_transport", level=logging.CRITICAL + 1)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # Explicit Unix host trust, not SSL_CERT_FILE/SSL_CERT_DIR/SSLKEYLOGFILE.
    tls.load_verify_locations(cafile="/etc/ssl/certs/ca-certificates.crt")
    return NoRedirect(WSS, ssl=tls, proxy=None, logger=logger,
                      open_timeout=10, close_timeout=2, max_size=MAX_WS, max_queue=16,
                      compression=None, ping_interval=20, ping_timeout=15)


def _terminal_disconnect(code):
    # Centrifugo reserves these application-code intervals as no-reconnect.
    # An RFC 6455 policy violation is likewise never retried automatically.
    return type(code) is int and (code == 1008 or 3500 <= code < 4000
                                  or 4500 <= code < 5000)


def _terminal_socket_error(error):
    # One classification at the earliest observable boundary AND at the
    # production adapter boundary. Never reinterpret a definitive denial
    # as a retry merely because a later close raised or was cancelled.
    if isinstance(error, FeedDenied):
        return error
    if isinstance(error, ssl.SSLError):
        return FeedDenied("HANDSHAKE_TLS_ERROR")
    try:
        from websockets.exceptions import ConnectionClosed, InvalidStatus
    except ImportError:
        return None  # optional transport is not installed for offline fixtures
    if isinstance(error, InvalidStatus):
        status = error.response.status_code
        if 300 <= status < 400 or status in (401, 403):
            return FeedDenied("HANDSHAKE_REFUSED")
    if isinstance(error, ConnectionClosed) and error.rcvd is not None and _terminal_disconnect(error.rcvd.code):
        return FeedDenied("FEED_CLOSE_DENIED")
    return None


@asynccontextmanager
async def _production_socket():
    from websockets.exceptions import ConnectionClosed, InvalidStatus

    try:
        async with _open_socket() as ws:
            yield ws
    except (InvalidStatus, ssl.SSLError, ConnectionClosed) as err:
        terminal = _terminal_socket_error(err)
        if terminal is not None:
            raise terminal from None
        if isinstance(err, InvalidStatus):
            raise FeedError("HANDSHAKE_UNAVAILABLE") from None
        raise FeedError("FEED_CONNECTION_CLOSED") from None


class Feed:
    """Trusted local consumer. All methods except I/O callbacks run on one event loop.

    Each socket owns a new generation. Reconnect restores only the validated cursor
    and version fence in memory. An ACK alone cannot make any book queryable.
    """
    def __init__(self, selection, *, seed, token, socket, freshness_ms=30_000,
                 now=lambda: time.monotonic_ns() // 1_000_000,
                 wall=lambda: time.time_ns() // 1_000_000):
        self.slots = {market: Slot(event) for market, event in routes(
            f"{market}={event}" for market, event in selection.items()).items()}
        if type(freshness_ms) is not int or freshness_ms <= 0:
            raise ValueError("Invalid book freshness budget")
        self.seed, self.token, self.socket = seed, token, socket
        self.freshness, self.now, self.wall = freshness_ms, now, wall
        self.metrics = Counter()
        self.seed_serial = asyncio.Lock()
        self.generation = None
        self.callback_uncertain = False

    def observations(self):
        names = ("socket_connected", "authenticated", "subscriptions_ack", "rest_seed",
                 "transport_recovered_declared", "transport_recovered",
                 "transport_recovery_missed", "replayed_publications", "replayed_updates",
                 "stream_publications", "stream_valid_updates", "stream_updates",
                 "stream_baseline",
                 "cursor_duplicate", "stale_publications")
        return {**dict.fromkeys(names, 0), **self.metrics}

    def view(self, market):
        s = self.slots[market]
        if self.generation is None or s.generation is not self.generation:
            return "UNAVAILABLE", None
        if s.book is None or self.now() >= s.valid_until:
            return "STALE", None
        return s.source, s.book

    def _accept(self, s, book, origin, until):
        f = s.fence
        if f is not None and f.version == book.version and f.digest != book.digest:
            raise FeedError("CONFLICTING_BOOK")
        if f is not None and f.version > book.version:
            return False
        if origin == "STREAM" and f is not None and f.version == book.version:
            return False  # replay or duplicate cannot extend freshness
        s.fence = book
        s.book, s.source, s.valid_until = book, origin, until
        return True

    def _seed_replacement(self, s, b, generation):
        """Admit only a fresh, complete non-replay WS book after an unusable seed."""
        f = s.fence
        if f is None or f.version < b.version:
            s.fence, s.book, s.live_book = b, None, False
        if s.live_book and s.book is not None and self.now() < s.valid_until:
            s.generation = generation
            self.metrics["stream_baseline"] += 1
            self.metrics["stream_updates"] += 1
        else:
            s.stream_baseline_needed = True

    def _seed_failed(self, generation, disconnect, latch, metric):
        if generation is not self.generation:
            return
        self.metrics[metric] += 1
        if metric == "seed_denied":
            latch(FeedDenied("REST_SEED_DENIED"))
        disconnect.set()
        # Do not keep another book visible while the socket close is pending.
        self._hide()

    async def _seed(self, market, generation, disconnect, latch, call_blocking):
        callback_denied = False

        def seed_denied():
            nonlocal callback_denied
            callback_denied = True
            self._seed_failed(generation, disconnect, latch, "seed_denied")

        try:
            async with self.seed_serial:
                if disconnect.is_set() or generation is not self.generation:
                    return
                requested = self.now()
                payload = await call_blocking(self.seed, market, seed_denied=seed_denied)
            if disconnect.is_set() or generation is not self.generation:
                return
            s = self.slots[market]
            if type(payload) is VerifiedRestSeed:
                if (payload.market, payload.event) != (market, s.event):
                    raise FeedDenied("REST_BOOK_SCOPE_UNVERIFIED")
                payload = payload.payload
            elif type(payload) is not dict or payload.get("eventId") != s.event:
                # A fixture or custom callback without independent binding
                # cannot silently borrow the local operator's event id.
                raise FeedDenied("REST_BOOK_SCOPE_UNVERIFIED")
            b = _book(payload, market, s.event)
            f = s.fence
            if f is not None and f.version == b.version and f.digest != b.digest:
                raise FeedError("CONFLICTING_BOOK")
            if self.now() >= requested + self.freshness:
                self.metrics["stale_seed"] += 1
                self._seed_replacement(s, b, generation)
                return
            if not self._accept(s, b, "REST_SEED", requested + self.freshness):
                self.metrics["seed_older_than_fence"] += 1
                self._seed_replacement(s, b, generation)
                return
            s.generation, s.live_book = generation, False
            self.metrics["rest_seed"] += 1
        except FeedDenied:
            if not callback_denied:
                self._seed_failed(generation, disconnect, latch, "seed_denied")
        except ReadError as err:
            metric = ("seed_denied" if err.http_status in (401, 403) else
                      "seed_not_found" if err.http_status == 404 else "seed_failure")
            if not callback_denied:
                self._seed_failed(generation, disconnect, latch, metric)
        except (ValueError, OSError, TypeError):
            self._seed_failed(generation, disconnect, latch, "seed_failure")

    def _publication(self, market, pub, *, epoch, replay):
        s = self.slots[market]
        if (type(pub) is not dict or type(pub.get("data")) is not dict
                or pub["data"].get("eventId") != s.event):
            raise FeedError("WRONG_BOOK_SCOPE")
        offset = _integer(pub.get("offset"))
        b = _book(pub["data"], market, s.event)
        if (s.fence is not None and s.fence.version == b.version
                and s.fence.digest != b.digest):
            raise FeedError("CONFLICTING_BOOK")
        if s.cursor is None or epoch != s.cursor[0]:
            raise FeedError("WRONG_BOOK_EPOCH")
        if offset <= s.cursor[1]:
            self.metrics["cursor_duplicate"] += 1
            return
        if offset != s.cursor[1] + 1:
            raise FeedError("BOOK_CURSOR_GAP")
        tags = pub.get("tags")
        stamp = tags.get("publishedAt") if type(tags) is dict else None
        if type(stamp) is not str or not re.fullmatch(r"[0-9]{1,16}", stamp):
            raise FeedError("INVALID_PUBLICATION_TIME")
        received = self.now()
        age = self.wall() - int(stamp)
        if age < -MAX_SKEW_MS:
            raise FeedError("PUBLICATION_CLOCK_SKEW")
        self.metrics["replayed_publications" if replay else "stream_publications"] += 1
        self.metrics["publication_max_lag_ms"] = max(self.metrics["publication_max_lag_ms"], age)
        if age < self.freshness:
            if self._accept(s, b, "STREAM", received + self.freshness - max(0, age)):
                s.live_book = not replay
                if replay:
                    self.metrics["replayed_updates"] += 1
                else:
                    self.metrics["stream_valid_updates"] += 1
                    if s.stream_baseline_needed:
                        s.stream_baseline_needed = False
                        s.generation = self.generation
                        self.metrics["stream_baseline"] += 1
                    if s.generation is self.generation:
                        self.metrics["stream_updates"] += 1
        else:
            self.metrics["stale_publications"] += 1
            if s.fence is None or b.version > s.fence.version:
                s.fence, s.book, s.live_book = b, None, False  # never leave older data visible
        s.cursor = epoch, offset

    def _subscribed(self, market, result, resume, generation, disconnect, latch, call_blocking):
        if type(result) is not dict or result.get("recoverable") is not True:
            raise FeedError("RECOVERY_NOT_AVAILABLE")
        epoch, offset = _text(result.get("epoch")), _integer(result.get("offset", 0))
        pubs = result.get("publications", [])
        if type(pubs) is not list:
            raise FeedError("INVALID_RECOVERY")
        s = self.slots[market]
        if resume is not None and result.get("recovered") is True:
            if epoch != resume[0] or offset < resume[1]:
                raise FeedError("INVALID_RECOVERY_RANGE")
            self.metrics["transport_recovered_declared"] += 1
            for pub in pubs:
                self._publication(market, pub, epoch=epoch, replay=True)
            if s.cursor != (epoch, offset):
                raise FeedError("INCOMPLETE_RECOVERY_RANGE")
            self.metrics["transport_recovered"] += 1
        else:
            if pubs or result.get("recovered") is True:
                raise FeedError("UNSOLICITED_REPLAY")
            if resume is not None:
                self.metrics["transport_recovery_missed"] += 1
            s.cursor = epoch, offset
        self.metrics["subscriptions_ack"] += 1
        return asyncio.create_task(self._seed(market, generation, disconnect, latch, call_blocking))

    def _hide(self):
        for slot in self.slots.values():
            slot.book = slot.generation = slot.source = None
            slot.live_book = slot.stream_baseline_needed = False

    @asynccontextmanager
    async def _owned_socket(self, disconnect, latch):
        async with self.socket() as ws:
            try:
                yield ws
            except Exception as exc:
                # The production context manager translates transport errors
                # after unwind; classify using the same function before any
                # awaited close can mask the original exception.
                terminal = _terminal_socket_error(exc)
                if terminal is not None:
                    latch(terminal)
                raise
            finally:
                # The close handshake may wait; also fence in-flight REST results.
                disconnect.set()
                self._hide()

    async def session(self):
        if self.callback_uncertain:
            raise FeedDenied("BLOCKING_CALLBACK_OUTCOME_UNCERTAIN")
        if self.generation is not None:
            raise FeedError("SOCKET_ALREADY_OWNED")
        generation = self.generation = object()
        disconnect = asyncio.Event()
        terminal = asyncio.Event()
        terminal_reason = None
        seeds = []
        blocking_tasks = set()
        pending_receive = pending_stop = None

        def latch(reason):
            nonlocal terminal_reason
            if generation is not self.generation:
                return
            if not terminal.is_set():
                terminal_reason = reason
                terminal.set()
            disconnect.set()
            self._hide()

        async def observed_io(function, *args):
            # Capture observed transport exceptions in the child task itself,
            # before a parent await/cancellation or close can discard them.
            # Do not interpret an unprocessed successful recv frame here.
            try:
                return await function(*args)
            except Exception as exc:
                reason = _terminal_socket_error(exc)
                if reason is not None:
                    latch(reason)
                raise

        async def call_blocking(function, *args, seed_denied=None):
            async def worker():
                try:
                    return await asyncio.to_thread(function, *args)
                except Exception as exc:
                    if seed_denied is not None:
                        if isinstance(exc, FeedDenied) or (isinstance(exc, ReadError) and exc.http_status in (401, 403)):
                            seed_denied()
                    else:
                        reason = _terminal_socket_error(exc)
                        if reason is not None:
                            latch(reason)
                    raise
            # A cancelled waiter must not discard a callback result. Each
            # generation owns these bounded, shielded workers until drained.
            task = asyncio.create_task(worker())
            blocking_tasks.add(task)
            try:
                return await asyncio.shield(task)
            finally:
                if task.done():
                    # No retained completed token/payload in the task set.
                    if not task.cancelled():
                        task.exception()
                    blocking_tasks.discard(task)

        def check_stop():
            if terminal.is_set():
                raise terminal_reason
            if disconnect.is_set():
                raise FeedError("REST_SEED_FAILED")
        try:
            # Defensive order: obtain ephemeral token only after exact WSS handshake.
            async with self._owned_socket(disconnect, latch) as ws:
                token = await call_blocking(self.token)
                self.metrics["socket_connected"] += 1
                await asyncio.wait_for(observed_io(ws.send, json.dumps(
                    {"id": 1, "connect": {"token": token}})), timeout=10)
                del token
                deadline = asyncio.get_running_loop().time() + 15
                idle = 30
                pong = False
                await_ack = {1: None}
                channels = {}
                pending_stop = asyncio.create_task(disconnect.wait())
                while not disconnect.is_set():
                    check_stop()
                    if pending_receive is None:
                        pending_receive = asyncio.create_task(observed_io(ws.recv))
                    left = deadline - asyncio.get_running_loop().time()
                    done, _ = await asyncio.wait(
                        (pending_receive, pending_stop), timeout=max(0, min(left, idle)),
                        return_when=asyncio.FIRST_COMPLETED)
                    check_stop()
                    if pending_stop in done:
                        raise FeedError("REST_SEED_FAILED")
                    if pending_receive not in done:
                        raise FeedError("FEED_TIMEOUT_OR_REFRESH")
                    raw = pending_receive.result()
                    pending_receive = None
                    if type(raw) is not str or raw.count("\n") > 512:
                        raise FeedError("INVALID_FEED_FRAME")
                    for line in raw.split("\n"):
                        check_stop()
                        if not line:
                            continue
                        reply = _json(line)
                        if not reply:
                            if pong:
                                await asyncio.wait_for(observed_io(ws.send, "{}"), timeout=10)
                            # Centrifugo JSON server ping is not a book observation.
                            continue
                        ident = reply.get("id", 0)
                        if type(ident) is not int:
                            raise FeedError("INVALID_REPLY_ID")
                        if ident:
                            if ident not in await_ack:
                                raise FeedError("UNEXPECTED_REPLY")
                            item = await_ack.pop(ident)
                            error = reply.get("error")
                            if type(error) is dict:
                                if error.get("temporary") is True or error.get("code") == 109:
                                    raise FeedError("FEED_COMMAND_RETRY")
                                raise FeedDenied("FEED_COMMAND_DENIED")
                            if error is not None:
                                raise FeedError("INVALID_FEED_REPLY")
                            if item is None:
                                self._connect_result(reply)
                                connected = reply["connect"]
                                ping = connected.get("ping", 0)
                                pong = connected.get("pong") is True
                                if type(ping) is int and ping > 0:
                                    idle = min(ping + 10, 300)
                                else:
                                    idle = float("inf")  # native WebSocket keepalive remains on
                                self.metrics["authenticated"] += 1
                                for idx, (market, s) in enumerate(self.slots.items(), 2):
                                    check_stop()
                                    channel = f"orderbook_v3:{market}"
                                    sub = {"channel": channel, "recoverable": True}
                                    if s.cursor is not None:
                                        sub.update(recover=True, epoch=s.cursor[0], offset=s.cursor[1])
                                    await_ack[idx] = (channel, market, s.cursor)
                                    await asyncio.wait_for(observed_io(ws.send, json.dumps(
                                        {"id": idx, "subscribe": sub})), timeout=10)
                                    check_stop()
                                deadline = asyncio.get_running_loop().time() + 15
                                # Rotate instead of introducing additional token-bearing commands.
                                if connected.get("expires") is True:
                                    ttl = _integer(connected.get("ttl"))
                                    if ttl <= 5:
                                        raise FeedDenied("FEED_TOKEN_TTL_INVALID")
                                    refresh = asyncio.get_running_loop().time() + ttl - 5
                                else:
                                    refresh = float("inf")
                            else:
                                channel, market, resume = item
                                seeds.append(self._subscribed(
                                    market, reply.get("subscribe"), resume, generation, disconnect, latch, call_blocking))
                                channels[channel] = market
                                if not await_ack:
                                    deadline = refresh
                        else:
                            push = reply.get("push")
                            if type(push) is not dict:
                                raise FeedError("INVALID_PUSH")
                            if "disconnect" in push:
                                advice = push["disconnect"]
                                code = advice.get("code") if type(advice) is dict else None
                                if _terminal_disconnect(code) or type(code) is not int:
                                    raise FeedDenied("FEED_DISCONNECT_DENIED")
                                raise FeedError("FEED_DISCONNECTED")
                            channel = push.get("channel")
                            if "unsubscribe" in push:
                                advice = push["unsubscribe"]
                                code = advice.get("code") if type(advice) is dict else None
                                if (type(channel) is not str or channel not in channels
                                        or type(code) is not int or not 2500 <= code < 3000):
                                    # Stop the multiplexed feed rather than resubscribe
                                    # a terminally removed or unrecognized scope.
                                    raise FeedDenied("FEED_UNSUBSCRIBE_DENIED")
                                if code == 2502:  # provider invalidated subscription state
                                    self.slots[channels[channel]].cursor = None
                                raise FeedError("FEED_SUBSCRIPTION_RETRY")
                            if type(channel) is not str or channel not in channels or "pub" not in push:
                                raise FeedError("UNAPPROVED_PUSH")
                            market = channels[channel]
                            self._publication(market, push["pub"],
                                              epoch=self.slots[market].cursor[0], replay=False)
                # A stop during an awaited pong or send must not look like
                # normal session completion if the while condition has exited.
                check_stop()
        except FeedDenied as exc:
            # Includes denials from socket entry/exit outside the owned yield.
            latch(exc)
            raise
        finally:
            disconnect.set()
            self._hide()
            tasks = [t for t in (pending_receive, pending_stop, *seeds) if t is not None]
            for t in tasks:
                t.cancel()
            try:
                await asyncio.gather(*tasks, return_exceptions=True)
                if blocking_tasks:
                    _, pending = await asyncio.wait(blocking_tasks, timeout=BLOCKING_DRAIN_SECONDS)
                    if pending:
                        self.callback_uncertain = True
                        latch(FeedDenied("BLOCKING_CALLBACK_OUTCOME_UNCERTAIN"))
                        for task in pending:
                            task.cancel()
                    await asyncio.gather(*blocking_tasks, return_exceptions=True)
            finally:
                # If cleanup itself is interrupted, an outstanding blocking
                # callback cannot be treated as known or permit a reconnect.
                if any(not task.done() for task in blocking_tasks):
                    self.callback_uncertain = True
                    latch(FeedDenied("BLOCKING_CALLBACK_OUTCOME_UNCERTAIN"))
                    for task in blocking_tasks:
                        if not task.done():
                            task.cancel()
                self.generation = None
                self._hide()
                if terminal.is_set():
                    raise terminal_reason from None

    @staticmethod
    def _connect_result(reply):
        result = reply.get("connect")
        if type(result) is not dict or type(result.get("client")) is not str or not result["client"]:
            raise FeedError("INVALID_CONNECT_RESULT")
        if result.get("subs"):
            raise FeedDenied("UNAPPROVED_SERVER_SUBSCRIPTIONS")

    async def run(self, report):
        delay = 5
        while True:
            prior = self.metrics["rest_seed"]
            try:
                await self.session()
                raise FeedError("UNEXPECTED_SESSION_RETURN")
            except FeedDenied:
                report("DENIED", self.observations())
                return 2
            except Exception:
                # The remote payload and exception objects are deliberately not logged.
                report("RECONNECTING", self.observations())
                await asyncio.sleep(delay)
                delay = 5 if self.metrics["rest_seed"] > prior else min(delay * 2, 60)


def _book_server(feed, selection):
    """Local STDIO book view: same loop and schema, no client-side subscription."""
    from ..mcp import sdk_compat
    from ..mcp.registry import Registry
    from .sx_mcp import BOOK, _book_contract, _book_response

    if type(feed) is not Feed or type(selection) is not dict:
        raise FeedDenied("INVALID_BOOK_BINDING")
    selected = routes(f"{market}={event}" for market, event in selection.items())
    if {market: slot.event for market, slot in feed.slots.items()} != selected:
        raise FeedDenied("INVALID_BOOK_BINDING")

    def view(market_hash):
        if (market_hash not in selected or market_hash not in feed.slots
                or feed.slots[market_hash].event != selected[market_hash]):
            raise ValueError("SX_BOOK_OUT_OF_SCOPE")
        status, data = feed.view(market_hash)
        if status not in {"REST_SEED", "STREAM", "STALE", "UNAVAILABLE"} or (
                (status in {"REST_SEED", "STREAM"}) != (data is not None)):
            raise ValueError("SX_BOOK_UNAVAILABLE")
        return _book_response(status, data)

    registry = Registry([_book_contract()], {BOOK: view}, scopes={BOOK: "sx_market_data"})
    server = sdk_compat.new_server("simmer-master-sx-toronto-realtime-view")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return registry.tools()

    @sdk_compat.register_call_tool(server, validate_input=False, read_only=True)
    async def call_tool(name, arguments):
        if not registry.accepts(name, "inputSchema", arguments):
            raise ValueError("SX_BOOK_UNAVAILABLE_OR_INVALID_INPUT")
        try:
            result = registry.dispatch[name](**arguments)
        except Exception:
            raise ValueError("SX_BOOK_UNAVAILABLE_OR_INVALID_INPUT") from None
        if not registry.accepts(name, "outputSchema", result):
            raise ValueError("SX_BOOK_UNAVAILABLE_OR_INVALID_INPUT")
        return result

    return server


class _WireInput:
    """The SDK owns parsing; this adapter only reads bounded UTF-8 lines."""
    def __init__(self, fd):
        self.fd = fd
        self.pending = bytearray()

    def __aiter__(self):
        return self

    async def __anext__(self):
        import anyio
        while True:
            end = self.pending.find(b"\n")
            if end >= 0:
                if end > MAX_STDIO_LINE:
                    raise FeedError("STDIO_FRAME_LIMIT")
                line = bytes(self.pending[:end + 1])
                del self.pending[:end + 1]
                return line.decode("utf-8", errors="replace")
            if len(self.pending) > MAX_STDIO_LINE:
                raise FeedError("STDIO_FRAME_LIMIT")
            try:
                block = os.read(self.fd, 65536)
            except BlockingIOError:
                await anyio.wait_readable(self.fd)
                continue
            if not block:
                if self.pending:
                    raise FeedError("STDIO_INCOMPLETE_FRAME")
                raise StopAsyncIteration
            self.pending.extend(block)
            # Even a perpetually readable pipe must yield to cancellation.
            await anyio.lowlevel.checkpoint()


class _WireOutput:
    def __init__(self, fd):
        self.fd = fd

    async def write(self, text):
        import anyio
        raw = text.encode("utf-8")
        if len(raw) > MAX_STDIO_LINE:
            raise FeedError("STDIO_FRAME_LIMIT")
        remaining = memoryview(raw)
        while remaining:
            try:
                written = os.write(self.fd, remaining)
            except BlockingIOError:
                await anyio.wait_writable(self.fd)
                continue
            if not written:
                raise FeedError("STDIO_WRITE_FAILED")
            remaining = remaining[written:]
            await anyio.lowlevel.checkpoint()
        return len(text)

    async def flush(self):
        pass  # os.write has no buffered file object to flush


def _stdio_pipe_check():
    import fcntl  # this explicit STDIO mode supports Linux directional pipes

    rd, wr, err = (os.fstat(fd) for fd in (0, 1, 2))
    read_mode = fcntl.fcntl(0, fcntl.F_GETFL) & os.O_ACCMODE
    write_mode = fcntl.fcntl(1, fcntl.F_GETFL) & os.O_ACCMODE
    if (not stat.S_ISFIFO(rd.st_mode) or not stat.S_ISFIFO(wr.st_mode)
            or read_mode != os.O_RDONLY or write_mode != os.O_WRONLY
            or (rd.st_dev, rd.st_ino) == (wr.st_dev, wr.st_ino)
            or (wr.st_dev, wr.st_ino) == (err.st_dev, err.st_ino)):
        raise FeedDenied("STDIO_PIPES_REQUIRED")


def _restore_wire(fd, saved, blocking):
    try:
        os.set_blocking(saved, blocking)
    finally:
        os.dup2(saved, fd)


@contextmanager
def _wire_pipes():
    # The explicit CLI owns these two standard pipes. Keep the SDK's
    # separation of protocol bytes from accidental handler/child stdio,
    # but never fall back to a blocking file or leave an abandoned thread.
    _stdio_pipe_check()
    with ExitStack() as cleanup:
        saved = []
        for fd in (0, 1):
            copy = os.dup(fd)
            cleanup.callback(os.close, copy)
            blocking = os.get_blocking(copy)
            cleanup.callback(_restore_wire, fd, copy, blocking)
            os.set_blocking(copy, False)
            saved.append(copy)
        null = os.open(os.devnull, os.O_RDWR)
        cleanup.callback(os.close, null)
        os.dup2(null, 0)
        os.dup2(null, 1)
        logger = logging.getLogger("mcp.server.stdio")
        cleanup.callback(setattr, logger, "disabled", logger.disabled)
        logger.disabled = True  # do not log untrusted malformed request IDs
        yield _WireInput(saved[0]), _WireOutput(saved[1])


async def _serve_mcp(server):
    from mcp.server.stdio import stdio_server

    with _wire_pipes() as (stdin, stdout):
        # Explicit asynchronous pipe adapters: the pinned SDK still owns JSON
        # RPC validation, framing semantics, context streams, and negotiation.
        async with stdio_server(stdin=stdin, stdout=stdout) as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())


async def _mcp_service(feed, server, *, serve=None):
    # Both Feed.view and socket lifecycle run on this one event loop. The
    # sole MCP handler is a bounded in-memory read; it never waits on I/O.
    if serve is None:
        serve = _serve_mcp
    collector = asyncio.create_task(feed.run(lambda *_: None))
    client = asyncio.create_task(serve(server))
    result = 2
    try:
        done, _ = await asyncio.wait((collector, client), return_when=asyncio.FIRST_COMPLETED)
        if collector not in done:
            client.result()
            result = 0
        # Any collector return (even normal) stops the companion server.
    except Exception:
        result = 2  # no raw exception or stdout diagnostics on the MCP transport
    finally:
        for task in (collector, client):
            if not task.done():
                task.cancel()
        outcomes = await asyncio.gather(collector, client, return_exceptions=True)
        # A latched terminal feed failure may surface only during cancellation
        # of an in-progress close. Do not mask it as a clean client shutdown.
        if not isinstance(outcomes[0], asyncio.CancelledError):
            result = 2
        if isinstance(outcomes[1], BaseException) and not isinstance(outcomes[1], asyncio.CancelledError):
            result = 2
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--read-env", required=True)
    parser.add_argument("--book", action="append", required=True, metavar="MARKETHASH=EVENTID")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observe-seconds", type=int, choices=range(5, 3601),
                      metavar="5..3600", help="Stop a bounded local observation")
    mode.add_argument("--mcp-stdio", action="store_true", help="Local read-only MCP view of the selected books")
    args = parser.parse_args(argv)
    try:
        selection = routes(args.book)
        import websockets
        if websockets.__version__ != "16.0":
            raise FeedDenied("INCOMPATIBLE_WEBSOCKET")
        config = load_read_env(args.read_env)
        if args.mcp_stdio:
            if config.proxy_address is None:
                raise FeedDenied("OWNER_PIN_REQUIRED")
            _stdio_pipe_check()
        token, seed = _startup(config, _curl_get, selection)
        feed = Feed(selection, seed=seed, token=token, socket=_production_socket)
        server = _book_server(feed, selection) if args.mcp_stdio else None
    except (ImportError, ValueError, OSError):
        print("SX_TORONTO_REALTIME_STARTUP_BLOCKED", file=sys.stderr)
        return 2

    if server is not None:
        try:
            return asyncio.run(_mcp_service(feed, server))
        except KeyboardInterrupt:
            return 0

    def report(status, metrics):
        print(json.dumps({"status": status, **metrics}, sort_keys=True), flush=True)

    try:
        async def service():
            async def monitor():
                while True:
                    await asyncio.sleep(30)
                    views = Counter(feed.view(market)[0] for market in feed.slots)
                    report("LOCAL_OBSERVATION", {**feed.observations(), "books": dict(views)})
            monitor_task = asyncio.create_task(monitor())
            try:
                if args.observe_seconds is None:
                    return await feed.run(report)
                try:
                    return await asyncio.wait_for(feed.run(report), args.observe_seconds)
                except TimeoutError:
                    report("OBSERVATION_ENDED", feed.observations())
                    return 0
            finally:
                monitor_task.cancel()
                await asyncio.gather(monitor_task, return_exceptions=True)

        return asyncio.run(service())
    except KeyboardInterrupt:
        report("STOPPED", feed.observations())
        return 0


if __name__ == "__main__":
    sys.exit(main())
