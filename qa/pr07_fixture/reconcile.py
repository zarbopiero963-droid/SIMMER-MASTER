"""Offline verifier for synthetic SIM portfolio diffs. No provider or execution."""
import argparse
import hashlib
import json
import re
import sys
from decimal import Decimal, localcontext

MONEY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,8})?\Z")
REF = re.compile(r"fixture-[a-z0-9][a-z0-9-]{0,63}\Z")
MAX_BYTES = 65536
MAX_ITEMS = 128


class InvalidFixture(ValueError):
    """Fixed-message rejection without echoing fixture data."""


def fail(message):
    raise InvalidFixture(message)


def closed(doc, fields):
    if type(doc) is not dict or set(doc) != set(fields.split()):
        fail("unexpected fixture fields")


def num(value):
    if type(value) is not str or not MONEY.fullmatch(value):
        fail("bounded decimal string required")
    return Decimal(value)


def ref(value):
    if type(value) is not str or not REF.fullmatch(value):
        fail("fixture reference required")
    return value


def sequence(items):
    if type(items) is not list or len(items) > MAX_ITEMS:
        fail("invalid fixture collection")
    return items


def snapshot(doc):
    closed(doc, "account_ref balance positions")
    account = ref(doc["account_ref"])
    positions = {}
    for p in sequence(doc["positions"]):
        closed(p, "position_ref quantity")
        key, qty = ref(p["position_ref"]), num(p["quantity"])
        if key in positions or qty <= 0:
            fail("duplicate or empty position")
        positions[key] = qty
    return account, num(doc["balance"]), positions


def reconcile(doc):
    closed(doc, "fixture_id source currency before after evidence")
    ref(doc["fixture_id"])
    if doc["source"] != "local_fixture" or doc["currency"] != "SIM":
        fail("outside offline SIM fixture contract")
    b_account, b_balance, b_positions = snapshot(doc["before"])
    a_account, a_balance, a_positions = snapshot(doc["after"])
    if a_account != b_account:
        fail("account scope mismatch")
    receipts, final_state = set(), b_positions.copy()
    with localcontext() as ctx:
        # Exact within bounds: each operand is ≤20 digits and each net sum ≤128 rows.
        ctx.prec = 64
        expected_balance = b_balance
        for row in sequence(doc["evidence"]):
            closed(row, "receipt_ref position_ref kind quantity gross_sim fee_sim outcome")
            key, pos = ref(row["receipt_ref"]), ref(row["position_ref"])
            if key in receipts:
                fail("duplicate fixture receipt")
            receipts.add(key)
            qty, gross, fee = (num(row[name]) for name in ("quantity","gross_sim","fee_sim"))
            holding = final_state.get(pos)
            if holding is None or qty <= 0 or qty > holding or fee > gross:
                fail("fixture amount or holding mismatch")
            kind, outcome = row["kind"], row["outcome"]
            if kind == "cashout":
                if outcome != "observed_fill" or gross > qty:
                    fail("cashout evidence mismatch")
                expected_balance += gross - fee
            elif kind == "settlement":
                # Narrow binary synthetic settlement. Void/unknown outcomes need a
                # separate cost-basis fixture and are intentionally not guessed.
                if (qty != holding or fee != 0
                        or outcome not in ("won","lost")
                        or gross != (qty if outcome=="won" else Decimal(0))):
                    fail("settlement evidence mismatch")
                expected_balance += gross
            else:
                fail("unknown fixture evidence kind")
            remaining = holding-qty
            if remaining == 0:
                del final_state[pos]
            else:
                final_state[pos] = remaining
        if final_state != a_positions or expected_balance != a_balance:
            fail("snapshot reconciliation mismatch")
        if not receipts:
            fail("no qualifying fixture receipts")
    # Full fixture hash attests exact replay input, not provider evidence.
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return {
        "status":"PASS_FIXTURE", "fixture_only":True, "currency":"SIM",
        "receipt_count":len(receipts), "open_before":len(b_positions), "open_after":len(a_positions),
        "fixture_digest":"sha256:"+hashlib.sha256(raw).hexdigest(),
        "provider_status":"NOT_RUN", "execution":"NOT_AVAILABLE",
    }


def parse(raw):
    if len(raw) > MAX_BYTES:
        fail("fixture too large")
    def unique(pairs):
        obj={}
        for key,val in pairs:
            if key in obj:
                fail("duplicate fixture object key")
            obj[key]=val
        return obj
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _:fail("non-finite value"))
    except (ValueError,RecursionError) as exc:
        raise InvalidFixture("invalid fixture JSON") from exc


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result=reconcile(parse(sys.stdin.buffer.read(MAX_BYTES+1)))
    except InvalidFixture:
        print(json.dumps({"status":"FAIL_FIXTURE","provider_status":"NOT_RUN","execution":"NOT_AVAILABLE"}))
        return 2
    print(json.dumps(result,sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
