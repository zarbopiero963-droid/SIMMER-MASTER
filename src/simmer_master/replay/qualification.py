"""Reproducible, versioned offline backtest with a predeclared comparison log."""

from dataclasses import replace
import json

from ..operator_policy import OperatorPolicy
from .backtest import replay
from .experiments import MAX_WINDOW_SECONDS, _digest
from .tapes import TapeError, _SAMPLE_SHA256, bounded, load, strict

MODEL = "r101-fixed-signal-adverse-bps-v1"
MAX_MANIFEST = 256 * 1024
EXPECTED_FIELDS = {
    "outcomes", "positions", "ending_cash_micros", "open_mark_micros",
    "fees_micros", "slippage_micros", "gross_pnl_micros", "net_pnl_micros",
}


def qualify(raw, *, folder=None, policy=None):
    """Compare one offline run to predeclared JSON expectations; never place orders."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_MANIFEST:
        raise TapeError("Qualification manifest size out of bounds")
    try:
        manifest = json.loads(raw, object_pairs_hook=strict)
    except (ValueError, RecursionError):
        raise TapeError("Invalid qualification JSON") from None
    if (type(manifest) is not dict or set(manifest) != {
        "version", "tape_sha256", "start_epoch_s", "end_epoch_s",
        "fee_bps", "slippage_bps", "expected",
    } or type(manifest["version"]) is not int or manifest["version"] != 1):
        raise TapeError("Unknown qualification manifest fields or version")
    window = MAX_WINDOW_SECONDS
    if policy is not None:
        if type(policy) is not OperatorPolicy:
            raise TapeError("Expected a validated, local operator policy")
        window = policy.ceiling("replay_window_seconds", base=window, module="replay",
                                operation="replay.compare")
    start = bounded(manifest["start_epoch_s"], 1, 4_102_444_799)
    end = bounded(manifest["end_epoch_s"], start + 1,
                  min(4_102_444_800, start + window))
    fee = bounded(manifest["fee_bps"], 0, 10_000)
    slip = bounded(manifest["slippage_bps"], 0, 10_000)
    expected = manifest["expected"]
    if type(expected) is not dict or set(expected) != EXPECTED_FIELDS:
        raise TapeError("Incomplete expected outcome")
    if type(expected["outcomes"]) is not list or type(expected["positions"]) is not list:
        raise TapeError("Expected outcomes and positions must be arrays")
    for field in EXPECTED_FIELDS - {"outcomes", "positions"}:
        bounded(expected[field], -(10**18), 10**18)
    ref = manifest["tape_sha256"]
    if type(ref) is not str or len(ref) != 64 or any(c not in "0123456789abcdef" for c in ref):
        raise TapeError("Qualification requires an exact tape SHA-256")
    tape = load("pr14-synthetic-v1" if ref == _SAMPLE_SHA256 else ref, folder)
    quotes = tuple(q for q in tape.quote_rows if start <= q.ts < end)
    signals = tuple(s for s in tape.signals if start <= s.ts < end)
    if not quotes or not signals or {s.market for s in signals} - {q.market for q in quotes}:
        raise TapeError("Window lacks quotes or signal-market coverage")
    report = replay(replace(tape, quote_rows=quotes, signals=signals, fee_bps=fee),
                    slippage_bps=slip, end_epoch_s=end)
    actual = {
        "outcomes": [list(row) for row in report["outcomes"]],
        "positions": [list(row) for row in report["positions"]],
        "ending_cash_micros": report["ending_cash_micros"],
        "open_mark_micros": report["open_mark_micros"],
        "fees_micros": report["fee_micros"],
        "slippage_micros": report.get("slippage_micros", 0),
        "net_pnl_micros": report["pnl_marked_micros"],
        "gross_pnl_micros": report["pnl_marked_micros"] + report["fee_micros"],
    }
    # Canonical JSON distinguishes bools/floats from equal-valued ints.
    try:
        manifest_sha = _digest(manifest)
        differences = [field for field in sorted(actual)
                       if _digest(actual[field]) != _digest(expected[field])]
    except (ValueError, RecursionError):
        raise TapeError("Invalid expected values") from None
    last_quote = {quote.market: quote for quote in quotes}
    marks = [{"market": market, "as_of_epoch_s": last_quote[market].ts,
              "last_observed_bid_micros": last_quote[market].bid}
             for market, quantity in actual["positions"]]
    result = {
        "model": MODEL, "mode": "BACKTEST", "environment": "OFFLINE",
        "provenance": "local_model_not_provider_verified", "manifest_sha256": manifest_sha,
        "tape_sha256": tape.digest, "dataset_source": tape.source,
        "start_epoch_s": start, "end_epoch_s_exclusive": end,
        "fee_bps": fee, "slippage_bps": slip, "marks": marks,
        "expected": expected, "actual": actual, "mismatched_fields": differences,
        "status": "MISMATCH" if differences else "MATCH",
    }
    return result | {"comparison_sha256": _digest(result)}
