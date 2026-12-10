"""Reproducible, bounded comparisons on an explicitly pinned local tape."""

import argparse
from dataclasses import replace
import hashlib
import json
import sys

from ..operator_policy import LIMITS, MAX_POLICY_BYTES, OperatorPolicy
from .backtest import replay
from .tapes import TapeError, _SAMPLE_SHA256, bounded, load, strict

MAX_MANIFEST_BYTES = 4096
MAX_SCENARIOS = LIMITS["replay_scenarios"]
MAX_WINDOW_SECONDS = LIMITS["replay_window_seconds"]
MODEL = "r13-local-fixed-plan-bps-v1"


def _digest(value):
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def compare(raw, *, folder=None, max_scenarios=MAX_SCENARIOS,
            max_window_seconds=MAX_WINDOW_SECONDS, policy=None):
    """Run fixed signals only, with no imported executable code or upstream I/O.

    Folder and optional narrowing budgets are operator-owned, not manifest data.
    """
    max_scenarios = bounded(max_scenarios, 1, MAX_SCENARIOS)
    max_window_seconds = bounded(max_window_seconds, 1, MAX_WINDOW_SECONDS)
    if policy is not None:
        if type(policy) is not OperatorPolicy:
            raise TapeError("Expected a validated, local operator policy")
        scope = {"module": "replay", "operation": "replay.compare"}
        max_scenarios = policy.ceiling("replay_scenarios", base=max_scenarios, **scope)
        max_window_seconds = policy.ceiling("replay_window_seconds", base=max_window_seconds, **scope)
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_MANIFEST_BYTES:
        raise TapeError("Experiment manifest size out of bounds")
    try:
        manifest = json.loads(raw, object_pairs_hook=strict)
    except (ValueError, RecursionError):
        raise TapeError("Invalid experiment manifest") from None
    if (type(manifest) is not dict or set(manifest) != {
        "version", "tape_sha256", "start_epoch_s", "end_epoch_s", "fee_bps"
    } or type(manifest["version"]) is not int or manifest["version"] != 1):
        raise TapeError("Unknown experiment manifest fields or version")
    start = bounded(manifest["start_epoch_s"], 1, 4_102_444_799)
    end = bounded(manifest["end_epoch_s"], start + 1, min(4_102_444_800, start + max_window_seconds))
    fees = manifest["fee_bps"]
    if type(fees) is not list or not 1 <= len(fees) <= max_scenarios:
        raise TapeError("Experiment scenario count out of bounds")
    fees = [bounded(fee, 0, 10_000) for fee in fees]
    if fees != sorted(set(fees)):
        raise TapeError("Experiment fees must be unique and ascending")

    ref = manifest["tape_sha256"]
    # Require exact lowercase digest, even for the built-in reference.
    if type(ref) is not str or len(ref) != 64 or any(c not in "0123456789abcdef" for c in ref):
        raise TapeError("Experiment requires an exact tape SHA-256")
    # Use the bundled data only when its package pin and the manifest pin agree.
    tape = load("pr14-synthetic-v1" if ref == _SAMPLE_SHA256 else ref, folder)
    quotes = tuple(q for q in tape.quote_rows if start <= q.ts < end)
    signals = tuple(s for s in tape.signals if start <= s.ts < end)
    if not quotes or not signals or {s.market for s in signals} - {q.market for q in quotes}:
        raise TapeError("Window lacks quotes or signal-market coverage")
    manifest = dict(manifest, model=MODEL)
    result = {
        "model": MODEL, "manifest_sha256": _digest(manifest),
        "tape_sha256": tape.digest, "dataset_source": tape.source,
        "provenance": "local_model_not_provider_verified",
        "start_epoch_s": start, "end_epoch_s_exclusive": end,
        "quote_count": len(quotes), "signal_count": len(signals), "scenarios": [],
    }
    for fee in fees:
        report = replay(replace(tape, quote_rows=quotes, signals=signals, fee_bps=fee))
        result["scenarios"].append({
            "fee_bps": fee, "virtual_fills": report["virtual_fills"],
            "fees_micros": report["fee_micros"], "marked_pnl_micros": report["pnl_marked_micros"],
            "ending_cash_micros": report["ending_cash_micros"],
            "open_mark_micros": report["open_mark_micros"], "outcomes": report["outcomes"],
            "report_sha256": report["report_sha256"],
        })
    return result | {"comparison_sha256": _digest(result)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tape-dir", help="Operator-approved local directory for tapes named by digest.")
    parser.add_argument("--max-scenarios", type=int, default=MAX_SCENARIOS,
                        help="Operator budget within the local resource ceiling.")
    parser.add_argument("--max-window-seconds", type=int, default=MAX_WINDOW_SECONDS,
                        help="Operator budget for the requested window in seconds.")
    parser.add_argument("--operator-policy", help="Trusted local v1 policy JSON file.")
    args = parser.parse_args()
    try:
        policy = None
        if args.operator_policy is not None:
            with open(args.operator_policy, "rb") as file:
                policy = OperatorPolicy(file.read(MAX_POLICY_BYTES + 1))
        result = compare(sys.stdin.buffer.read(MAX_MANIFEST_BYTES + 1), folder=args.tape_dir,
                         max_scenarios=args.max_scenarios, max_window_seconds=args.max_window_seconds,
                         policy=policy)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
