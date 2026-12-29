"""Entrypoint for the existing health-only HTTP OAuth profile on loopback."""
import json
import os
from pathlib import Path
import stat
import sys

import uvicorn

from simmer_master.mcp.http import application
from simmer_master.mcp.oauth import HEALTH_ONLY, HTTPSIntrospection, OAuthGrant
from simmer_master.financial_policy import FinancialBoundaryError, require_sim_process

PORT = 8765


class StartupError(ValueError):
    """Fixed diagnostic codes only; never render paths or config values."""


def _private_credential(file_info, directory_info):
    mode = stat.S_IMODE(file_info.st_mode)
    if not stat.S_ISREG(file_info.st_mode):
        return False
    if not mode & 0o077:
        return True
    # systemd's named-user ACL adds a group-class *mask* to the mode
    # reported by fstat. UID/GID 0 and the private root-owned directory
    # ensure this exception is for a privileged handoff, not a shared file.
    return (mode == 0o440 and file_info.st_uid == file_info.st_gid == 0
            and directory_info is not None
            and stat.S_ISDIR(directory_info.st_mode)
            and directory_info.st_uid == directory_info.st_gid == 0
            and not directory_info.st_mode & 0o027)


def _open_regular_text(path, code):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise StartupError(code)
        stream = os.fdopen(fd, encoding="utf-8")
    except BaseException:
        os.close(fd)
        raise
    return stream


def build(config_path, credentials_dir):
    require_sim_process(os.environ)
    with _open_regular_text(config_path, "CONFIG_SCHEMA") as stream:
        config = json.load(stream)
    if type(config) is not dict or set(config) != {
        "resource", "issuer", "introspection_url", "client_id", "subject",
    } or any(type(value) is not str or not value.strip() for value in config.values()):
        raise StartupError("CONFIG_SCHEMA")
    with _open_regular_text(credentials_dir / "introspection-secret", "CREDENTIAL_NOT_PRIVATE") as stream:
        info = os.fstat(stream.fileno())
        directory_info = credentials_dir.lstat() if stat.S_IMODE(info.st_mode) == 0o440 else None
        if not _private_credential(info, directory_info):
            raise StartupError("CREDENTIAL_NOT_PRIVATE")
        secret = stream.read(4098).removesuffix("\n")
    if len(secret) > 4096 or not secret or any(not 33 <= ord(c) <= 126 for c in secret):
        raise StartupError("CREDENTIAL_FORMAT")
    try:
        verifier = HTTPSIntrospection(config["introspection_url"], config["client_id"], secret)
        grant = OAuthGrant(config["issuer"], config["resource"], config["subject"], verifier, tools=HEALTH_ONLY)
    except (ValueError, TypeError):
        raise StartupError("OAUTH_CONFIG") from None
    try:
        return application(port=PORT, grant=grant, canonical_https_resource=config["resource"])
    except (ValueError, TypeError):
        raise StartupError("RESOURCE_CONFIG") from None


def main():
    try:
        if len(sys.argv) != 1:
            raise ValueError
        directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
        app = build(directory / "oauth.json", directory)
    except (OSError, ValueError, KeyError, TypeError, FinancialBoundaryError) as error:
        code = str(error) if isinstance(error, StartupError) else (
            "INPUT_UNAVAILABLE" if isinstance(error, (OSError, KeyError)) else "STARTUP_REJECTED")
        print(f"Configurazione OAuth/TLS MCP non valida: {code}", file=sys.stderr)
        raise SystemExit(2) from None
    uvicorn.run(app, host="127.0.0.1", port=PORT, proxy_headers=False,
                access_log=False, server_header=False, timeout_keep_alive=5, limit_concurrency=20)


if __name__ == "__main__":
    main()
