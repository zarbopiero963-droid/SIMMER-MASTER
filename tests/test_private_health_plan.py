"""Static plan/CLI-contract fixture; no product setup import or execution."""
import argparse
import ast
import contextlib
import io
import json
import sys
import types
import unittest
from pathlib import Path

OPS = Path(__file__).resolve().parents[1] / "src/simmer_master/ops/product_ops.py"
EXISTING = [
    "PRIVATE_STATIC_DIAGNOSTICS", "NON_SECRET_SETUP_BACKUP",
    "INERT_SETUP_DRAFT_RESTORE", "PRIVATE_RESOURCE_OBSERVATION",
    "PINNED_UPDATE_MANIFEST_COMPARISON", "PINNED_RESOURCE_TRANSCRIPT_VERIFICATION",
    "PRIVATE_OBSERVER_SUPERVISION", "BOUNDED_PRIVATE_READONLY_WORKLOAD_SUPERVISION",
    "PRIVATE_CPU_INTERVAL_DIAGNOSTICS", "PRIVATE_CGROUP_LOCAL_DIAGNOSTICS",
    "PRIVATE_READONLY_RECOVERY_ASSESSMENT", "PRIVATE_LOG_FOOTPRINT",
]
CONSULT = ["health-inbox-report", "health-inbox-summary", "health-inbox-query",
           "health-inbox-verify-backup"]
STATE = ["health-inbox-init", "health-inbox-ack", "health-inbox-resolve",
         "health-inbox-backup", "health-inbox-restore"]

def load_selected(path=OPS):
    class SetupError(RuntimeError): pass
    tree = ast.parse(path.read_text())
    selected = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
                and n.name in {"_PrivateParser", "_status", "plan", "main"}]
    if len(selected) != 4:
        raise AssertionError("unexpected plan harness")
    env = {"__doc__": "offline plan fixture", "argparse": argparse, "json": json,
           "sys": sys, "setup": types.SimpleNamespace(SetupError=SetupError),
           "_PUBLICATIONS": ("atomic-v1", "marked-directory-v2"),
           "ATOMIC_PUBLICATION": "atomic-v1"}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), env)
    return env

class TestHealthPlan(unittest.TestCase):
    def setUp(self):
        self.env = load_selected()

    def test_existing_capabilities_unchanged(self):
        plan = self.env["plan"]()
        self.assertEqual(plan["capabilities"], EXISTING + [
            "PRIVATE_HEALTH_INBOX_CONSULTATION", "PRIVATE_HEALTH_INBOX_BACKUP_VERIFY"])
        self.assertEqual(plan["excluded"], [
            "SECRETS", "DATABASES", "TOKEN_OR_GRANT_TRANSFER", "SERVICE_CONTROL",
            "H24", "REMOTE_INGRESS", "PROVIDER_QUALIFICATION"])
        self.assertEqual(plan["service_control_scope"],
                         "NO_EXTERNAL_OR_PERSISTENT_CONTROL; OWN_READONLY_CHILD_ONLY")

    def test_discovery_separates_readout_and_writes(self):
        health = self.env["plan"]()["health_inbox"]
        self.assertEqual(health["consultation_actions"], CONSULT)
        self.assertEqual(health["local_state_actions"], STATE)
        self.assertFalse(set(CONSULT) & set(STATE))
        self.assertEqual(health["windows"], "UNSUPPORTED")
        self.assertEqual(health["timestamp_search"], "UNSUPPORTED_SCHEMA1")
        self.assertEqual(health["consultation_requires"], "POSIX_PRIVATE_DIRECTORY")
        self.assertEqual(health["backup_restore_requires"], "LINUX_PRIVATE_DISJOINT_DESTINATION")
        self.assertEqual(health["operational_certification"], "NOT_RUN")

    def test_no_operational_claim(self):
        plan = self.env["plan"]()
        self.assertEqual(plan["mode"], "PLAN_ONLY")
        self.assertEqual(plan["network"], "NOT_RUN")
        self.assertEqual(plan["provider_calls"], 0)
        self.assertEqual(plan["operational_certification"], "NOT_RUN")
        for key in ("public_ingress", "service_started", "live_enabled", "write_enabled"):
            self.assertIs(plan[key], False)

    def test_independent_results(self):
        plan = self.env["plan"]()
        plan["health_inbox"]["consultation_actions"].append("MUTATED")
        self.assertEqual(self.env["plan"]()["health_inbox"]["consultation_actions"], CONSULT)

    def test_selected_entry_point(self):
        for command in ([], ["plan"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(self.env["main"](command), 0)
            self.assertEqual(json.loads(out.getvalue()), self.env["plan"]())
            self.assertEqual(err.getvalue(), "")

if __name__ == "__main__":
    unittest.main()
