"""Opt-in local Toronto STDIO reads; no gateway, wallet writes, or HTTP listener."""

import argparse
import asyncio
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import threading
import time
from urllib.parse import urlencode

from .ledger import Account
from .sx_mcp import build_isolated_server
from .sx_safe import SXSafeRead, TORONTO_CHAIN_ID, WALLET_READ, WalletReadBinding
from .sx_v3_contract import ROUTES
from .sx_v3_read import MAX_RESPONSE_BYTES, ORIGIN, ReadError, SCOPES, SXV3Read, TORONTO

KEY = "SX_TORONTO_READ_API_KEY"
PROXY = "SX_TORONTO_EXPECTED_PROXY_ADDRESS"
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}", re.ASCII)
_API_KEY = re.compile(r"[!-~]{1,4096}", re.ASCII)
_PROXY = "/user/proxy"
_PUBLIC = frozenset(path for path, scope, *_ in ROUTES.values() if scope == "PUBLIC")
_SCOPED = frozenset(path for path, scope, *_ in ROUTES.values() if scope in SCOPES)
_TIMEOUT = 15
_MAX_URL = 16384
_MIN_INTERVAL_SECONDS = 1.0
_DEFAULT_RATE_LIMIT_SECONDS = 60.0
_MAX_TRAILER_BYTES = 512


@dataclass(frozen=True, slots=True)
class ReadConfig:
    key: str = field(repr=False)
    proxy_address: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if (type(self.key) is not str or not _API_KEY.fullmatch(self.key)
                or set(self.key).intersection({chr(34), chr(39), chr(92)})
                or self.proxy_address is not None and (
                    type(self.proxy_address) is not str or not _ADDRESS.fullmatch(self.proxy_address))):
            raise ValueError("SX_TORONTO_READ_ENV_INVALID")


def _checked(fd, kind, mode):
    info = os.fstat(fd)
    if (not kind(info.st_mode) or stat.S_IMODE(info.st_mode) != mode
            or info.st_uid != os.geteuid()
            or kind is stat.S_ISREG and info.st_nlink != 1):
        raise ValueError("SX_TORONTO_READ_ENV_UNSAFE")


def _private_bytes(path, filename):
    """One private file, read as plain data; reject symlinks in every component."""
    path = Path(path)
    if not path.is_absolute() or path.name != filename or ".." in path.parts:
        raise ValueError("SX_TORONTO_READ_ENV_PATH")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        directory = os.open("/", flags)
        try:
            for part in path.parts[1:-1]:
                child = os.open(part, flags, dir_fd=directory)
                os.close(directory)
                directory = child
            _checked(directory, stat.S_ISDIR, 0o700)
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                         dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                _checked(stream.fileno(), stat.S_ISREG, 0o600)
                raw = stream.read(8193)
        finally:
            os.close(directory)
    except OSError:
        raise ValueError("SX_TORONTO_READ_ENV_UNSAFE") from None
    if len(raw) > 8192:
        raise ValueError("SX_TORONTO_READ_ENV_INVALID")
    return raw


def _private_fields(path, filename, names):
    raw = _private_bytes(path, filename)
    try:
        lines = raw.decode("ascii").split("\n")
    except UnicodeError:
        raise ValueError("SX_TORONTO_READ_ENV_INVALID") from None
    fields = {}
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if not sep or name not in names or name in fields:
            raise ValueError("SX_TORONTO_READ_ENV_INVALID")
        value = value.removesuffix("\r")
        if len(value) >= 2 and value[0] in (chr(34), chr(39)) and value[-1] == value[0]:
            value = value[1:-1]
        fields[name] = value
    return fields


def load_read_env(path):
    fields = _private_fields(path, "read.env", {KEY, PROXY})
    key, pin = fields.get(KEY, ""), fields.get(PROXY, "")
    return ReadConfig(key, pin.lower() if pin else None)


def _curl_get(url, key):
    return _curl(url, key, "GET")


def _curl(url, key, method, data=None):
    """Ordinary HTTPS call, tried once; credential and body travel in stdin config, not argv.

    With ``data`` the answer's body is kept whatever its status: a refused write must say why.
    """
    args = ["/usr/bin/curl", "-q", "--config", "-", "--request", method,
            "--silent", "--globoff", "--proto", "=https", "--max-redirs", "0",
            "--noproxy", "*", "--connect-timeout", "5", "--max-time", str(_TIMEOUT),
            "--max-filesize", str(MAX_RESPONSE_BYTES), "--header", "Accept: application/json",
            "--write-out", "\n%{http_code}\n%header{retry-after}", "--url", url]
    config = b"" if key is None else f'header = "x-sx-api-key: {key}"\n'.encode("ascii")
    if data is not None:
        quoted = data.replace("\\", "\\\\").replace('"', '\\"')
        config += f'header = "Content-Type: application/json"\ndata-raw = "{quoted}"\n'.encode("ascii")
    # Do not inherit environment options for proxies, TLS, netrc, curl or credentials.
    try:
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env={"LC_ALL": "C"}) as proc:
            try:
                proc.stdin.write(config)
                proc.stdin.close()
                deadline = time.monotonic() + _TIMEOUT + 1
                received = bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    while True:
                        if not selector.select(max(0, deadline - time.monotonic())):
                            raise ValueError
                        block = os.read(proc.stdout.fileno(), 65536)
                        if not block:
                            break
                        received.extend(block)
                        if len(received) > MAX_RESPONSE_BYTES + _MAX_TRAILER_BYTES:
                            raise ValueError
                if proc.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                    raise ValueError
            except BaseException:
                proc.kill()
                raise
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ReadError("TORONTO_TRANSPORT_FAILED") from None
    parts = received.rsplit(b"\n", 2)
    if len(parts) != 3:
        raise ReadError("TORONTO_TRANSPORT_FAILED")
    body, code, retry_after = parts
    if len(body) > MAX_RESPONSE_BYTES or len(code) != 3 or not code.isdigit() or not 100 <= int(code) <= 599:
        raise ReadError("TORONTO_TRANSPORT_FAILED")
    if code != b"200" and data is None:
        return int(code), b"", _retry_delay(retry_after) if code == b"429" else None
    if key is not None:
        _reject_secret_echo(body, key)
    return int(code), bytes(body), None


def _retry_delay(header):
    try:
        value = header.decode("ascii")
        if value.isdecimal():
            return float(int(value)) if len(value) <= 18 else float("inf")
        deadline = parsedate_to_datetime(value)
        if deadline.tzinfo is not None:
            return max(0.0, deadline.timestamp() - time.time())
    except (ValueError, OverflowError):
        pass
    return _DEFAULT_RATE_LIMIT_SECONDS


def _reject_secret_echo(body, key):
    if key.encode("ascii") in body:
        raise ReadError("TORONTO_SECRET_IN_RESPONSE")
    if b"\\" in body:
        # A JSON string can encode an otherwise visible ASCII token as escapes.
        # Compare decoded keys and values before handing the response to MCP.
        try:
            pending = [json.loads(body)]
        except (ValueError, RecursionError):
            raise ReadError("INVALID_RESPONSE") from None
        while pending:
            value = pending.pop()
            if isinstance(value, str) and key in value:
                raise ReadError("TORONTO_SECRET_IN_RESPONSE")
            if isinstance(value, dict):
                pending.extend(value)
                pending.extend(value.values())
            if isinstance(value, list):
                pending.extend(value)


def _transport(paths, gate, request, key=None):
    def get(url, pairs):
        if not isinstance(url, str) or not url.startswith(ORIGIN) or url[len(ORIGIN):] not in paths:
            raise ReadError("TORONTO_ROUTE_DENIED")
        if type(pairs) is not tuple or any(type(pair) is not tuple or len(pair) != 2
                                         or any(type(s) is not str for s in pair) for pair in pairs):
            raise ReadError("TORONTO_QUERY_DENIED")
        encoded = urlencode(pairs)
        target = url if not encoded else url + "?" + encoded
        if len(target) > _MAX_URL:
            raise ReadError("TORONTO_QUERY_TOO_LARGE")
        with gate[0]:
            now = time.monotonic()
            if gate[2] > now:
                return 429, b""
            delay = gate[1] - now
            if delay > 0:
                time.sleep(delay)
            gate[1] = time.monotonic() + _MIN_INTERVAL_SECONDS
            result = request(target, key)
            status, body = result[:2]
            if status == 429:
                retry = result[2] if len(result) == 3 else None
                gate[2] = time.monotonic() + (_DEFAULT_RATE_LIMIT_SECONDS if retry is None else retry)
            return status, body
    return get


def _binding(config, request, *, _gate=None):
    gate = [threading.Lock(), 0.0, 0.0] if _gate is None else _gate
    public = _transport(_PUBLIC, gate, request)
    metadata = SXV3Read(TORONTO, public_transport=public).read("getMetadataObv3")["data"]
    domain = metadata.get("domain")
    if (type(metadata.get("chainId")) is not int or metadata["chainId"] != TORONTO_CHAIN_ID
            or type(domain) is not dict or type(domain.get("chainId")) is not int
            or domain["chainId"] != TORONTO_CHAIN_ID):
        raise ReadError("TORONTO_CHAIN_MISMATCH")
    options = dict(profile=TORONTO, public_transport=public, read_source="TORONTO_HTTPS_GET")
    if config is not None:
        # Use the credential's proxy lookup only for server-side owner selection.
        # Neither the startup response nor the credential is exposed by MCP.
        bootstrap_account = Account(TORONTO, "bootstrap", "bootstrap", "USDC")
        binding = WalletReadBinding(TORONTO, bootstrap_account, TORONTO_CHAIN_ID,
                                    frozenset({WALLET_READ}), proxy_address=config.proxy_address)
        wallet_get = _transport(frozenset({_PROXY}), gate, request, config.key)
        observed = SXSafeRead(binding, lambda method, url, pairs: wallet_get(url, pairs)).read(
            "getUserProxy", profile=TORONTO, account=bootstrap_account, chain_id=TORONTO_CHAIN_ID
        )["data"]
        owner = observed["obv3ProxyWalletAddress"]
        if not isinstance(owner, str) or not _ADDRESS.fullmatch(owner):
            raise ReadError("TORONTO_OWNER_UNAVAILABLE")
        account = Account(TORONTO, owner.lower(), owner.lower(), "USDC")
        safe = observed["multisigSafeAddress"]
        safe_path = None if safe is None else f"/user/multisig/{safe}/info"
        wallet_routes = frozenset({_PROXY} if safe_path is None else {_PROXY, safe_path})
        wallet_transport = _transport(wallet_routes, gate, request, config.key)
        owner_binding = WalletReadBinding(TORONTO, account, TORONTO_CHAIN_ID,
                                          frozenset({WALLET_READ}), owner, safe)
        wallet_reader = SXSafeRead(owner_binding, lambda method, url, pairs: wallet_transport(url, pairs))
        context = dict(profile=TORONTO, account=account, chain_id=TORONTO_CHAIN_ID)

        def wallet():
            proxy = wallet_reader.read("getUserProxy", **context)["data"]
            if proxy["obv3ProxyWalletAddress"] is None or (
                    (proxy["multisigSafeAddress"] or "").lower() != (safe or "").lower()):
                raise ReadError("TORONTO_WALLET_CHANGED")
            info = {} if safe is None else wallet_reader.read(
                "getUserMultisigInfo", safeAddress=safe, **context)["data"]
            return {"proxyDeployed": proxy["deployed"], "safePresent": safe is not None,
                    "threshold": info.get("threshold"), "signerCount": (
                        None if info.get("owners") is None else len(info["owners"])),
                    "pendingState": info.get("pendingState", "UNKNOWN")}

        options.update(account=account, scopes=SCOPES, wallet=wallet,
                       scoped_transport=_transport(_SCOPED, gate, request, config.key))
    return options


async def _serve(server):
    from mcp.server.stdio import stdio_server

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--public-only", action="store_true")
    mode.add_argument("--read-env")
    parser.add_argument("--catalog-discovery", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = None if args.public_only else load_read_env(args.read_env)
        binding = _binding(config, _curl_get)
        if args.catalog_discovery:
            binding["discovery"] = True
        server = build_isolated_server(**binding)
    except (ValueError, OSError):
        # Even unexpected remote error text and local paths stay off stdio/stderr.
        print("SX_TORONTO_STARTUP_BLOCKED", file=sys.stderr)
        return 2
    asyncio.run(_serve(server))
    return 0


if __name__ == "__main__":
    sys.exit(main())
