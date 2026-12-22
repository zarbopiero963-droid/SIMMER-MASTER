"""Explicit local administration profile; not a public HTTP/OAuth service."""

from simmer_master.mcp import sdk_compat
import argparse
import json
import sqlite3
import os
import stat
from time import time


class LocalObservation:
    """Read only fixed observation fields from a trusted supervisor output."""
    def __init__(self, path):
        self.path = path

    def __call__(self, scope):
        result = {"service_health": None, "feed_freshness": None, "restarts": None,
                  "status": "UNOBSERVED", "live": False}
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as file:
                meta = os.fstat(file.fileno())
                if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                        or meta.st_mode & 0o077 or meta.st_size > 4096):
                    return result
                raw = file.read(4097)
                if len(raw) > 4096:
                    return result
            data = json.loads(raw)
            now = int(time())
            state, observed, feed, restarts = (data[k] for k in ("service_health", "observed_at",
                                                                "last_feed_at", "restarts"))
            if (state not in ("UP", "DOWN") or type(observed) is not int
                    or not 0 <= observed <= now or type(restarts) is not int or restarts < 0
                    or (feed is not None and (type(feed) is not int or not 0 <= feed <= observed))
                    or data.get("scope") != {k: v for k,v in scope.items() if k not in ("tool","client")}):
                return result
            return {"service_health": state if now-observed <= 60 else None,
                    "feed_freshness": None if feed is None else now-feed,
                    "restarts": restarts, "status": "OBSERVED" if now-observed <= 60 else "STALE",
                    "live": False}
        except (OSError, ValueError, TypeError, KeyError):
            return result

from .admin import AdminDenied, AdminStore, LegacyDiagnosticsGate, Principal, exact_scope
from ..multiprovider.ledger import Account

READ_TOOLS = {"sm_admin_dashboard", "sm_admin_ledger_export"}


class LocalProfile:
    def __init__(self, store, principal, *, health=None, account=None, ledger_path=None):
        self.store, self.principal = store, principal
        self.health, self.account, self.ledger_path = health, account, ledger_path

    def dispatch(self, scope, tool):
        exact_scope(scope)
        if tool not in READ_TOOLS or tool != scope["tool"]:
            raise AdminDenied("Unknown local tool")
        # No cached decisions: this check is performed on each call.
        if not self.store.authorized(self.principal, scope):
            raise AdminDenied("Scope not granted")
        if tool == "sm_admin_dashboard":
            if self.health is None:
                return {"service_health": None, "feed_freshness": None, "restarts": None,
                        "status": "UNOBSERVED", "live": False}
            return self.health(scope)
        if (self.account is None or self.ledger_path is None
                or scope["agent"] != "account-level" or scope["strategy"] != "account-level"
                or scope["account"] != self.account.account
                or scope["mode"] != self.account.profile.environment.value
                or scope["venue"] != self.account.profile.provider):
            raise AdminDenied("No exact local ledger binding")
        from contextlib import closing
        from pathlib import Path
        uri = Path(self.ledger_path).absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            db.execute("BEGIN")
            row = db.execute("SELECT scale,units FROM mp_balance_v1 WHERE scope=?",
                             (self.account.key(),)).fetchone()
            if row is None:
                raise AdminDenied("Local ledger account not found")
            (held,) = db.execute("SELECT COALESCE(SUM(units),0) FROM mp_reservation_v1 "
                                 "WHERE scope=? AND active=1", (self.account.key(),)).fetchone()
        scale, total = row
        if not 0 <= held <= total:
            raise AdminDenied("Ledger invariant failed")
        return {"source": "local_mp_ledger", "scope": scope, "portfolio": self.account.portfolio,
                "currency": self.account.currency, "scale": scale,
                "available": total-held, "held": held, "total": total}


def make_server(profile):
    mcp = sdk_compat.new_admin_server("simmer-master-local-admin")
    store, principal = profile.store, profile.principal

    if principal.role in {"admin", "owner"}:
        @sdk_compat.register_admin_tool(mcp)
        def sm_admin_propose_grant(scope: dict[str, str], expires: int) -> str:
            """Propose an exact local grant for owner confirmation, not an upstream action."""
            return store.propose(principal, "issue", scope=scope, expires=expires)

        @sdk_compat.register_admin_tool(mcp)
        def sm_admin_propose_revoke(grant_id: str) -> str:
            """Propose revocation of a local grant; owner confirms outside MCP."""
            return store.propose(principal, "revoke", grant_id=grant_id)

    if principal.role in {"owner", "auditor"}:
        @sdk_compat.register_admin_tool(mcp)
        def sm_admin_audit() -> list:
            """Read up to 100 recent local administrative audit entries."""
            return store.audit(principal)

    @sdk_compat.register_admin_tool(mcp)
    def sm_admin_dashboard(scope: dict[str, str]) -> dict:
        """Fetch current locally observed dashboard data for an exact grant."""
        return profile.dispatch(scope, "sm_admin_dashboard")

    @sdk_compat.register_admin_tool(mcp)
    def sm_admin_ledger_export(scope: dict[str, str]) -> dict:
        """Export reconciled integer balances from the operator-bound ledger account."""
        return profile.dispatch(scope, "sm_admin_ledger_export")

    return mcp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--client", required=True, help="Local trusted launcher identity")
    sub = parser.add_subparsers(dest="action", required=True)
    serve = sub.add_parser("mcp")
    serve.add_argument("--role", choices=["admin", "auditor", "operator"], required=True)
    serve.add_argument("--ledger")
    serve.add_argument("--observation", help="Private JSON output of local supervision")
    serve.add_argument("--account-key")
    diagnostics = sub.add_parser("diagnostics")
    for dimension in ("account", "agent", "strategy", "venue"):
        diagnostics.add_argument("--" + dimension, required=True)
    panel = sub.add_parser("panel")
    panel.add_argument("--confirm")
    args = parser.parse_args()
    store = AdminStore(args.db)
    if args.action == "panel":
        import sys
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            parser.error("Owner panel requires an interactive local terminal")
        owner = Principal(args.client, "owner")
        if not args.confirm:
            print(json.dumps(store.audit(owner), indent=2))
        else:
            preview = store.confirmation_preview(owner, args.confirm)
            print(json.dumps(preview, indent=2))
            if input("Type the proposal ID to confirm this local change: ").strip() != args.confirm:
                parser.error("Confirmation cancelled")
            peers = tuple(row["grant_id"] for row in preview.get("affected_grants", []))
            result = store.confirm(owner, args.confirm, displayed_peers=peers)
            print(json.dumps(result) if isinstance(result, dict) else result)
        return
    if args.action == "diagnostics":
        from anyio import run
        from ..mcp_stdio import build_server
        from ..rest_reads import SimmerRestReads
        from .stdio import serve as serve_stdio

        def no_transport(*_, **__):
            raise AssertionError("This diagnostic profile has no provider transport")

        gate = LegacyDiagnosticsGate(store, Principal(args.client, "operator"),
                                     account=args.account, agent=args.agent,
                                     strategy=args.strategy, venue=args.venue)
        reads = SimmerRestReads(transport=no_transport)
        return run(serve_stdio, build_server(reads, sdk_status_enabled=True, local_admin_gate=gate))
    if bool(args.ledger) != bool(args.account_key):
        parser.error("--ledger and --account-key must be set together")
    profile = LocalProfile(store, Principal(args.client, args.role),
                           ledger_path=args.ledger,
                           health=LocalObservation(args.observation) if args.observation else None,
                           account=Account.from_key(args.account_key) if args.account_key else None)
    make_server(profile).run(transport="stdio")


if __name__ == "__main__":
    main()
