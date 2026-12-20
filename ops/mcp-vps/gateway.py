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


def build(config_path, credentials_dir):
    require_sim_process(os.environ)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if type(config) is not dict or set(config) != {
        "resource", "issuer", "introspection_url", "client_id", "subject",
    } or any(type(value) is not str or not value.strip() for value in config.values()):
        raise ValueError("Invalid OAuth configuration")
    with (credentials_dir / "introspection-secret").open(encoding="utf-8") as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise ValueError("Credential must be private")
        secret = stream.read(4097).removesuffix("\n")
    if len(secret) > 4096 or not secret or any(not 33 <= ord(c) <= 126 for c in secret):
        raise ValueError("Invalid credential")
    verifier = HTTPSIntrospection(config["introspection_url"], config["client_id"], secret)
    grant = OAuthGrant(config["issuer"], config["resource"], config["subject"], verifier, tools=HEALTH_ONLY)
    return application(port=PORT, grant=grant, canonical_https_resource=config["resource"])


def main():
    try:
        if len(sys.argv) != 1:
            raise ValueError
        directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
        app = build(directory / "oauth.json", directory)
    except (OSError, ValueError, KeyError, TypeError, FinancialBoundaryError):
        print("Configurazione OAuth/TLS MCP non valida", file=sys.stderr)
        raise SystemExit(2) from None
    uvicorn.run(app, host="127.0.0.1", port=PORT, proxy_headers=False,
                access_log=False, server_header=False, timeout_keep_alive=5, limit_concurrency=20)


if __name__ == "__main__":
    main()
