"""Rebuild the owner's MCP sign-in from the sealed private baseline, without a new enrolment.

The baseline keeps only the identity: password hash, MFA export, opaque subject
and the public OAuth registration. ``stage`` writes the files of a fresh,
stopped issuer and of its read-only resource server into a new directory, with
new service secrets, so sessions and tokens of any earlier issuer stay invalid.
The baseline is only ever read. Nothing here contacts, starts or publishes anything.
"""
import argparse
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import product_setup as setup
from .product_setup import SetupError

# Bound to the ciphertext by the program that wrote it; not a secret.
_AAD = b"SIMMER-MASTER-OWNER-BASELINE-V1"
_KEY, _SEALED, _COMPLETE = "local-key.bin", "baseline.aesgcm", "COMPLETE"
_POLICY = "TORONTO_CATALOG_ONLY"
_SERVICE = "simmer-master-resource"  # the only client that introspects
_SCOPES = ("openid", "offline_access", "toronto:catalog:read", "toronto:market:read")
_USER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_HASH = re.compile(r"\$argon2id\$v=19\$m=[1-9]\d{3,6},t=[1-9]\d?,p=[1-9]\d?\$[A-Za-z0-9+/]{16,}\$[A-Za-z0-9+/]{32,}")
_UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_HOST = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
_ISSUER = re.compile(rf"https://{_HOST}")
_REDIRECT = re.compile(rf"(?P<origin>https://{_HOST})(?:/(?!\.\.?(?:/|$))[A-Za-z0-9._~-]+)+")
_SHA = re.compile(r"[0-9a-f]{64}")
_CLIENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z"
_SEED = re.compile(rb"[A-Z2-7]{32,}")  # at least 20 bytes once decoded, the issuer's own minimum
_TOTP = re.compile(
    rf"(?:# [^\n]*\n)?\n?totp_configurations:\n    - created_at: (?P<created>{_TIME})\n      last_used_at: (?P<used>null|{_TIME})\n"
    r"      username: (?P<username>[^\n]+)\n      issuer: [A-Za-z0-9][A-Za-z0-9 ._-]{0,63}\n      algorithm: SHA(?:1|256|512)\n"
    # The issuer documents 15 seconds as the shortest period.
    r"      digits: [68]\n      period: (?:1[5-9]|[2-9]\d)\n      secret: (?P<secret>[A-Za-z0-9+/]+={0,2})\n")


def _validate(value):
    """Closed schema: the seal proves who wrote it, this proves we understand all of it."""
    if set(value) != {"identity", "password_hash", "subject", "totp_export", "totp_uri_sha256"}:
        raise ValueError
    identity = value["identity"]
    if set(identity) != {"clients", "issuer", "policy", "resource", "scope", "username"}:
        raise ValueError
    if (not _ISSUER.fullmatch(identity["issuer"]) or identity["policy"] != _POLICY or tuple(identity["scope"]) != _SCOPES
            or identity["resource"] != identity["issuer"] + "/mcp" or not _USER.fullmatch(identity["username"])
            or not _HASH.fullmatch(value["password_hash"]) or not _UUID4.fullmatch(value["subject"])
            or not _SHA.fullmatch(value["totp_uri_sha256"])):
        raise ValueError
    clients = identity["clients"]
    if type(clients) is not dict or not 1 <= len(clients) <= 4:
        raise ValueError
    for name, redirect in clients.items():
        target = _REDIRECT.fullmatch(redirect)
        if (not _CLIENT.fullmatch(name) or name == _SERVICE or target is None or len(redirect) > 512
                or target["origin"] == identity["issuer"]):
            raise ValueError
    export = base64.b64decode(value["totp_export"], validate=True).decode("ascii")
    totp = _TOTP.fullmatch(export)
    # The export repeats the user name: MFA of somebody else must not follow this password.
    if totp is None or totp["username"] != identity["username"]:
        raise ValueError
    seed = base64.b64decode(totp["secret"], validate=True)
    # The right letters are not enough: some lengths are not Base32 at all.
    if not _SEED.fullmatch(seed) or len(base64.b32decode(seed + b"=" * (-len(seed) % 8))) < 20:
        raise ValueError
    for moment in (totp["created"], totp["used"]):
        if moment != "null":
            datetime.fromisoformat(moment)
    setup._config(json.dumps(_resource(value, 18761)))  # what the resource server will accept
    return value


def _resource(baseline, port):
    identity = baseline["identity"]
    return {"schema": 1, "profile": setup.CATALOG, "port": port, "resource": identity["resource"],
            "issuer": identity["issuer"], "introspection_url": identity["issuer"] + "/api/oidc/introspection",
            "introspection_client_id": _SERVICE, "subject": baseline["subject"],
            "discovery": True, "read_env_path": None, "artifact_sha256": None}


def open_baseline(directory):
    """Read, authenticate and validate the baseline; any doubt is one fixed refusal."""
    try:
        fd = setup._directory(directory)
        try:
            if set(os.listdir(fd)) != {_KEY, _SEALED, _COMPLETE}:
                raise SetupError("BASELINE_LAYOUT")
            complete, key, sealed = (setup._file(fd, name, limit, secret=True)
                                     for name, limit in ((_COMPLETE, 16), (_KEY, 32), (_SEALED, 16384)))
        finally:
            os.close(fd)
    except OSError:
        raise SetupError("BASELINE_UNAVAILABLE") from None
    if complete != b"v1\n" or len(key) != 32 or len(sealed) <= 28:
        raise SetupError("BASELINE_LAYOUT")
    try:
        raw = AESGCM(key).decrypt(sealed[:12], sealed[12:], _AAD)
    except InvalidTag:
        raise SetupError("BASELINE_NOT_AUTHENTIC") from None
    try:
        return _validate(setup._json(raw))
    except (ValueError, TypeError, AttributeError):
        raise SetupError("BASELINE_CONTENT") from None


def _digest(secret):
    """The issuer keeps only this; the resource server keeps the secret."""
    salt = secrets.token_bytes(16)
    encoded = [base64.b64encode(part).decode().rstrip("=").replace("+", ".")
               for part in (salt, hashlib.pbkdf2_hmac("sha512", secret.encode(), salt, 310_000))]
    return "$pbkdf2-sha512$310000$" + "$".join(encoded)


def _issuer(baseline, directory, port, client_secret):
    identity = baseline["identity"]
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    clients = [{
        "client_id": name, "client_name": name, "public": True, "redirect_uris": [redirect],
        "scopes": list(_SCOPES), "audience": [identity["resource"]], "authorization_policy": "owner",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "require_pkce": True, "pkce_challenge_method": "S256", "token_endpoint_auth_method": "none",
        "consent_mode": "explicit",
    } for name, redirect in sorted(identity["clients"].items())]
    clients.append({
        "client_id": _SERVICE, "client_name": _SERVICE,
        "client_secret": _digest(client_secret), "public": False, "redirect_uris": [], "scopes": [],
        "grant_types": ["client_credentials"], "response_types": [], "authorization_policy": "one_factor",  # no user: it only introspects
        "introspection_endpoint_auth_method": "client_secret_basic"})
    return {
        "server": {"address": f"tcp://127.0.0.1:{port}"},
        "log": {"level": "warn"},
        "telemetry": {"metrics": {"enabled": False}},
        "authentication_backend": {
            "password_reset": {"disable": True}, "password_change": {"disable": True},
            "file": {"path": str(directory / "users.yml"), "watch": False}},
        "access_control": {"default_policy": "two_factor"},
        "session": {"secret": secrets.token_urlsafe(48), "cookies": [
            {"domain": urlsplit(identity["issuer"]).hostname, "authelia_url": identity["issuer"]}]},
        "storage": {"encryption_key": secrets.token_urlsafe(48), "local": {"path": str(directory / "db.sqlite3")}},
        "notifier": {"disable_startup_check": True, "filesystem": {"filename": str(directory / "notifications.txt")}},
        "webauthn": {"disable": True},
        "identity_providers": {"oidc": {
            "hmac_secret": secrets.token_urlsafe(48), "jwks": [{"key": key}], "enforce_pkce": "always",
            "scopes": {name: {"claims": []} for name in _SCOPES if ":" in name},
            "authorization_policies": {"owner": {"default_policy": "deny", "rules": [
                {"policy": "two_factor", "subject": "user:" + identity["username"]}]}},
            "clients": clients}},
    }


def _write(parent, name, content):
    raw = content if type(content) is bytes else json.dumps(content, indent=1, sort_keys=True).encode() + b"\n"
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=parent)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def stage(directory, destination, *, issuer_port, resource_port):
    """Write a stopped issuer and its resource server; ``COMPLETE`` comes last."""
    for port in (issuer_port, resource_port):
        if type(port) is not int or not 1024 <= port <= 65535:
            raise SetupError("PORT_INVALID")
    if issuer_port == resource_port:
        raise SetupError("PORT_INVALID")
    baseline = open_baseline(directory)
    identity, destination = baseline["identity"], Path(destination)
    client_secret = secrets.token_urlsafe(48)
    issuer = destination / "issuer"
    files = {
        "issuer": {
            # JSON is YAML too: no text is assembled by hand.
            "configuration.yml": _issuer(baseline, issuer, issuer_port, client_secret),
            "users.yml": {"users": {identity["username"]: {
                "disabled": False, "displayname": identity["username"], "password": baseline["password_hash"]}}},
            "totp.yml": base64.b64decode(baseline["totp_export"]),
            "identifiers.yml": {"identifiers": [{"service": "openid", "sector_id": "",
                                                "username": identity["username"], "identifier": baseline["subject"]}]}},
        "resource": {
            setup.CONFIG_FILE: _resource(baseline, resource_port),
            setup.SECRET_FILE: client_secret.encode() + b"\n"},
    }
    try:
        parent = setup._directory(destination.parent)
    except OSError:
        raise SetupError("DESTINATION_UNAVAILABLE") from None
    try:
        # By identity, not by name: even a new directory would alter the baseline.
        if any(os.path.samefile(directory, above) for above in destination.parents):
            raise SetupError("DESTINATION_INSIDE_BASELINE")
        os.mkdir(destination.name, 0o700, dir_fd=parent)
        root = setup._directory(destination)
        try:
            for name, contents in files.items():
                os.mkdir(name, 0o700, dir_fd=root)
                child = setup._directory(destination / name)
                try:
                    for filename, content in contents.items():
                        _write(child, filename, content)
                    os.fsync(child)
                finally:
                    os.close(child)
            setup.load_config(destination / "resource")
            os.fsync(root)
            _write(root, _COMPLETE, b"v1\n")
            os.fsync(root)
        finally:
            os.close(root)
        os.fsync(parent)
    except FileExistsError:
        raise SetupError("DESTINATION_EXISTS") from None
    except OSError:
        raise SetupError("STAGE_INCOMPLETE") from None
    finally:
        os.close(parent)


def main(argv=None):
    parser = setup._PrivateParser(description=__doc__.split("\n")[0])
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("check").add_argument("--baseline", required=True)
    new = actions.add_parser("stage")
    new.add_argument("--baseline", required=True)
    new.add_argument("--destination", required=True)
    new.add_argument("--issuer-port", type=int, required=True)
    new.add_argument("--resource-port", type=int, required=True)
    report = {"service_started": False, "public_ingress": False, "owner_login": "NOT_RUN"}
    try:
        args = parser.parse_args(argv)
        if args.action == "check":
            open_baseline(args.baseline)
            report["mode"] = "BASELINE_AUTHENTIC"
        else:
            stage(args.baseline, args.destination, issuer_port=args.issuer_port, resource_port=args.resource_port)
            report["mode"] = "STAGED_NOT_STARTED"
    except SetupError as error:
        print(json.dumps(report | {"mode": "BLOCKED", "code": str(error)}), file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print(json.dumps(report | {"mode": "BLOCKED", "code": "OWNER_AUTH_FAILED"}), file=sys.stderr)
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
