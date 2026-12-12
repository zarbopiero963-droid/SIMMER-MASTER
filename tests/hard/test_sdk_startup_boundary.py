"""Offline prequalification of the real SIM process entry points."""

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from time import time
import unittest

from simmer_master.financial_policy import FinancialBoundaryError, require_sim_process


ROOT = Path(__file__).resolve().parents[2]
# Explicit contract: fixtures don't shrink automatically when a guard is removed.
RESERVED = (
    "WALLET_PRIVATE_KEY", "SIMMER_PRIVATE_KEY", "SIMMER_WALLET_PRIVATE_KEY",
    "SOLANA_PRIVATE_KEY", "POLYMARKET_PRIVATE_KEY", "OWS_WALLET",
    "SIMMER_MASTER_ENABLE_LIVE", "SIMMER_MASTER_ENABLE_REAL_TRADING",
    "SIMMER_MASTER_ENABLE_EXTERNAL_WALLET", "SIMMER_MASTER_ENABLE_AGENT_WALLET",
    "SIMMER_MASTER_ENABLE_WALLET_SIGNER", "SIMMER_MASTER_ENABLE_BROADCAST",
)
SYNTHETIC_VALUE = "test-marker-not-a-credential"
HARNESS = """
import importlib.abc
import runpy
import sys

class Denied(BaseException):
    pass

def stop(reason):
    print("OFFLINE_GUARD:" + reason, file=sys.stderr, flush=True)
    raise Denied(reason)

class NoSdk(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "simmer_sdk" or fullname.startswith("simmer_sdk."):
            stop("SDK_IMPORT")

def audit(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "socket.sendto",
                 "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"}:
        stop("NETWORK")

assert "simmer_sdk" not in sys.modules
sys.meta_path.insert(0, NoSdk())
sys.addaudithook(audit)
module, *args = sys.argv[1:]
sys.argv = [module, *args]
runpy.run_module(module, run_name="__main__")
"""


class StartupBoundaryTests(unittest.TestCase):
    def test_reserved_names_rejected_by_presence(self):
        require_sim_process({"SIMMER_MASTER_ENABLE_PORTFOLIO": "1"})
        for name in RESERVED:
            for value in ("", "0", SYNTHETIC_VALUE):
                with self.subTest(name=name, value_present=bool(value)):
                    with self.assertRaisesRegex(
                        FinancialBoundaryError, "^SIM runtime refused financial configuration$"
                    ):
                        require_sim_process({name: value})

    def test_fresh_entrypoints_refuse_and_restart_without_network_or_sdk(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # The second invocation reuses the same home/paths. This is a
            # fresh-process rejection check, not a crash or queue-replay trial.
            evidence = root / "receipts"
            base_env = {
                "PATH": os.defpath, "HOME": str(root),
                "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1",
                "SIMMER_MASTER_HTTP_TOKEN_SHA256": "a" * 64,
                "SIMMER_MASTER_HTTP_EXPIRES_AT": str(int(time()) + 600),
            }
            cases = (
                ("simmer_master.mcp_stdio",
                 ("--evidence-dir", str(evidence), "--build-sha", "1" * 40,
                  "--pinned-sdk-sdist", str(root / "not-installed.tar.gz")),
                 "SIM runtime refused financial configuration"),
                ("simmer_master.mcp.http",
                 ("--allow-tool", "sm_get_health", "--enable-simmer-reads",
                  "--evidence-dir", str(evidence), "--build-sha", "1" * 40),
                 "HTTP configuration rejected; verify loopback port, grant and read-only evidence"),
            )
            for module, args, expected in cases:
                for i, name in enumerate(("OWS_WALLET", "WALLET_PRIVATE_KEY")):
                    with self.subTest(module=module, invocation=i):
                        result = subprocess.run(
                            [sys.executable, "-c", HARNESS, module, *args],
                            cwd=root, env={**base_env, name: SYNTHETIC_VALUE},
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=12,
                        )
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertIn(expected, result.stderr)
                        self.assertNotIn("OFFLINE_GUARD:", result.stderr)
                        self.assertNotIn(SYNTHETIC_VALUE, result.stderr)
                        self.assertEqual(result.stdout, "")
                        self.assertFalse(evidence.exists())

            # The same HTTP configuration without the forbidden name must
            # reach the blocked bind. Otherwise its generic CLI error could
            # hide an unrelated invalid configuration (a false positive).
            module, args, _ = cases[1]
            control = subprocess.run(
                [sys.executable, "-c", HARNESS, module, *args],
                cwd=root, env=base_env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=12,
            )
            self.assertNotEqual(control.returncode, 0)
            self.assertIn("OFFLINE_GUARD:NETWORK", control.stderr)
            self.assertTrue(evidence.is_dir())


    def test_offline_replay_accepts_local_fixture_but_refuses_signer_on_resume_run(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            state = root / "state"
            state.mkdir(mode=0o700)
            manifest_path = root / "plan.json"
            manifest_path.write_text(json.dumps({
                "version": 1, "mode": "offline_replay",
                "jobs": [{"job_id": "fixture", "interval_sec": 60,
                          "dataset_ref": "pr14-synthetic-v1"}],
            }), encoding="utf-8")
            env = {"PATH": os.defpath, "HOME": str(root),
                   "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
            plan = ("--manifest", str(manifest_path), "--artifact-sha256", "a" * 64)

            def invoke(*args, wallet=None):
                child_env = dict(env)
                if wallet:
                    child_env[wallet] = SYNTHETIC_VALUE
                result = subprocess.run(
                    [sys.executable, "-c", HARNESS, "simmer_master.ops.cli",
                     "--state-dir", str(state), *args],
                    cwd=root, env=child_env, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, timeout=12,
                )
                self.assertNotIn("OFFLINE_GUARD:", result.stderr)
                self.assertNotIn(SYNTHETIC_VALUE, result.stderr)
                return result

            for name in ("OWS_WALLET", "WALLET_PRIVATE_KEY"):
                denied = invoke("init", wallet=name)
                self.assertEqual(denied.returncode, 2, denied.stderr)
                self.assertIn("Offline replay refused:", denied.stderr)
                self.assertEqual(denied.stdout, "")
                self.assertEqual(list(state.iterdir()), [])

            seeded = invoke("init")
            self.assertEqual(seeded.returncode, 0, seeded.stderr)
            journal = state / "offline-replay.sqlite3"

            def reject_unchanged(args):
                before = journal.read_bytes()
                for name in ("OWS_WALLET", "WALLET_PRIVATE_KEY"):
                    with self.subTest(action=args[0], wallet_name=name):
                        denied = invoke(*args, wallet=name)
                        self.assertEqual(denied.returncode, 2, denied.stderr)
                        self.assertIn("Offline replay refused:", denied.stderr)
                        self.assertEqual(denied.stdout, "")
                        self.assertEqual(journal.read_bytes(), before)
                        self.assertEqual(list(state.iterdir()), [journal])

            reject_unchanged(("resume", *plan))
            for args in (("resume", *plan), ("run", *plan, "--once")):
                result = invoke(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
            status = invoke("status")
            self.assertEqual(status.returncode, 0, status.stderr)
            report = json.loads(status.stdout)
            self.assertEqual((report["paused"], report["total"]), (False, 1))
            with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as db:
                self.assertEqual(db.execute("SELECT job, digest FROM schedule").fetchall(),
                                 [("fixture", "694172222acc981a8cf537ca55d09c35ccff9680c14a767b49657e022dc8ffc3")])
            reject_unchanged(("run", *plan, "--once"))


if __name__ == "__main__":
    unittest.main()
