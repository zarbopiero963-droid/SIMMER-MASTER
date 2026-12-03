import ast
from configparser import ConfigParser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ServiceBoundary(unittest.TestCase):
    def test_queue_service_is_explicitly_local_only(self):
        unit = ConfigParser(interpolation=None, strict=False)
        with (ROOT / "ops/atlas.service").open() as source:
            unit.read_file(source)
        service = unit["Service"]
        self.assertIn("-m qa.atlas.queue_worker ", service["ExecStart"])
        self.assertNotIn("mcp_stdio", service["ExecStart"])
        self.assertNotIn("openclaw", service["ExecStart"])
        self.assertEqual(service["RestrictAddressFamilies"].split(), ["AF_UNIX"])
        self.assertEqual(service["IPAddressDeny"], "any")
        self.assertNotIn("IPAddressAllow", service)
        self.assertEqual(service["NoNewPrivileges"], "yes")

    def test_queue_imports_no_network_client_or_subprocess(self):
        worker = ast.parse((ROOT / "qa/atlas/queue_worker.py").read_text())
        imported = set()
        for node in ast.walk(worker):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertFalse(imported & {"http", "httpx", "requests", "urllib", "subprocess", "mcp"})
        calls = [node for node in ast.walk(worker) if isinstance(node, ast.Call)
                 and ast.unparse(node.func) == "socket.socket"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.unparse(calls[0].args[0]), "socket.AF_UNIX")
