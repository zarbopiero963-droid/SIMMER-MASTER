"""Cross-process replay fence for the offline SIM adapter only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


_CHILD = r"""
import json
import os
from pathlib import Path
import sys

import httpx
from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrders, SimPost
from simmer_master.storage.journal import Journal

root, mode = Path(sys.argv[1]), sys.argv[2]
intent = {
    "market_id": "fixture-market", "action": "buy", "side": "yes", "venue": "sim",
    "dry_run": False, "idempotency_key": "fixture-restart-0001", "amount": "1.25",
}
journal = Journal(root, "fixture-restart", create=(mode != "replay"))

def dispatch(request):
    assert request.method == "POST"
    assert request.url.path == "/api/sdk/trade"
    assert json.loads(request.content)["venue"] == "sim"
    with (root / "mock-dispatch-pids.jsonl").open("a", encoding="ascii") as marker:
        marker.write(json.dumps(os.getpid()) + "\n")
        marker.flush()
        os.fsync(marker.fileno())
    if mode == "abrupt":
        os._exit(73)
    raise httpx.ReadTimeout("inert synthetic timeout", request=request)

adapter = SimOrders(
    journal=journal, pin="fixture-agent", api_key="fixture-only",
    identity=lambda: {"agent_id": "fixture-agent", "real_trading_enabled": False},
    permit=Order.parse(intent), post=SimPost(transport=httpx.MockTransport(dispatch)),
)
try:
    adapter.call(**intent)
except AmbiguousOrder as error:
    print(json.dumps({"pid": os.getpid(), "operation": error.operation_id,
                      "status": journal.operation_status(error.operation_id)["status"]}))
else:
    raise AssertionError("Expected ambiguity without a second transport attempt")
"""


class SimOrderCrossProcess(unittest.TestCase):
    def test_timeout_and_abrupt_exit_do_not_redispatch_in_new_process(self):
        import simmer_master
        source = str(Path(simmer_master.__file__).resolve().parents[1])
        for mode, expected_code in (("timeout", 0), ("abrupt", 73)):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                def run(child_mode):
                    return subprocess.run(
                        [sys.executable, "-B", "-c", _CHILD, directory, child_mode],
                        env={"HOME": directory, "PYTHONPATH": source},
                        timeout=12, capture_output=True, text=True, check=False,
                    )

                first = run(mode)
                self.assertEqual(first.returncode, expected_code, first.stderr)
                marker = Path(directory) / "mock-dispatch-pids.jsonl"
                original = marker.read_bytes()
                dispatched_pid, = map(json.loads, original.splitlines())
                retry = run("replay")
                self.assertEqual(retry.returncode, 0, retry.stderr)
                after = json.loads(retry.stdout)
                self.assertEqual(after["status"], "AMBIGUOUS")
                self.assertNotEqual(after["pid"], dispatched_pid)
                if mode == "timeout":
                    before = json.loads(first.stdout)
                    self.assertEqual(before["pid"], dispatched_pid)
                    self.assertEqual(before["operation"], after["operation"])
                self.assertEqual(marker.read_bytes(), original)
