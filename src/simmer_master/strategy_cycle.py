"""Finite local scheduling loop over explicitly synthetic snapshots.

No provider connector, MCP, activation, order, dispatch, or money mutation.
The local caller owns the clock, source, grant, stop signal, and consumption
of non-executable cycle reports. Missing input never creates a fill.
"""

import json
import re
import time
from dataclasses import dataclass
from datetime import timedelta

from .events.collector import Stream
from .events.collector_recovery import RestartableCollector
from .multiprovider.core import Environment, Profile
from .replay.strategy_rules import compile_replay_strategy
from .strategy_rules import content_sha256
from .strategy_scheduler import (
    OfflineScheduler, ScheduleError, SyntheticFrame, _EPOCH, _FIELDS, _identifier, _quote_inputs, _time,
)


def _unique_json_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ScheduleError("Duplicate key in recipe")
    return result


def _recipe(raw):
    return json.loads(raw, object_pairs_hook=_unique_json_object)


@dataclass(frozen=True)
class SyntheticQuote:
    frame: SyntheticFrame
    fields: tuple[tuple[str, int], ...]

    def __post_init__(self):
        if type(self.frame) is not SyntheticFrame or type(self.fields) is not tuple:
            raise ScheduleError("Expected a synthetic quote")
        if any(type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str
               for pair in self.fields):
            raise ScheduleError("Invalid synthetic fields")
        values = dict(self.fields)
        if len(values) != len(self.fields):
            raise ScheduleError("Duplicate synthetic field")
        _quote_inputs(values)


@dataclass(frozen=True)
class CycleJob:
    strategy: str
    revision: int
    market: str
    grant_id: str
    recipe_json: str

    def __post_init__(self):
        for value in (self.strategy, self.market, self.grant_id):
            _identifier(value)
        if _time(self.revision) == 0:
            raise ScheduleError("Invalid revision")
        if type(self.recipe_json) is not str or len(self.recipe_json) > 65536:
            raise ScheduleError("Invalid recipe encoding")
        try:
            market, _ = compile_replay_strategy(_recipe(self.recipe_json))
            if market != self.market:
                raise ScheduleError("Recipe market differs from job")
        except (ValueError, TypeError, RecursionError) as exc:
            raise ScheduleError("Invalid synthetic recipe") from exc


class SyntheticCollectorSource:
    """Bridge the restartable collector to T1 only for local FIXTURE streams.

    A single timestamp is representable by SyntheticFrame. Do not equate
    unrelated delta source times, fabricate freshness or claim gapless replay
    after a collector restart. This is only an offline integration seam.
    """

    def __init__(self, collector, streams):
        if type(collector) is not RestartableCollector or type(streams) is not tuple:
            raise ScheduleError("Expected restartable local collector and explicit streams")
        if any(type(s) is not Stream or s.market.profile != Profile("local", Environment.FIXTURE)
               for s in streams):
            raise ScheduleError("Only local FIXTURE collector streams are admitted")
        markets = [_identifier(s.market.native_id) for s in streams]
        if len(set(markets)) != len(markets):
            raise ScheduleError("Ambiguous fixture stream for market")
        self._collector = collector
        self._streams = streams

    def __call__(self, at_ms):
        now = _EPOCH + timedelta(milliseconds=_time(at_ms))
        quotes = []
        for stream in self._streams:
            view = self._collector.read(stream, now=now)
            if (view.status != "fresh" or view.continuity != "no_gap_observed" or
                    view.source_at is None or view.oldest_source_at is None or view.sequence is None):
                continue
            observed = view.source_at - _EPOCH
            if observed < timedelta() or observed.microseconds % 1000:
                # A nonrepresentable source instant must not be rounded forward.
                continue
            source_ms = observed // timedelta(milliseconds=1)
            fields = tuple((name, value) for name, value in view.values if name in _FIELDS)
            timestamps = dict(view.field_source_at)
            if not fields or any(timestamps.get(name) != view.source_at for name, _ in fields):
                continue
            if any(type(value) is not str or re.fullmatch(r"0|[1-9][0-9]{0,12}", value) is None
                   for _, value in fields):
                continue
            values = tuple((name, int(value)) for name, value in fields)
            # Original source time and sequence, never the polling time.
            sample_id = content_sha256(["local-fixture-view-v1", stream.market.native_id,
                                        stream.feed, stream.transport.value, view.sequence,
                                        source_ms, fields])
            try:
                # The collector uses the oldest field (even one not consumed
                # by T1). Preserve its exclusive expiry rather than weakening
                # freshness to a potentially longer scheduler max_age.
                expiry = view.oldest_source_at - _EPOCH + self._collector.max_age
                expires_ms = (expiry + timedelta(microseconds=999)) // timedelta(milliseconds=1)
                quotes.append(SyntheticQuote(SyntheticFrame(stream.market.native_id, source_ms,
                                                             sample_id, expires_ms), values))
            except (ScheduleError, OverflowError):
                # Invalid numeric/book data is absent, not a synthetic zero.
                continue
        return tuple(quotes)


class OfflineCycle:
    """No implicit enablement or grants; run on a trusted local synthetic source."""

    def __init__(self, scheduler, jobs):
        if type(scheduler) is not OfflineScheduler:
            raise ScheduleError("Expected local offline scheduler")
        if type(jobs) is not tuple or any(type(job) is not CycleJob for job in jobs):
            raise ScheduleError("Expected immutable cycle jobs")
        if len({job.strategy for job in jobs}) != len(jobs):
            raise ScheduleError("Duplicate strategy in cycle")
        self._scheduler = scheduler
        self._jobs = jobs

    def step(self, at_ms, quotes, *, stop=None):
        """Use one sample per market for all strategies, with no executable result."""
        at_ms = _time(at_ms)
        if type(quotes) is not tuple or any(type(quote) is not SyntheticQuote for quote in quotes):
            raise ScheduleError("Expected immutable synthetic snapshot")
        by_market = {quote.frame.market: quote for quote in quotes}
        if len(by_market) != len(quotes):
            raise ScheduleError("Duplicate synthetic market")
        results = []
        gate = self._scheduler.observe_clock(at_ms)
        if stop is not None and stop.is_set():
            return {"status": "STOPPED", "at_ms": at_ms, "results": results, "executable": False}
        if gate == "READY":
            for job in self._jobs:
                if stop is not None and stop.is_set():
                    gate = "STOPPED"
                    break
                quote = by_market.get(job.market)
                if quote is None:
                    result = {"status": "NO_FRAME"}
                else:
                    result = self._scheduler.admit(
                        strategy=job.strategy, revision=job.revision, grant_id=job.grant_id,
                        at_ms=at_ms, frame=quote.frame, recipe=_recipe(job.recipe_json),
                        quotes=dict(quote.fields))
                results.append({"strategy": job.strategy, "revision": job.revision, "result": result})
                if result["status"] in {"DISABLED", "CLOCK_REGRESSION"}:
                    gate = result["status"]
                    break
        return {"status": gate, "at_ms": at_ms, "results": results, "executable": False}

    def run(self, source, *, stop, until_ms, poll_ms, clock_ms=None):
        """Yield one report per live iteration of the local test loop.

        Re-read the clock after collection. Do not catch up missed slots, reset
        the stop event, automatically retry a failing source, or activate grants.
        The source must be a local synthetic producer, never a provider adapter.
        """
        deadline = _time(until_ms)
        if _time(poll_ms) == 0:
            raise ScheduleError("Expected positive interval")
        clock = clock_ms if clock_ms is not None else lambda: time.time_ns() // 1_000_000
        while not stop.is_set():
            now = _time(clock())
            # Every observed instant is fenced before a cutoff or stop return.
            gate = self._scheduler.observe_clock(now)
            if now >= deadline:
                return
            if gate != "READY":
                yield {"status": gate, "at_ms": now, "results": [], "executable": False}
                return
            quotes = source(now)
            now = _time(clock())
            gate = self._scheduler.observe_clock(now)
            if now >= deadline or stop.is_set():
                return
            if gate != "READY":
                yield {"status": gate, "at_ms": now, "results": [], "executable": False}
                return
            report = self.step(now, quotes, stop=stop)
            yield report
            if report["status"] != "READY":
                return
            now = _time(clock())
            gate = self._scheduler.observe_clock(now)
            remaining = deadline - now
            if remaining <= 0 or stop.is_set():
                return
            if gate != "READY":
                yield {"status": gate, "at_ms": now, "results": [], "executable": False}
                return
            if stop.wait(min(poll_ms, remaining) / 1000):
                return
