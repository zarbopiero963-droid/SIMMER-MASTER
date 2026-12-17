"""Cross-process durable fence for the exact provider SIM lane, with no egress."""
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
import socket
import sys
from unittest.mock import patch

import httpx
from simmer_master.execution.sim_order import AmbiguousOrder, Order, ProviderSimPost, SimOrders
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal

root, action, step, scenario = Path(sys.argv[1]), *sys.argv[2:5]
pin, fake_key = "fixture-server", "fixture-bearer"
qty_field = "amount" if action == "buy" else "shares"
intent = {"market_id": "fixture-market", "action": action, "side": "no", "venue": "sim",
          "dry_run": False, "idempotency_key": "fixture-server-restart",
          qty_field: "1.5" if step == "different" else "1.25"}
order = Order.parse(intent)
journal = Journal(root, pin, create=step == "first")
get_paths = []
settings = {
    "/api/sdk/user/settings": {"trading_paused": False},
    "/api/sdk/settings": {"sdk_real_trading_enabled": False},
    "/api/sdk/agents/me": {"agent_id": pin, "real_trading_enabled": True},
}

def no_network(*args, **kwargs):
    raise AssertionError("Unexpected real network access")

def provider_read(request):
    assert request.method == "GET"
    assert str(request.url) == "https://api.simmer.markets" + request.url.path
    assert request.headers["authorization"] == "Bearer " + fake_key
    get_paths.append(request.url.path)
    # Stream bytes so the real preflight reads the actual response stream.
    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(settings[request.url.path]).encode()),
                          headers={"Content-Type": "application/json"})

def provider_post(request):
    assert step == "first"
    assert request.method == "POST"
    assert str(request.url) == "https://api.simmer.markets/api/sdk/trade"
    assert request.headers["authorization"] == "Bearer " + fake_key
    assert request.content == order.wire()
    body = json.loads(request.content)
    assert body == {"market_id": intent["market_id"], "action": action, "side": "no",
                    "venue": "sim", "dry_run": False, "idempotency_key": order.wire_key(),
                    qty_field: 1.25}
    with (root / "mock-provider-post.jsonl").open("a", encoding="ascii") as marker:
        marker.write(json.dumps({"pid": os.getpid(), "body": body}) + "\n")
        marker.flush()
        os.fsync(marker.fileno())
    if scenario == "exit":
        os._exit(73)
    if scenario == "timeout":
        raise httpx.ReadTimeout("fixture upstream timeout not exposed", request=request)
    return httpx.Response(int(scenario), headers={"Retry-After": "17"},
                          json={"private": "fixture upstream body not exposed"})

app = SimOrders(journal=journal, pin=pin, api_key=fake_key,
                identity=lambda: {"agent_id": pin}, permit=order, post=ProviderSimPost())
with patch.object(socket.socket, "connect", no_network), \
     patch.object(socket.socket, "connect_ex", no_network), \
     patch.object(socket, "getaddrinfo", no_network), \
     patch("httpx.HTTPTransport", return_value=httpx.MockTransport(provider_read)), \
     patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(provider_post)) as sender:
    try:
        app.call(**intent)
    except AmbiguousOrder as error:
        op = error.operation_id
        result = {"code": error.code, "pid": os.getpid(), "op": op, "http": error.status,
                  "phase": error.phase, "state": journal.operation_status(op)["status"],
                  "msg": str(error)}
        if error.retry_after_ms is not None:
            result["retry_after_ms"] = error.retry_after_ms
    except ProviderError as error:
        result = {"code": error.code, "http": error.status, "phase": error.phase, "msg": str(error)}
    else:
        raise AssertionError("No confirmation may be inferred after failure or replay")
    assert sender.call_count == (1 if step == "first" else 0)
    assert get_paths == list(settings) * (2 if step == "first" else 1)
    print(json.dumps(result))
"""


class ProviderSimRestart(unittest.TestCase):
    def test_synthetic_provider_http_failure_or_process_loss_never_dispatches_again(self):
        for action, scenario in (("buy", "503"), ("sell", "exit")):
            self._verify_no_replay(action, scenario)

    def test_auth_rate_limit_and_timeout_fence_both_sides_across_processes(self):
        for action in ("buy", "sell"):
            for scenario in ("403", "429", "timeout"):
                self._verify_no_replay(action, scenario)

    def _verify_no_replay(self, action, scenario):
        import simmer_master
        source = str(Path(simmer_master.__file__).resolve().parents[1])
        with self.subTest(action=action, scenario=scenario), tempfile.TemporaryDirectory() as directory:
            def run(step, want=0):
                result = subprocess.run(
                    [sys.executable, "-B", "-c", _CHILD, directory, action, step, scenario],
                    env={"HOME": directory, "PYTHONPATH": source}, capture_output=True,
                    text=True, timeout=12, check=False,
                )
                self.assertEqual(result.returncode, want, result.stderr)
                return json.loads(result.stdout) if result.stdout else None

            first = run("first", 73 if scenario == "exit" else 0)
            marker = Path(directory) / "mock-provider-post.jsonl"
            original = marker.read_bytes()
            dispatched, = map(json.loads, original.splitlines())
            exact = run("exact")
            self.assertEqual(exact["code"], "AMBIGUOUS_COMMIT")
            self.assertEqual(exact["state"], "AMBIGUOUS")
            self.assertNotEqual(exact["pid"], dispatched["pid"])
            self.assertIsNone(exact["http"])
            self.assertIsNone(exact["phase"])
            if first is not None:
                self.assertEqual(first["pid"], dispatched["pid"])
                self.assertEqual(first["op"], exact["op"])
                observed_status = int(scenario) if scenario.isdigit() else None
                self.assertEqual(first["code"], "AMBIGUOUS_COMMIT")
                self.assertEqual(first["state"], "AMBIGUOUS")
                self.assertEqual(first["http"], observed_status)
                self.assertEqual(first["phase"], "provider_response" if observed_status is not None else None)
                self.assertNotIn("fixture upstream", first["msg"])
                self.assertNotIn("retry_after_ms", first)
            self.assertEqual(run("different")["code"], "IDEMPOTENCY_CONFLICT")
            self.assertEqual(marker.read_bytes(), original)
