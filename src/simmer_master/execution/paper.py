"""Local PAPER accounting. No network, credential, provider, or dispatch surface."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from threading import RLock

from ..storage.journal import KEY, SCOPE, match, private_dir, verify_files

_DB = "paper.sqlite3"
_APP = 0x50415031
_LIFECYCLE_APP = 0x50415032
_SEQUENCE_APP = 0x50415033
_DECIMAL = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,18})?")
_TOKEN = re.compile(r"[A-Za-z0-9_.:-]{1,192}")
_ZERO = Fraction(0)
_SEQUENCE_DEPTH = "@polymarket_sequence_condition"
_MAX_SEQUENCE_DEBT = 8192
# POSIX closes on the header descriptor can drop this process's SQLite
# advisory locks on the same inode. Serialize local transaction lifetimes;
# SQLite still supplies isolation across processes.
_LOCAL_CONNECTIONS = RLock()


def _decimal(value):
    return Fraction(match(_DECIMAL, value))


def _digest(value):
    return sha256(_json(value).encode("ascii")).hexdigest()


def _json(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, ensure_ascii=True)


def _ts(value):
    if type(value) is not int or not 0 < value <= 2**53 - 1:
        raise ValueError("Invalid PAPER timestamp")
    return value


def _levels(rows, *, descending):
    if type(rows) not in (tuple, list):
        raise ValueError("Invalid PAPER book sides")
    parsed = {}
    for row in rows:
        if type(row) not in (tuple, list) or len(row) != 2:
            raise ValueError("Invalid PAPER book level")
        p, q = map(_decimal, row)
        if not 0 < p <= 1 or q <= 0 or p in parsed:
            raise ValueError("Invalid or duplicate PAPER price")
        parsed[p] = q
    return tuple(sorted(parsed.items(), reverse=descending))


def _book(bids, asks):
    bids, asks = _levels(bids, descending=True), _levels(asks, descending=False)
    if bids and asks and bids[0][0] >= asks[0][0]:
        raise ValueError("Locked or crossed PAPER book")
    return bids, asks


def _common(first, second, *, descending):
    """Levels, best first, that both reads offer: down to every price, the smaller of the two total quantities.

    For any size, a trade on it is never better than the same trade on either read.
    """
    here, there, both, rows = dict(first), dict(second), _ZERO, []
    one = other = _ZERO
    for price in sorted(here.keys() | there.keys(), reverse=descending):
        one, other = one + here.get(price, _ZERO), other + there.get(price, _ZERO)
        total = min(one, other)
        if total > both:
            rows.append((price, total - both))
            both = total
    return tuple(rows)


def _source_identity(snapshot):
    evidence, poll = snapshot.sequence_evidence, snapshot.poll_evidence
    if poll is not None:
        return [poll.kind, poll.source, poll.market]
    return snapshot.ws_hash if evidence is None else ["POLYMARKET_SEQUENCE_V1", evidence.condition]


def _book_digest(snapshot, bids, asks):
    return _digest([_source_identity(snapshot), [[str(p), str(q)] for p, q in bids],
                    [[str(p), str(q)] for p, q in asks]])


@dataclass(frozen=True)
class SequenceEvidence:
    """Private, process-local admission lease; never accepted from MCP."""
    condition: str
    epoch: str
    sequence: int
    current: object = field(repr=False, compare=False)


@dataclass(frozen=True)
class PollEvidence:
    """Two complete public reads of one market, for a source without stream or clock.

    The snapshot times are local: just before the first read, just after the
    second. This is weaker than two channels; the receipt names the source.
    ``common``: the two reads differed, ``ws_`` holds the first and ``rest_`` the
    second. What counts is what both offered, not a book the source ever
    published; the receipt says so.
    """
    source: str
    market: str
    common: bool = False

    @property
    def kind(self):
        return "PUBLIC_POLL_COMMON_V1" if self.common else "PUBLIC_POLL_V1"


@dataclass(frozen=True)
class Snapshot:
    """Trusted collector input, not a credential or execution authority.

    stream and REST observations must be independently acquired and validated
    by the caller before admission. This constructor verifies their agreement,
    not their authenticity; it shall not be exposed as an MCP order argument.
    """
    token: str
    event_ms: int
    ws_hash: str | None
    rest_hash: str | None
    rest_event_ms: int
    ws_bids: tuple
    ws_asks: tuple
    rest_bids: tuple
    rest_asks: tuple
    market_status: str
    sequence_evidence: SequenceEvidence | None = None
    poll_evidence: PollEvidence | None = None

    def normalized(self, token, *, now_ms, freshness_ms):
        if match(_TOKEN, self.token) != token or self.market_status != "OPEN":
            raise ValueError("PAPER market is not eligible")
        event_ms = _ts(self.event_ms)
        if not 0 <= now_ms - event_ms <= freshness_ms:
            raise ValueError("PAPER source stale or future-dated")
        evidence, poll = self.sequence_evidence, self.poll_evidence
        if poll is not None:
            if (type(poll) is not PollEvidence or evidence is not None or type(poll.common) is not bool
                    or self.ws_hash is not None or self.rest_hash is not None
                    or type(poll.source) is not str or re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", poll.source) is None
                    or match(_TOKEN, poll.market) != poll.market
                    or not event_ms <= _ts(self.rest_event_ms) <= now_ms):
                raise ValueError("PAPER poll evidence invalid")
        elif _ts(self.rest_event_ms) != event_ms:
            raise ValueError("PAPER source timestamps differ")
        if poll is not None:
            pass
        elif evidence is None:
            if match(_TOKEN, self.ws_hash) != match(_TOKEN, self.rest_hash):
                raise ValueError("PAPER source hashes differ")
        elif (type(evidence) is not SequenceEvidence
              or type(evidence.condition) is not str
              or re.fullmatch(r"0x[0-9a-f]{64}", evidence.condition) is None
              or type(evidence.epoch) is not str or not 1 <= len(evidence.epoch) <= 128
              or not evidence.epoch.isascii() or not evidence.epoch.isprintable()
              or type(evidence.sequence) is not int or not 0 <= evidence.sequence < 2**63
              or not callable(evidence.current) or evidence.current(self) is not True):
            raise ValueError("PAPER sequence evidence absent or expired")
        elif self.ws_hash is not None and self.rest_hash is not None:
            if match(_TOKEN, self.ws_hash) != match(_TOKEN, self.rest_hash):
                raise ValueError("PAPER source hashes differ")
        reads = self.reads()
        if len(reads) == 2:
            return tuple(_common(*sides, descending=not turn) for turn, sides in enumerate(zip(*reads, strict=True)))
        if reads[0] != _book(self.rest_bids, self.rest_asks):
            raise ValueError("PAPER source levels differ")
        return reads[0]

    def reads(self):
        """The books a trade must be possible on: one, or the two that differed."""
        first = _book(self.ws_bids, self.ws_asks)
        if self.poll_evidence is None or not self.poll_evidence.common:
            return (first,)
        return first, _book(self.rest_bids, self.rest_asks)


class PaperLedger:
    """Single custody namespace per local account; exact weighted-average basis.

    The initial account cash is denominated in PAPER units, never $SIM or real
    funds. Fee inputs are explicit modeled rates, not provider fee quotes.
    """

    def __init__(self, root, account, *, mode, opening_cash, fee_rate, freshness_ms):
        self._configure(root, account, mode, opening_cash, fee_rate, freshness_ms)
        self._read_only = False
        self.path.mkdir(mode=0o700, exist_ok=True)
        if private_dir(self.path).stat().st_uid != os.geteuid():
            raise ValueError("PAPER namespace is not owner controlled")
        db = self.path / _DB
        try:
            fd = os.open(db, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self._connect(initializing=True) as con:
            app = con.execute("PRAGMA application_id").fetchone()[0]
            if not app:
                if con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    raise ValueError("Refusing to adopt foreign database")
                for statement in (
                    "CREATE TABLE metadata (policy TEXT NOT NULL)",
                    "CREATE TABLE wallet (id INTEGER PRIMARY KEY CHECK(id=1), cash TEXT NOT NULL, realized TEXT NOT NULL)",
                    "CREATE TABLE positions (token TEXT PRIMARY KEY, qty TEXT NOT NULL, basis TEXT NOT NULL)",
                    "CREATE TABLE books (token TEXT PRIMARY KEY, stamp INTEGER NOT NULL, digest TEXT NOT NULL, consumed TEXT NOT NULL)",
                    "CREATE TABLE receipts (seq INTEGER PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, intent TEXT NOT NULL, payload TEXT NOT NULL, chain TEXT NOT NULL)",
                ):
                    con.execute(statement)
                con.execute(f"PRAGMA application_id={_APP}")
                con.execute("INSERT INTO metadata VALUES (?)", (self._policy,))
                con.execute("INSERT INTO wallet VALUES (1, ?, '0')", (str(self.initial),))

    def _configure(self, root, account, mode, opening_cash, fee_rate, freshness_ms):
        if mode != "PAPER" or type(mode) is not str:
            raise ValueError("Explicit PAPER mode is required")
        self.account = match(SCOPE, account)
        self.initial, self.rate = _decimal(opening_cash), _decimal(fee_rate)
        self.freshness = _ts(freshness_ms)
        if self.rate >= 1:
            raise ValueError("Invalid PAPER fee")
        root = private_dir(root)
        if root.resolve(strict=True) != root or root.stat().st_uid != os.geteuid():
            raise ValueError("PAPER root must be private and owner controlled")
        self.root = root
        self.path = root / self.folder(self.account)
        self._policy = _json([self.account, str(self.initial), str(self.rate), self.freshness])

    @classmethod
    def open_existing(cls, root, account, *, mode, opening_cash, fee_rate, freshness_ms):
        """Inspect one pre-existing namespace without initializing it or creating files."""
        obj = cls.__new__(cls)
        obj._configure(root, account, mode, opening_cash, fee_rate, freshness_ms)
        obj._read_only = True
        with obj._connect():
            pass
        return obj

    @classmethod
    def exists(cls, root, account):
        """Whether this account has a ledger. It creates and changes nothing, and does not wait for who holds it."""
        with _LOCAL_CONNECTIONS:
            try:
                fd = os.open(Path(root) / cls.folder(account) / _DB, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                return False
            try:
                header = os.pread(fd, 72, 0)
            finally:
                os.close(fd)
        return any(header[68:72])  # the application id, written with the first account

    @staticmethod
    def folder(account):
        return "paper-v1-" + _digest(match(SCOPE, account))

    def _assert_namespace(self, con, initializing):
        app = con.execute("PRAGMA application_id").fetchone()[0]
        if initializing and not app:
            return
        if app not in (_APP, _LIFECYCLE_APP, _SEQUENCE_APP) or con.execute("SELECT policy FROM metadata").fetchall() != [(self._policy,)]:
            raise ValueError("PAPER policy or namespace mismatch")

    @staticmethod
    def _inspection_header(db, fd):
        opened = os.fstat(fd)
        current = db.lstat()
        if (not stat.S_ISREG(opened.st_mode) or opened.st_uid != os.geteuid()
                or opened.st_nlink != 1 or opened.st_mode & 0o177
                or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino)):
            raise ValueError("PAPER inspection database identity changed")
        header = os.pread(fd, 100, 0)
        if (len(header) != 100 or header[:16] != b"SQLite format 3\x00"
                or header[18:20] != b"\x01\x01"):
            raise ValueError("PAPER inspection requires rollback journal mode")

    @contextmanager
    def _connect(self, *, initializing=False, wait_s=5.0):
        """``wait_s``: patience with another process that holds the file; every ledger here waits meanwhile."""
        with _LOCAL_CONNECTIONS, self._local_connection(initializing=initializing, wait_s=wait_s) as con:
            yield con

    @contextmanager
    def _local_connection(self, *, initializing, wait_s):
        for directory in (self.root, self.path):
            if (private_dir(directory).stat().st_uid != os.geteuid()
                    or directory.resolve(strict=True) != directory):
                raise ValueError("PAPER namespace is not owner controlled")
        verify_files(self.path, _DB)
        db = self.path / _DB
        if db.stat().st_uid != os.geteuid():
            raise ValueError("PAPER database is not owner controlled")
        read_only = self._read_only
        fd = con = None
        try:
            if read_only:
                # A read-only SQLite connection may still create WAL shared
                # memory. Inspect and bind the actual file before invoking it.
                fd = os.open(db, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                self._inspection_header(db, fd)
                for suffix in ("-wal", "-shm"):
                    if (self.path / (_DB + suffix)).exists():
                        raise ValueError("PAPER inspection requires rollback journal mode")
            con = sqlite3.connect(db.as_uri() + ("?mode=ro" if read_only else "?mode=rw"),
                                  uri=True, isolation_level=None, timeout=wait_s)
            if read_only:
                self._inspection_header(db, fd)
                if con.execute("PRAGMA journal_mode").fetchone() != ("delete",):
                    raise ValueError("PAPER inspection requires rollback journal mode")
                con.execute("BEGIN")
            else:
                con.execute("PRAGMA synchronous=FULL")
                con.execute("BEGIN IMMEDIATE")
            self._assert_namespace(con, initializing)
            if read_only:
                self._inspection_header(db, fd)
            yield con
            con.commit()
        except BaseException:
            if con is not None:
                con.rollback()
            raise
        finally:
            if con is not None:
                con.close()
            if fd is not None:
                os.close(fd)

    def _wallet(self, con):
        return tuple(map(Fraction, con.execute("SELECT cash, realized FROM wallet").fetchone()))

    @staticmethod
    def _position(con, token):
        row = con.execute("SELECT qty, basis FROM positions WHERE token=?", (token,)).fetchone()
        return tuple(map(Fraction, row)) if row else (_ZERO, _ZERO)

    def state(self):
        with self._connect() as con:
            cash, realized = self._wallet(con)
            pos = {k: {"quantity": q, "basis": b} for k, q, b in con.execute(
                "SELECT token, qty, basis FROM positions ORDER BY token")}
            seq = con.execute("SELECT count(*) FROM receipts").fetchone()[0]
            return {"mode": "PAPER", "unit": "PAPER", "cash": str(cash), "realized_net": str(realized),
                    "positions": pos, "receipt_count": seq}

    def receipt(self, sequence):
        """Read a local receipt by sequence. Never expose the idempotency key."""
        if type(sequence) is not int or not 1 <= sequence <= 2**53 - 1:
            raise ValueError("Invalid PAPER receipt sequence")
        with self._connect() as con:
            row = con.execute("SELECT payload FROM receipts WHERE seq=?", (sequence,)).fetchone()
            return json.loads(row[0]) if row else None

    @staticmethod
    def _require_unmanaged(con):
        if con.execute("SELECT 1 FROM sqlite_master WHERE name IN ('sr_switch','ps_engine') AND type='table'").fetchone():
            raise ValueError("Dedicated PAPER runtime account requires the runtime admission path")

    def execute(self, *, key, token, side, quantity, limit_price, snapshot, now_ms):
        """Marketable limit order in shares; quantity may fill partially or not at all."""
        if self._read_only:
            raise ValueError("PAPER inspection cannot execute orders")
        key, token = match(KEY, key), match(_TOKEN, token)
        if type(side) is not str or side not in ("BUY", "SELL"):
            raise ValueError("Invalid PAPER side")
        qty, limit = _decimal(quantity), _decimal(limit_price)
        if qty <= 0 or not 0 < limit <= 1:
            raise ValueError("Invalid PAPER order size or price limit")
        intent = _digest([token, side, str(qty), str(limit)])
        with self._connect() as con:
            self._require_unmanaged(con)
            return self._match(con, key, token, side, qty, limit, intent, snapshot, now_ms)

    def _match(self, con, key, token, side, qty, limit, intent, snapshot, now_ms, *, order_id=None):
        row = con.execute("SELECT intent, payload FROM receipts WHERE request_key=?", (key,)).fetchone()
        if row:
            if row[0] != intent:
                raise ValueError("PAPER key already used by another intent")
            return json.loads(row[1])
        if self._untradeable(con, token):
            raise ValueError("PAPER token has an unresolved or terminal result")
        if type(snapshot) is not Snapshot:
            raise ValueError("A reconciled PAPER snapshot is required")
        now_ms = _ts(now_ms)
        prior = con.execute("SELECT payload FROM receipts ORDER BY seq DESC")
        last_observed = None
        for (payload,) in prior:
            last_observed = json.loads(payload).get("observed_at_ms")
            if last_observed is not None:
                break
        prior.close()
        if last_observed is not None and now_ms < last_observed:
            raise ValueError("Regressing PAPER observation clock")
        bids, asks = snapshot.normalized(token, now_ms=now_ms, freshness_ms=self.freshness)
        digest = _book_digest(snapshot, bids, asks)
        row = con.execute("SELECT stamp, digest, consumed FROM books WHERE token=?", (token,)).fetchone()
        consumed = {}
        evidence = snapshot.sequence_evidence
        if row:
            if snapshot.event_ms < row[0] or (snapshot.event_ms == row[0] and digest != row[1]):
                raise ValueError("Regressing or ambiguous PAPER snapshot")
            previous = json.loads(row[2])
            bound = previous.get(_SEQUENCE_DEPTH)
            if bound is not None and (evidence is None or evidence.condition != bound):
                raise ValueError("PAPER sequence source cannot change")
            if evidence is not None:
                consumed = previous.copy()
                if bound is None:
                    # Legacy books discarded debt for vanished price levels.
                    # Recover the conservative total from existing fill receipts
                    # before allowing the first sequenced fill on this asset.
                    totals = {}
                    for (payload,) in con.execute("SELECT payload FROM receipts ORDER BY seq"):
                        record = json.loads(payload)
                        if record.get("token") != token or record.get("side") not in {"BUY", "SELL"}:
                            continue
                        for fill in record.get("fills", ()):
                            key_name = record["side"] + ":" + str(Fraction(fill["price"]))
                            totals[key_name] = totals.get(key_name, _ZERO) + Fraction(fill["quantity"])
                            if len(totals) > _MAX_SEQUENCE_DEBT:
                                raise ValueError("PAPER sequence depth history limit")
                    for key_name, amount in totals.items():
                        consumed[key_name] = str(max(amount, Fraction(consumed.get(key_name, "0"))))
            # Visible quantity at a surviving price does not prove that our
            # hypothetical fills were replenished. Carry consumed depth,
            # preserving cumulative debt across temporary size reductions.
            # Of two reads that differ, a price still in one of them survives.
            for side_name, levels_at_side in ((name, read[turn]) for read in snapshot.reads() for turn, name in ((1, "BUY"), (0, "SELL"))):
                for price, size in levels_at_side:
                    level_key = side_name + ":" + str(price)
                    if evidence is None and level_key in previous:
                        consumed[level_key] = previous[level_key]
        if evidence is not None:
            consumed[_SEQUENCE_DEPTH] = evidence.condition
        cash, realized = self._wallet(con)
        free_cash, free_shares = self._available(con, token, exclude=order_id)
        owned, basis = self._position(con, token)
        if side == "SELL" and qty > free_shares:
            raise ValueError("Insufficient PAPER shares")
        gross = filled = fee = _ZERO
        fills = []
        levels = asks if side == "BUY" else bids
        quantum = Fraction(1, 10**18)
        # What is left of each read after our own earlier fills; of two, only what both still offer.
        left = [tuple((price, max(_ZERO, size - Fraction(consumed.get(side + ":" + str(price), "0")))) for price, size in read[side == "BUY"])
                for read in snapshot.reads()]
        for price, available in left[0] if len(left) == 1 else _common(*left, descending=side == "SELL"):
            if (side == "BUY" and price > limit) or (side == "SELL" and price < limit):
                break
            capacity = qty - filled
            per_share_fee = self.rate * price * (1 - price)
            if side == "BUY":
                affordable = (free_cash - gross - fee) / (price + per_share_fee)
                capacity = min(capacity, (affordable // quantum) * quantum)
            take = min(available, capacity)
            if take <= 0:
                continue
            fills.append({"price": str(price), "quantity": str(take)})
            filled += take
            gross += price * take
            fee += per_share_fee * take
            if filled == qty:
                break
        eaten = {}  # the same trade on each read would have used up these: none of them is offered again
        for read in left:
            rest = filled
            for price, available in read:
                take = min(available, rest)
                eaten[price], rest = max(take, eaten.get(price, _ZERO)), rest - take
        for price, amount in eaten.items():
            if amount:
                level_key = side + ":" + str(price)
                consumed[level_key] = str(Fraction(consumed.get(level_key, "0")) + amount)
        if evidence is not None:
            if len(consumed) - 1 > _MAX_SEQUENCE_DEBT:
                raise ValueError("PAPER sequence depth history limit")
            # Plans/leases may be rejected here; no accounting state committed.
            snapshot.normalized(token, now_ms=now_ms, freshness_ms=self.freshness)
            con.execute(f"PRAGMA application_id={_SEQUENCE_APP}")
        if side == "BUY":
            cash -= gross + fee
            owned += filled
            basis += gross + fee
            pnl = _ZERO
        else:
            released = basis * filled / owned
            pnl = gross - fee - released
            cash += gross - fee
            realized += pnl
            owned -= filled
            basis -= released
        if cash < 0 or min(owned, basis) < 0:
            raise ValueError("PAPER accounting invariant failed")
        con.execute("UPDATE wallet SET cash=?, realized=? WHERE id=1", (str(cash), str(realized)))
        if owned:
            con.execute("INSERT OR REPLACE INTO positions VALUES (?, ?, ?)", (token, str(owned), str(basis)))
        else:
            con.execute("DELETE FROM positions WHERE token=?", (token,))
        con.execute("INSERT OR REPLACE INTO books VALUES (?, ?, ?, ?)",
                    (token, snapshot.event_ms, digest, _json(consumed)))
        seq, parent = con.execute("SELECT seq, chain FROM receipts ORDER BY seq DESC LIMIT 1").fetchone() or (0, "")
        mark = levels[0][0] if levels else None
        adverse = (gross - mark * filled if side == "BUY" else mark * filled - gross) if mark is not None else _ZERO
        result = {"mode": "PAPER", "unit": "PAPER", "sequence": seq + 1,
                  "token": token, "side": side, "status": "FILLED" if filled == qty else "PARTIAL" if filled else "UNFILLED",
                  "quantity": str(filled), "gross": str(gross), "fee": str(fee), "slippage": str(adverse),
                  "fee_model": "POLYMARKET_CURVE_UNROUNDED_LOCAL", "cash": str(cash), "net_realized_delta": str(pnl),
                  "position_quantity": str(owned), "position_basis": str(basis),
                  "source_timestamp_ms": snapshot.event_ms, "source_hash": snapshot.ws_hash,
                  "book_sha256": digest, "fills": fills, "observed_at_ms": now_ms}
        if evidence is not None:
            result["source_evidence"] = {
                "kind": "POLYMARKET_SEQUENCE_V1", "condition": evidence.condition,
                "epoch": evidence.epoch, "seq": evidence.sequence,
                "rest_hash": snapshot.rest_hash,
            }
        elif snapshot.poll_evidence is not None:
            result["fee_model"] = "PRICE_CURVE_UNROUNDED_LOCAL"
            result["source_evidence"] = {
                "kind": snapshot.poll_evidence.kind, "source": snapshot.poll_evidence.source,
                "market": snapshot.poll_evidence.market, "confirmed_at_ms": snapshot.rest_event_ms,
            }
        payload = _json(result)
        chain = _digest([parent, key, intent, payload])
        con.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?)", (seq + 1, key, intent, payload, chain))
        return result

    @staticmethod
    def _order_schema(con):
        # The same BEGIN IMMEDIATE that creates reservations updates the on-disk
        # application ID; v1 writers reject it on their next transaction.
        if con.execute("PRAGMA application_id").fetchone()[0] != _SEQUENCE_APP:
            con.execute(f"PRAGMA application_id={_LIFECYCLE_APP}")
        con.execute("""CREATE TABLE IF NOT EXISTS paper_orders (
            id TEXT PRIMARY KEY, token TEXT NOT NULL, side TEXT NOT NULL,
            kind TEXT NOT NULL, qty TEXT NOT NULL, remaining TEXT NOT NULL,
            price TEXT NOT NULL, submitted INTEGER NOT NULL, eligible INTEGER NOT NULL,
            status TEXT NOT NULL, revision INTEGER NOT NULL, last_ms INTEGER)""")

    def _available(self, con, token, *, exclude=None):
        cash, _ = self._wallet(con)
        shares, _ = self._position(con, token)
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_orders'").fetchone():
            for oid, other, side, remaining, price in con.execute(
                    "SELECT id,token,side,remaining,price FROM paper_orders WHERE status='OPEN'"):
                if oid == exclude:
                    continue
                q = Fraction(remaining)
                if side == "BUY":
                    cash -= q * self._reserve_price(Fraction(price))
                elif token == other:
                    shares -= q
        if min(cash, shares) < 0:
            raise ValueError("PAPER reservations exceed holdings")
        return cash, shares

    def _reserve_price(self, price):
        return price + self.rate / 4

    def submit_order(self, *, order_id, token, side, kind, quantity, limit_price,
                     submitted_ms, latency_ms=0):
        """Reserve fictional cash/shares, without contacting any provider."""
        if self._read_only:
            raise ValueError("PAPER inspection cannot submit")
        order_id, token = match(KEY, order_id), match(_TOKEN, token)
        if side not in ("BUY", "SELL") or kind not in ("MARKET", "LIMIT"):
            raise ValueError("Invalid PAPER order")
        qty, limit = _decimal(quantity), _decimal(limit_price)
        submitted_ms = _ts(submitted_ms)
        if type(latency_ms) is not int or latency_ms < 0:
            raise ValueError("Invalid PAPER latency")
        eligible = _ts(submitted_ms + latency_ms)
        if qty <= 0 or not 0 < limit <= 1:
            raise ValueError("Invalid PAPER quantity or price")
        with self._connect() as con:
            self._require_unmanaged(con)
            exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_orders'").fetchone()
            old = con.execute("SELECT token,side,kind,qty,price,submitted,eligible FROM paper_orders WHERE id=?",
                              (order_id,)).fetchone() if exists else None
            expected = (token, side, kind, str(qty), str(limit), submitted_ms, eligible)
            if old:
                if old != expected:
                    raise ValueError("PAPER order id already used")
                return self._order(con, order_id)
            if self._untradeable(con, token):
                raise ValueError("PAPER token has an unresolved or terminal result")
            self._order_schema(con)
            cash, shares = self._available(con, token)
            if (side == "BUY" and qty * self._reserve_price(limit) > cash
                    or side == "SELL" and qty > shares):
                raise ValueError("Insufficient unreserved PAPER holdings")
            con.execute("INSERT INTO paper_orders VALUES (?,?,?,?,?,?,?,?,?,'OPEN',0,NULL)",
                        (order_id, token, side, kind, str(qty), str(qty), str(limit), submitted_ms, eligible))
            return self._order(con, order_id)

    @staticmethod
    def _order(con, order_id):
        row = con.execute("SELECT * FROM paper_orders WHERE id=?", (order_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown PAPER order")
        return dict(zip(("id", "token", "side", "kind", "quantity", "remaining", "limit_price",
                         "submitted_ms", "eligible_ms", "status", "revision", "last_ms"), row))

    def advance_order(self, *, order_id, snapshot, now_ms):
        if self._read_only:
            raise ValueError("PAPER inspection cannot advance")
        order_id, now_ms = match(KEY, order_id), _ts(now_ms)
        with self._connect() as con:
            self._require_unmanaged(con)
            self._order_schema(con)
            order = self._order(con, order_id)
            if order["status"] != "OPEN" or now_ms < order["eligible_ms"]:
                return order
            if self._untradeable(con, order["token"]):
                raise ValueError("PAPER token has an unresolved or terminal result")
            if type(snapshot) is not Snapshot or snapshot.event_ms < order["eligible_ms"]:
                raise ValueError("PAPER order requires an eligible reconciled snapshot")
            qty = Fraction(order["remaining"])
            if order["last_ms"] == snapshot.event_ms:
                bids, asks = snapshot.normalized(order["token"], now_ms=now_ms, freshness_ms=self.freshness)
                book = con.execute("SELECT stamp,digest FROM books WHERE token=?", (order["token"],)).fetchone()
                if book != (snapshot.event_ms, _book_digest(snapshot, bids, asks)):
                    raise ValueError("Regressing or ambiguous PAPER snapshot")
                return order
            key = "paper-order:" + _digest([order_id, order["revision"]])
            receipt = self._match(con, key, order["token"], order["side"], qty,
                                  Fraction(order["limit_price"]), key, snapshot, now_ms, order_id=order_id)
            left = qty - Fraction(receipt["quantity"])
            state = "FILLED" if not left else "CANCELLED" if order["kind"] == "MARKET" else "OPEN"
            con.execute("UPDATE paper_orders SET remaining=?,status=?,last_ms=?,revision=revision+1 WHERE id=?",
                        (str(left), state, snapshot.event_ms, order_id))
            return self._order(con, order_id) | {"receipt": receipt}

    def cancel_order(self, order_id):
        if self._read_only:
            raise ValueError("PAPER inspection cannot cancel")
        with self._connect() as con:
            self._require_unmanaged(con)
            self._order_schema(con)
            order_id = match(KEY, order_id)
            con.execute("UPDATE paper_orders SET status='CANCELLED' WHERE id=? AND status='OPEN'", (order_id,))
            return self._order(con, order_id)

    def reserved_state(self, token):
        token = match(_TOKEN, token)
        with self._connect() as con:
            free_cash, free_shares = self._available(con, token)
            cash, _ = self._wallet(con)
            shares, _ = self._position(con, token)
            return {"cash_free": str(free_cash), "cash_reserved": str(cash-free_cash),
                    "shares_free": str(free_shares), "shares_reserved": str(shares-free_shares)}

    @staticmethod
    def _resolution(con, token):
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_resolutions'").fetchone():
            return con.execute("SELECT evidence, kind, payout, payload FROM paper_resolutions WHERE token=?",
                               (token,)).fetchone()
        return None

    @classmethod
    def _untradeable(cls, con, token):
        if cls._resolution(con, token) is not None:
            return True
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_uncertain'").fetchone():
            return con.execute("SELECT 1 FROM paper_uncertain WHERE token=?", (token,)).fetchone() is not None
        return False

    def settle_token(self, *, token, outcome, evidence_id, payout=None):
        """Apply an explicit local fixture result; never infer it from market data."""
        if self._read_only:
            raise ValueError("PAPER inspection cannot settle")
        token, evidence_id = match(_TOKEN, token), match(KEY, evidence_id)
        if outcome == "AMBIGUOUS":
            if payout is not None:
                raise ValueError("Ambiguous fixture must not stipulate a payout")
            with self._connect() as con:
                self._require_unmanaged(con)
                if self._resolution(con, token) is not None:
                    raise ValueError("PAPER token already settled")
                self._order_schema(con)
                con.execute("CREATE TABLE IF NOT EXISTS paper_uncertain (token TEXT PRIMARY KEY, evidence TEXT NOT NULL)")
                con.execute("INSERT OR REPLACE INTO paper_uncertain VALUES (?,?)", (token, evidence_id))
            return {"mode": "PAPER", "status": "UNRESOLVED", "evidence_id": evidence_id}
        if outcome not in ("RESOLVED", "VOID") or (outcome == "VOID" and payout is not None):
            raise ValueError("Invalid PAPER result")
        ratio = _decimal(payout) if outcome == "RESOLVED" else None
        if ratio is not None and not 0 <= ratio <= 1:
            raise ValueError("Invalid PAPER payout")
        rate = str(ratio) if ratio is not None else None
        with self._connect() as con:
            self._require_unmanaged(con)
            return self._settle(con, token, outcome, rate, evidence_id)

    def _settle(self, con, token, outcome, rate, evidence_id):
        ratio = Fraction(rate) if rate is not None else None
        self._order_schema(con)
        con.execute("""CREATE TABLE IF NOT EXISTS paper_resolutions (
            token TEXT PRIMARY KEY, evidence TEXT NOT NULL, kind TEXT NOT NULL,
            payout TEXT, payload TEXT NOT NULL)""")
        old = self._resolution(con, token)
        if old:
            if old[:3] != (evidence_id, outcome, rate):
                raise ValueError("Conflicting PAPER settlement")
            return json.loads(old[3])
        cash, realized = self._wallet(con)
        owned, basis = self._position(con, token)
        proceeds = owned * ratio if ratio is not None else basis
        pnl = proceeds - basis
        cash += proceeds
        con.execute("UPDATE wallet SET cash=?,realized=? WHERE id=1", (str(cash), str(realized+pnl)))
        con.execute("DELETE FROM positions WHERE token=?", (token,))
        con.execute("UPDATE paper_orders SET status='CANCELLED' WHERE token=? AND status='OPEN'", (token,))
        seq, parent = con.execute("SELECT seq,chain FROM receipts ORDER BY seq DESC LIMIT 1").fetchone() or (0, "")
        row = {"mode": "PAPER", "unit": "PAPER", "sequence": seq+1, "token": token,
               "side": "SETTLE", "status": outcome, "evidence_id": evidence_id, "payout": rate,
               "quantity": str(owned), "gross": str(proceeds), "fee": "0", "fills": [],
               "net_realized_delta": str(pnl), "position_quantity": "0", "position_basis": "0", "cash": str(cash)}
        payload = _json(row)
        key, intent = "paper-settle:" + token, _digest([token, evidence_id, outcome, rate])
        con.execute("INSERT INTO receipts VALUES (?,?,?,?,?)",
                    (seq+1, key, intent, payload, _digest([parent, key, intent, payload])))
        con.execute("INSERT INTO paper_resolutions VALUES (?,?,?,?,?)", (token, evidence_id, outcome, rate, payload))
        return row

    def cashout(self, **order):
        """Cashout is a fictional SELL; quantity may be partial or all free shares."""
        return self.submit_order(side="SELL", **order)

    def mark(self, snapshots, *, now_ms):
        """Mark open positions to reconciled best BID, not executable liquidation."""
        now_ms = _ts(now_ms)
        if type(snapshots) is not dict:
            raise ValueError("PAPER marks need token-keyed snapshots")
        with self._connect() as con:
            cash, realized = self._wallet(con)
            unrealized = _ZERO
            for token, qty, basis in con.execute("SELECT * FROM positions"):
                snapshot = snapshots.get(token)
                if type(snapshot) is not Snapshot:
                    raise ValueError("A reconciled PAPER mark is required")
                bids, asks = snapshot.normalized(token, now_ms=now_ms, freshness_ms=self.freshness)
                watermark = con.execute("SELECT stamp, digest FROM books WHERE token=?", (token,)).fetchone()
                if watermark and (snapshot.event_ms < watermark[0] or
                        (snapshot.event_ms == watermark[0] and _book_digest(snapshot, bids, asks) != watermark[1])):
                    raise ValueError("Regressing or ambiguous PAPER mark")
                if not bids:
                    raise ValueError("No PAPER bid for mark")
                unrealized += Fraction(qty) * bids[0][0] - Fraction(basis)
            return {"mode": "PAPER", "valuation": "BEST_BID_BEFORE_EXIT_FEE_NOT_EXECUTABLE",
                    "cash": str(cash), "realized_net": str(realized), "unrealized": str(unrealized)}

    def audit(self):
        """Verify receipts/cash/realized basis; not attestation of mutable depth or custody."""
        with self._connect() as con:
            seq, parent, cash, realized, positions = 0, "", self.initial, _ZERO, {}
            for n, key, intent, payload, chain in con.execute("SELECT * FROM receipts ORDER BY seq"):
                seq += 1
                if seq != n or chain != _digest([parent, key, intent, payload]):
                    raise ValueError("PAPER receipt chain failed")
                parent = chain
                row = json.loads(payload)
                token, side = row["token"], row["side"]
                filled, gross, fee, pnl = map(Fraction, (row["quantity"], row["gross"], row["fee"], row["net_realized_delta"]))
                owned, basis = positions.get(token, (_ZERO, _ZERO))
                if side == "SETTLE":
                    status, rate = row["status"], row["payout"]
                    ratio = Fraction(rate) if rate is not None else None
                    record = self._resolution(con, token)
                    if (status not in ("RESOLVED", "VOID") or (status == "VOID") != (ratio is None)
                            or (ratio is not None and not 0 <= ratio <= 1)
                            or record != (row["evidence_id"], status, rate, payload)
                            or intent != _digest([token, row["evidence_id"], status, rate])
                            or key != "paper-settle:" + token or filled != owned or fee or row["fills"]
                            or gross != (basis if ratio is None else owned * ratio) or pnl != gross - basis
                            or Fraction(row["cash"]) != cash + gross
                            or Fraction(row["position_quantity"]) or Fraction(row["position_basis"])):
                        raise ValueError("PAPER settlement accounting failed")
                    cash += gross
                    realized += pnl
                    positions.pop(token, None)
                    continue
                expected_fee = sum(Fraction(f["quantity"]) * self.rate * Fraction(f["price"]) *
                                   (1 - Fraction(f["price"])) for f in row["fills"])
                if (fee != expected_fee or filled < 0 or gross < 0 or
                        sum(Fraction(f["quantity"]) for f in row["fills"]) != filled or
                        sum(Fraction(f["price"]) * Fraction(f["quantity"]) for f in row["fills"]) != gross):
                    raise ValueError("PAPER fill accounting failed")
                if side == "BUY":
                    owned += filled
                    basis += gross + fee
                    cash -= gross + fee
                    expected = _ZERO
                elif side == "SELL" and 0 <= filled <= owned and owned:
                    released = basis * filled / owned
                    expected = gross - fee - released
                    owned -= filled
                    basis -= released
                    cash += gross - fee
                else:
                    raise ValueError("Invalid PAPER receipt order")
                if expected != pnl or (owned, basis, cash) != tuple(map(
                        Fraction, (row["position_quantity"], row["position_basis"], row["cash"]))):
                    raise ValueError("PAPER receipt accounting failed")
                realized += pnl
                if owned:
                    positions[token] = (owned, basis)
                else:
                    positions.pop(token, None)
            stored = {k: (Fraction(q), Fraction(b)) for k, q, b in con.execute("SELECT * FROM positions")}
            if (cash, realized) != self._wallet(con) or stored != positions:
                raise ValueError("PAPER state does not match ledger")
            return {"mode": "PAPER", "receipt_count": seq, "chain_sha256": parent or None,
                    "cash": str(cash), "realized_net": str(realized)}
