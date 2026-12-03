"""stdin and signed local inbox entry points. No network or subprocess dispatch."""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import stat
import sys
import time
from pathlib import Path

from .handoff import MAX_MESSAGE, ROLE, Denied, Queue, exact, parse


def regular_bytes(path: Path, limit: int) -> bytes:
    # Nonblocking and NOFOLLOW: a malformed inbox path must not read devices or wait on FIFOs.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise Denied("not a regular file")
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Denied("file size")
    return data


def keys_from(directory: Path):
    keys = {}
    for role in ROLE.values():
        key = regular_bytes(directory / role, 32)
        if len(key) != 32:
            raise Denied("key size")
        keys[role] = key
    if len(set(keys.values())) != len(keys):
        raise Denied("keys must be distinct")
    return keys


def notify(message):
    address = os.getenv("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.sendto(message, address)


def tick(queue, inbox, keys):
    # Lexical name order gives producers an optional staging order. A body can
    # never choose filenames or write paths. Malformed files are dropped with a
    # fixed error label, while signed submissions retain durable metadata.
    processed = 0
    for path in sorted(inbox.glob("*.json")):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}\.json", path.name):
            continue
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                continue
        except OSError:
            continue
        if processed >= 128:
            break
        processed += 1
        try:
            state = queue.ingest(parse(regular_bytes(path, MAX_MESSAGE)), keys)
            print(state, flush=True)
        except (Denied, OSError):
            print("REJECTED_ENVELOPE", file=sys.stderr, flush=True)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            print("INBOX_CLEANUP_FAILED", file=sys.stderr, flush=True)
    queue.state()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--key-dir", type=Path)
    parser.add_argument("command", choices=["ingest", "claim", "status", "serve"])
    parser.add_argument("--inbox", type=Path)
    args = parser.parse_args(argv)
    os.umask(0o077)
    queue = None
    try:
        cfg = parse(regular_bytes(args.config, MAX_MESSAGE))
        exact(cfg, "database", "repository", "pull_request", "installation", "base_ref")
        if type(cfg["database"]) is not str or not Path(cfg["database"]).is_absolute():
            raise Denied("absolute database path required")
        queue = Queue(Path(cfg["database"]), **{k: v for k,v in cfg.items() if k != "database"})
        if args.command == "status":
            print(json.dumps(queue.state()))
        elif args.command == "claim":
            print(json.dumps(queue.claim()))
        else:
            if args.key_dir is None:
                raise Denied("producer keys required")
            keys = keys_from(args.key_dir)
            if args.command == "ingest":
                print(queue.ingest(parse(sys.stdin.buffer.read(MAX_MESSAGE+1)), keys))
            else:
                if args.inbox is None or not args.inbox.is_dir():
                    raise Denied("inbox directory required")
                notify(b"READY=1")
                while True:
                    tick(queue, args.inbox, keys)
                    notify(b"WATCHDOG=1")
                    time.sleep(2)
        return 0
    except (Denied, OSError, TypeError, ValueError):
        print("ATLAS_POLICY_REJECTED", file=sys.stderr)
        return 2
    finally:
        if queue:
            queue.db.close()


if __name__ == "__main__":
    raise SystemExit(main())
