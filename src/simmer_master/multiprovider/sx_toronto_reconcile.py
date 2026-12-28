"""Read back SX Bet Toronto orders already in the ledger. GET only: nothing here sends, cancels or resends.

Each unresolved intent is looked up by its order id, or by its client id when no
order id is known, then all its fills are read and handed to ``observe``. The
ledger decides what the evidence proves; a missing order or a failed read proves
nothing and changes nothing.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time

from .sx_single_journal import JournalError, SXSingleJournal
from .sx_toronto_runtime import ReadConfig, _binding, _curl_get, _transport, load_read_env
from .sx_v3_read import ORIGIN, TORONTO, ReadError, SXV3Read, _decode_response

_MAX_FILL_PAGES = 20
_ORDER_ID = re.compile(r"0x[0-9a-fA-F]{64}")
_UNITS = re.compile(r"[0-9]{1,19}")
# Refusals of the key itself, and those that may also concern a single order: these stop a round when repeated.
_STOP = frozenset({"PROVIDER_UNAUTHENTICATED", "PROVIDER_RATE_LIMIT"})
_STOP_TWICE = frozenset({"PROVIDER_DENIED", "PROVIDER_UNAVAILABLE", "TRANSPORT_FAILED", "TORONTO_TRANSPORT_FAILED"})
_OPEN = (None, "OPEN")  # not known to be closed
_LEARNT = frozenset({"READ", "ORDER_NOT_FOUND", "FILLS_INCOMPLETE"})


def _less_filled(order, fills):
    """True when the order reports more filled than the fills already published.

    A failed fill explains nothing: whether it gives its size back to the order is not documented.
    """
    if order is None:
        return False  # neither supplied nor recorded: the ledger accepts no outcome anyway
    amounts = [order.get("totalBetSize"), order.get("remainingSize"),
               *(row.get("fillAmount") for row in fills if row.get("status") != "FAILED")]
    if any(type(value) is not str or _UNITS.fullmatch(value) is None for value in amounts):
        return True
    total, remaining, *filled = map(int, amounts)
    if (order.get("inactiveReason") == "FILLED" and remaining == 0
            and all(row.get("status") != "FAILED" for row in fills)):
        # It may have discarded some dust: the reducer knows how much is allowed. Not beside a
        # failed fill, whose replacement may still be missing and would look like dust.
        return False
    return total - remaining > sum(filled)


class TorontoReconciler:
    """One owner, bound by the read-only key; every request shares one rate gate."""

    def __init__(self, journal, config, *, request=_curl_get, clock=time.time):
        if type(journal) is not SXSingleJournal or type(config) is not ReadConfig:
            raise ValueError("Explicit ledger and read credentials required")
        self._journal, self._config, self._request, self._clock = journal, config, request, clock
        self._gate = [threading.Lock(), 0.0, 0.0]
        bound = _binding(config, request, _gate=self._gate)
        self.account = bound["account"]
        self._read = SXV3Read(TORONTO, public_transport=bound["public_transport"], account=self.account.account,
                              scoped_transport=bound["scoped_transport"], scopes=bound["scopes"])

    def _order(self, report):
        order_id = report["order_id"]
        path = "/orders-v3/" + (order_id if order_id is not None else "client/" + report["client_order_id"])
        get = _transport(frozenset({path}), self._gate, self._request, self._config.key)
        status, body = get(ORIGIN + path, ())
        if status == 404:  # unknown, expired from the provider's memory or not visible: they look the same
            return None
        order = _decode_response("getOrderV3", status, body, "object", ())["data"].get("order")
        if type(order) is not dict or order_id is not None and order.get("id") != order_id:
            raise ReadError("ORDER_LOOKUP_MISMATCH")
        return order

    def _fills(self, order_id):
        fills, params, keys = {}, {}, set()
        for _ in range(_MAX_FILL_PAGES):
            data = self._read.read("getFillsV3", account=self.account.account, orderId=order_id,
                                   perPage=100, sortAsc=True, **params)["data"]
            rows = data.get("fills")
            if type(rows) is not list or any(type(row) is not dict or type(row.get("id")) is not str for row in rows):
                raise ReadError("INVALID_RESPONSE")
            for row in rows:
                if fills.setdefault(row["id"], row) != row:
                    raise ReadError("FILLS_CHANGED_WHILE_READING")
            key = data.get("nextKey")
            if key is None:
                return list(fills.values())
            if key in keys:
                raise ReadError("FILLS_CURSOR_REPEATED")
            keys.add(key)
            params = {"nextKey": key}
        raise ReadError("TOO_MANY_FILL_PAGES")

    def reconcile(self, intent_id):
        """Read one intent back and return what was learnt: a code, not an outcome."""
        report = self._journal.intent(self.account, intent_id)
        # Taken before reading: the view is never declared newer than it is.
        observed_ms = int(self._clock() * 1000)
        order = self._order(report)
        order_id = report["order_id"] if order is None else order.get("id")
        if order_id is None:
            return "ORDER_NOT_FOUND"
        if type(order_id) is not str or _ORDER_ID.fullmatch(order_id) is None:
            raise ReadError("INVALID_RESPONSE")
        # Read after the order: a closed order can no longer gain a fill that this list would miss.
        fills = self._fills(order_id)
        complete = None

        def is_complete(judged, known):
            # The provider forgets the order: what it said when it closed still has to be explained.
            nonlocal complete
            complete = not _less_filled(judged, fills) and known <= {row["id"] for row in fills}
            return complete
        _, accepted = self._journal.accept_view(
            self.account, intent_id, order=order, fills=fills, observed_ms=observed_ms,
            fresh_since_ms=observed_ms, complete=is_complete, now_ms=observed_ms)
        if complete is False:
            return "FILLS_INCOMPLETE"
        report = self._journal.intent(self.account, intent_id)
        if order is None and (accepted or report["detail"] in _OPEN):
            return "ORDER_NOT_FOUND"
        return "READ" if accepted else "NOT_ACCEPTED"

    @contextmanager
    def _one_round(self):
        # Two different views in the same instant would contradict each other, perhaps forever.
        directory = os.open(self._journal._path.parent, os.O_RDONLY)
        try:
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise JournalError("ROUND_ALREADY_RUNNING") from None
            yield
        finally:
            os.close(directory)

    def run(self):
        """Reconcile once every unresolved intent of this owner and return their reports.

        Orders not known to be closed come first: the provider forgets them minutes after they close.
        """
        with self._one_round():
            return self._round()

    def _round(self):
        pending = [self._journal.intent(self.account, name) for name in self._journal.unresolved(self.account)]
        pending.sort(key=lambda report: report["detail"] not in _OPEN)
        reports, stopped, refused = [], False, False
        for intent_id in (report["intent_id"] for report in pending):
            code = "NOT_READ"
            if not stopped:
                try:
                    code = self.reconcile(intent_id)
                except ReadError as error:
                    code = error.code
                except JournalError as error:
                    code = str(error)
                except (sqlite3.Error, OSError):
                    raise  # the ledger itself is unusable
                except ValueError:
                    code = "EVIDENCE_REJECTED"
                stopped = code in _STOP or refused and code in _STOP_TWICE
                refused = code in _STOP_TWICE
            reports.append(self._journal.intent(self.account, intent_id) | {"read": code})
        return tuple(reports)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--read-env", required=True)
    parser.add_argument("--journal", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if not args.journal.is_file():  # opening a mistyped path would create an empty ledger
            raise ValueError
        reports = TorontoReconciler(SXSingleJournal(args.journal), load_read_env(args.read_env)).run()
    except (ValueError, OSError, sqlite3.Error):
        # Remote text and local paths stay out of the output.
        print("SX_TORONTO_RECONCILE_BLOCKED", file=sys.stderr)
        return 2
    print(json.dumps(reports, sort_keys=True))
    return 0 if all(report["read"] in _LEARNT for report in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
