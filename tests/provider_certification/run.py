"""Certification runner.

    PYTHONPATH=src:tests python -m provider_certification.run --mode offline
    PYTHONPATH=src:tests python -m provider_certification.run --mode read-only \\
        --agent-id <PIN> --out ~/simmer-certification/<run>
    PYTHONPATH=src:tests python -m provider_certification.run --mode sim-write \\
        --agent-id <PIN> --out ~/simmer-certification/<run> \\
        --authorization <owner-file.json> --confirm-run-id <run_id>

Credentials come from the owner's protected file through the central loader
(simmer_master.credentials; path from --credentials-file, else
SIMMER_CREDENTIALS_FILE, else the Agent37 default). The key is never printed or
written. --agent-id, when given, must equal the file's Agent ID. In read-only
mode --sdk-python (interpreter of an isolated venv with the official simmer-sdk)
and --mcp-server (command of the official simmer-mcp server) add the separate
REST/SDK/MCP interface certification (RO-PAR-03, RO-PAR-04). READ_ONLY and SIM_WRITE refuse to run in automation
(CI markers present). Evidence goes to a private directory outside the repository.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import unittest

from .catalog import BY_ID, READ_ONLY_IDS
from .evidence import EvidenceLog
from .safety import AGENT, CertificationRefused, Pacer, Redactor, SimWriteAuthorization, refuse_in_ci


def _offline():
    here = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(str(here), pattern="test_*.py", top_level_dir=str(here.parent))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def _context(args, api_key, log):
    from simmer_master.portfolio import PortfolioReads
    from simmer_master.rest_reads import SimmerRestReads

    from .cert_read_only import Context
    from .provider import ReadOnlyProvider
    client = SimmerRestReads(api_key, authorised_sim_agent_id=args.agent_id, portfolio_enabled=True)
    return Context(provider=ReadOnlyProvider(api_key), reads=PortfolioReads(client), pin=args.agent_id,
                   api_key=api_key, log=log, identity=lambda: client._pin_identity()[1])


def _out_dir(args):
    out = Path(args.out).expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if out == repo or repo in out.parents:
        raise CertificationRefused("EVIDENCE_INSIDE_REPOSITORY", "use a directory outside the checkout")
    if out.exists() and any(out.iterdir()):
        raise CertificationRefused("EVIDENCE_DIRECTORY_NOT_EMPTY")
    return out


def main(argv=None, env=None):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="SIMMER-MASTER provider certification")
    parser.add_argument("--mode", required=True, choices=("offline", "read-only", "sim-write"))
    parser.add_argument("--agent-id")
    parser.add_argument("--out")
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--confirm-run-id")
    parser.add_argument("--credentials-file", type=Path)
    parser.add_argument("--sdk-python", type=Path)
    parser.add_argument("--mcp-server", nargs="+", metavar="ARG")
    args = parser.parse_args(argv)
    if args.mode == "offline":
        return _offline()
    try:
        refuse_in_ci(env)
        from simmer_master.credentials import CredentialError, credentials_path, load_credentials
        try:
            credentials = load_credentials(args.credentials_file or credentials_path(env))
        except CredentialError as exc:
            raise CertificationRefused(exc.code) from None
        api_key = credentials.api_key
        if args.agent_id is None:
            args.agent_id = credentials.agent_id
        elif args.agent_id != credentials.agent_id:
            raise CertificationRefused("AGENT_ID_MISMATCH", "--agent-id differs from the credential file")
        if not AGENT.fullmatch(args.agent_id) or not args.out:
            raise CertificationRefused("ARGUMENTS", "--out is required")
        out = _out_dir(args)
        meta = {"mode": args.mode, "agent_id": args.agent_id,
                "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if args.mode == "read-only":
            log = EvidenceLog(out, redactor=Redactor(credentials.secrets()), meta=meta)
            from .cert_read_only import run_read_only
            ctx = _context(args, api_key, log)
            results = run_read_only(ctx)
            if all(results.get(c) == "PASS" for c in ("RO-ISO-01", "RO-ISO-02", "RO-ISO-03")):
                from .cert_interfaces import certify_interfaces
                certify_interfaces(ctx, sdk_python=args.sdk_python, mcp_command=args.mcp_server,
                                   credentials=credentials)
            summary = log.summary(READ_ONLY_IDS)
        else:
            if args.authorization is None or not args.confirm_run_id:
                raise CertificationRefused("AUTHORIZATION_REQUIRED", "--authorization and --confirm-run-id")
            auth = SimWriteAuthorization.parse(args.authorization.read_bytes())
            if auth.run_id != args.confirm_run_id:
                raise CertificationRefused("AUTHORIZATION_RUN_ID_MISMATCH")
            meta.update(run_id=auth.run_id, market_id=auth.market_id, side=auth.side,
                        buy_amount_sim=auth.buy_amount_sim, max_buys=auth.max_buys, cases=list(auth.cases))
            log = EvidenceLog(out, redactor=Redactor(credentials.secrets()), meta=meta)
            from .cert_sim_write import run_sim_write
            run_sim_write(_context(args, api_key, log), auth, journal_dir=out / "journal",
                          kill_switch_path=out / "kill-switch" / "state.json", pacer=Pacer())
            summary = log.summary([c for c in auth.cases if c in BY_ID])
    except CertificationRefused as exc:
        print(json.dumps({"refused": exc.code, "detail": exc.detail}))
        return 2
    print(json.dumps({"counts": summary["counts"], "evidence": str(out)}))
    return 0 if summary["counts"]["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
