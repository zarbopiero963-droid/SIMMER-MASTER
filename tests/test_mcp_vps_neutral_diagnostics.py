"""Offline-only checks for neutral health gateway startup and diagnostics."""
import ast
import json
import os
import platform
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "ops/mcp-vps/preflight.py"
GATEWAY = ROOT / "ops/mcp-vps/gateway.py"


def _preflight():
    mod = types.ModuleType("neutral_preflight_fixture")
    exec(compile(PREFLIGHT.read_text(encoding="utf-8"), str(PREFLIGHT), "exec"), mod.__dict__)
    return mod


class PreflightDiagnosticFailures(unittest.TestCase):
    def _report(self, pid_error=None, distro_error=None, socket_error=None, distro_probe=None):
        mod = _preflight()
        path = MagicMock()
        path.exists.return_value = not isinstance(pid_error, FileNotFoundError)
        path.read_text.return_value = "systemd"
        if pid_error is not None:
            path.read_text.side_effect = pid_error
        sock = MagicMock()
        sock.__enter__.return_value = sock
        factory = MagicMock(return_value=sock)
        if socket_error is not None:
            factory.side_effect = [socket_error, sock]
        distro = MagicMock(return_value={"ID": "debian"})
        if distro_error is not None:
            distro.side_effect = distro_error
        if distro_probe is not None:
            distro.side_effect = distro_probe
        with patch.object(mod.sys, "platform", "linux"), patch.object(mod, "Path", return_value=path), \
                patch.object(mod.platform, "freedesktop_os_release", distro), \
                patch.object(mod.socket, "socket", factory), \
                patch.object(mod.platform, "machine", return_value="x86_64"), \
                patch.object(mod.shutil, "which", return_value=None), \
                patch.object(mod.shutil, "disk_usage", return_value=types.SimpleNamespace(free=1234)), \
                patch.object(mod.os, "sysconf", return_value=4096, create=True):
            result = mod.report()
        self.assertEqual(result["dns_tls_external"], "NOT_RUN")
        self.assertEqual(result["disk_free_bytes"], 1234)
        return result, factory, sock

    def test_unknown_pid_is_not_false_or_exception(self):
        for error in (FileNotFoundError(2, "missing"), PermissionError(13, "denied"),
                      UnicodeDecodeError("utf8", b"\xff", 0, 1, "invalid")):
            with self.subTest(error=type(error).__name__):
                self.assertIsNone(self._report(pid_error=error)[0]["systemd_pid1"])

    def test_unknown_os_is_not_target_family(self):
        result, _, _ = self._report(distro_error=OSError(2, "missing"))
        self.assertIsNone(result["os"])
        self.assertFalse(result["target_family"])

    def test_invalid_os_release_utf8_does_not_abort_report(self):
        real_probe = platform.freedesktop_os_release
        with tempfile.TemporaryDirectory(prefix="neutral-os-release-") as dirname:
            path = Path(dirname) / "os-release"
            path.write_bytes(b"ID=debian\nNAME=\xff\n")
            with patch.object(platform, "_os_release_cache", None), \
                    patch.object(platform, "_os_release_candidates", [str(path)]):
                result, factory, _ = self._report(distro_probe=real_probe)
        self.assertIsNone(result["os"])
        self.assertFalse(result["target_family"])
        self.assertEqual(factory.call_count, 2)

    def test_first_socket_failure_does_not_skip_second_check(self):
        result, factory, sock = self._report(socket_error=PermissionError(13, "DUMMY_PRIVATE_TEXT"))
        self.assertEqual(result["ports"], {"127.0.0.1:8765": "BLOCKED_ERRNO_13",
                                           "0.0.0.0:443": "BIND_AVAILABLE_AT_CHECK"})
        self.assertEqual(factory.call_count, 2)
        sock.bind.assert_called_once_with(("0.0.0.0", 443))
        self.assertNotIn("DUMMY_PRIVATE_TEXT", json.dumps(result))


def _fifo_child(directory):
    # Load only the actual health-only startup functions; no application import.
    tree = ast.parse(GATEWAY.read_text(encoding="utf-8"))
    ns = {"json": json, "os": os, "stat": stat, "Path": Path, "sys": sys,
          "PORT": 8765, "require_sim_process": Mock(), "HEALTH_ONLY": ("health",),
          "HTTPSIntrospection": Mock(return_value=object()), "OAuthGrant": Mock(return_value=object()),
          "application": Mock(return_value=object()), "uvicorn": types.SimpleNamespace(run=Mock()),
          "FinancialBoundaryError": type("FinancialBoundaryError", (Exception,), {})}
    nodes = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))
             and node.name in {"StartupError", "_private_credential", "_open_regular_text", "build", "main"}]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(GATEWAY), "exec"), ns)
    print("READY", flush=True)
    with patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": str(directory)}, clear=True), \
            patch.object(sys, "argv", ["fixture"]):
        try:
            ns["main"]()
            result = 0
        except SystemExit as exc:
            result = exc.code
    print(json.dumps({"exit": result, "listener": ns["uvicorn"].run.call_count}))


@unittest.skipUnless(sys.platform == "linux" and hasattr(os, "mkfifo"), "Linux FIFO fixture")
class GatewayStartupFileTypes(unittest.TestCase):
    def _case(self, fifo_name, expected_exit, expected_listener):
        with tempfile.TemporaryDirectory(prefix="neutral-startup-") as dirname:
            directory = Path(dirname)
            config = directory / "oauth.json"
            secret = directory / "introspection-secret"
            config.write_text(json.dumps({"resource": "https://neutral.invalid/mcp",
                                          "issuer": "https://neutral.invalid",
                                          "introspection_url": "https://neutral.invalid/introspection",
                                          "client_id": "fixture", "subject": "fixture"}), encoding="utf-8")
            secret.write_text("fixture-dummy", encoding="utf-8")
            secret.chmod(0o600)
            if fifo_name is not None:
                target = directory / fifo_name
                target.unlink()
                os.mkfifo(target, 0o600)
            completed = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                        "--neutral-fifo-child", str(directory)],
                                       capture_output=True, text=True, timeout=5, check=True)
            result = json.loads(completed.stdout.splitlines()[-1])
            self.assertEqual(result, {"exit": expected_exit, "listener": expected_listener})
            self.assertNotIn("fixture-dummy", completed.stderr)

    def test_named_fifo_config_rejected_before_listener(self):
        self._case("oauth.json", 2, 0)

    def test_named_fifo_credential_rejected_before_listener(self):
        self._case("introspection-secret", 2, 0)

    def test_regular_files_reach_only_mock_listener(self):
        self._case(None, 0, 1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--neutral-fifo-child":
        _fifo_child(Path(sys.argv[2]))
    else:
        unittest.main()
