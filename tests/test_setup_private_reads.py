"""Offline preflight of the private readers: synthetic files, no provider I/O."""
import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import httpx
from mcp import types

from simmer_master.multiprovider import (kalshi_owner_balance_stdio, polymarket_owner_positions_stdio,
                                         sx_mainnet_owner_account_stdio,
                                         sx_mainnet_owner_balance_stdio)
from simmer_master.ops import product_setup as setup, profile_setup as profiles

SECRET = "synthetic-Private-Value"
WALLET = "0x" + "ab" * 20
MODULES = {"POLYMARKET_OWNER_POSITIONS": polymarket_owner_positions_stdio,
           "SX_MAINNET_OWNER_BALANCE": sx_mainnet_owner_balance_stdio,
           "SX_MAINNET_OWNER_ACCOUNT": sx_mainnet_owner_account_stdio,
           "KALSHI_OWNER_BALANCE": kalshi_owner_balance_stdio}
FILES = {"POLYMARKET_OWNER_POSITIONS": ("wallet", WALLET + "\n"),
         "SX_MAINNET_OWNER_BALANCE": ("mainnet-read.env",
             f"SX_MAINNET_READ_API_KEY={SECRET}\nSX_MAINNET_EXPECTED_PROXY_ADDRESS={WALLET}\n"),
         "SX_MAINNET_OWNER_ACCOUNT": ("mainnet-account-read.env",
             f"SX_MAINNET_READ_API_KEY={SECRET}\nSX_MAINNET_EXPECTED_SAFE_ADDRESS={WALLET}\n"),
         "KALSHI_OWNER_BALANCE": ("kalshi-production-read.env", f"KALSHI_PRODUCTION_READ_KEY_ID={SECRET}\n")}


@unittest.skipUnless(os.name == "posix", "private file checks need POSIX")
class PrivateReadCheckTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        key = Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        self.write("kalshi-production-read.key", key)
        self.paths = {name: self.write(*spec) for name, spec in FILES.items()}
        # No client may be built and no process started: the check has nothing to send.
        for target in (patch.object(httpx, "AsyncClient", side_effect=AssertionError("network")),
                       patch.object(httpx, "Client", side_effect=AssertionError("network")),
                       patch("subprocess.Popen", side_effect=AssertionError("process"))):
            target.start()
            self.addCleanup(target.stop)

    def write(self, name, text, mode=0o600):
        path = self.root / name
        path.write_text(text)
        path.chmod(mode)
        return path

    def cli(self, *args, receipt="MATCHED_LOCAL_INSTALL_RECEIPT"):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(setup, "_artifact", return_value=receipt), patch.object(setup, "_resources", return_value={}), \
                patch.object(setup.uvicorn, "run", side_effect=AssertionError("listener")), \
                redirect_stdout(out), redirect_stderr(err):
            code = setup.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def check(self, name, path, **kw):
        return self.cli("--check-private-read", name, "--private-file", str(path), "--release-dir", "/private/release",
                        "--artifact-sha256", "a" * 64, **kw)

    def test_the_owners_two_original_sx_files_are_checked_in_place(self):
        reader = sx_mainnet_owner_account_stdio
        key = self.write(reader.KEY_FILE, SECRET)
        code, out, err = self.check("SX_MAINNET_OWNER_ACCOUNT", key)
        self.assertNotEqual(code, 0)
        self.assertIn("PRIVATE_FILE_MISSING_OR_UNSAFE", out + err)
        self.write(reader.SAFE_FILE, WALLET)
        code, out, err = self.check("SX_MAINNET_OWNER_ACCOUNT", key)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["private_file"], "VALID_FORMAT_AND_PERMISSIONS")
        for private in (SECRET, WALLET, reader.KEY_FILE, reader.SAFE_FILE, str(self.root)):
            self.assertNotIn(private, out)

    def test_inventory_matches_the_readers_and_their_guides(self):
        self.assertEqual(set(profiles.PRIVATE_READS), set(MODULES))
        docs = Path(__file__).parents[1]
        for name, module in MODULES.items():
            plan = profiles.private_read_plan(name)
            self.assertEqual(plan["module"], module.__name__)
            self.assertEqual(profiles.PRIVATE_READS[name][2], tuple(module.NAMES))
            self.assertIn(module.__name__, (docs / plan["guide"]).read_text(encoding="utf-8"))
            self.assertFalse(plan["account_access"] or plan["execution_enabled"] or plan["service_started"])
        self.assertEqual(setup.plan()["private_reads"], [profiles.private_read_plan(n) for n in MODULES])
        for bad in ("SX_TORONTO", "", None, []):
            with self.assertRaisesRegex(profiles.ProfileSetupError, "^PRIVATE_READ_NOT_SUPPORTED$"):
                profiles.private_read_plan(bad)

    def test_retired_private_read_fails_before_load_or_release_check(self):
        name = "SIMMER_OWNER_ACCOUNTING"
        with self.assertRaisesRegex(profiles.ProfileSetupError,"^PRIVATE_READ_NOT_SUPPORTED$"):
            profiles.private_read_plan(name)
        with self.assertRaisesRegex(profiles.ProfileSetupError,"^PRIVATE_READ_NOT_SUPPORTED$"):
            profiles._private_server(name,self.root / "not-present")
        with patch.object(profiles,"_private_server",side_effect=AssertionError("opened")) as server:
            with self.assertRaisesRegex(profiles.ProfileSetupError,"^PRIVATE_READ_NOT_SUPPORTED$"):
                asyncio.run(profiles.inspect_private_read(name,self.root / "not-present"))
            server.assert_not_called()
        with patch.object(setup,"_artifact",side_effect=AssertionError("artifact")) as artifact, \
                redirect_stdout(io.StringIO()) as out,redirect_stderr(io.StringIO()) as err:
            self.assertEqual(setup.main(["--check-private-read",name,"--private-file",str(self.root / "not-present")]),2)
            artifact.assert_not_called();self.assertEqual(out.getvalue(),"")
            self.assertEqual(json.loads(err.getvalue())["code"],"ARGUMENTS_INVALID")
            self.assertNotIn(name,err.getvalue());self.assertNotIn(str(self.root),err.getvalue())

    def test_valid_file_passes_without_sending_or_showing_anything(self):
        for name, path in self.paths.items():
            with self.subTest(name=name):
                code, out, err = self.check(name, path)
                self.assertEqual((code, err), (0, ""))
                report = json.loads(out)
                self.assertEqual((report["mode"], report["private_file"], report["descriptor_check"]),
                                 ("OFFLINE_PRIVATE_READ_CHECK", "VALID_FORMAT_AND_PERMISSIONS", "PASS"))
                self.assertEqual(report["tool_names"], sorted(MODULES[name].NAMES))
                self.assertEqual((report["provider_calls"], report["tools_call"], report["authentic_provider"],
                                  report["owner_environment_and_key_scope"], report["local_launch_ready"]),
                                 (0, "NOT_RUN", "NOT_RUN", "NOT_VERIFIED", False))
                for private in (SECRET, WALLET[2:], str(self.root), path.name):
                    self.assertNotIn(private, out)

    def test_wrong_file_gets_a_fixed_code_and_no_value(self):
        for name, path in self.paths.items():
            good = path.read_text()
            cases = [("missing", lambda: path.unlink()), ("open", lambda: path.chmod(0o644)),
                     ("format", lambda: path.write_text(SECRET + " ?"))]
            for case, damage in cases:
                self.write(path.name, good)
                damage()
                with self.subTest(name=name, case=case):
                    code, out, err = self.check(name, path)
                    self.assertEqual((code, out), (2, ""))
                    self.assertEqual(json.loads(err)["code"], "PRIVATE_FILE_FORMAT" if case == "format"
                                     else "PRIVATE_FILE_MISSING_OR_UNSAFE")
                    self.assertNotIn(SECRET, err)
                    self.assertNotIn(str(self.root), err)
        key = self.root / "kalshi-production-read.key"
        for damage, expected in ((lambda: key.write_text(""), "PRIVATE_FILE_FORMAT"),
                                 (key.unlink, "PRIVATE_FILE_MISSING_OR_UNSAFE")):
            good = key.read_text()
            damage()
            code, out, err = self.check("KALSHI_OWNER_BALANCE", self.write(*FILES["KALSHI_OWNER_BALANCE"]))
            self.assertEqual((code, out, json.loads(err)["code"]), (2, "", expected))
            self.write(key.name, good)
        with patch.object(profiles, "_private_server", side_effect=RuntimeError(SECRET)):
            code, out, err = self.check("KALSHI_OWNER_BALANCE", self.paths["KALSHI_OWNER_BALANCE"])
        self.assertEqual((code, json.loads(err)["code"]), (2, "PRIVATE_FILE_DENIED"))
        self.assertNotIn(SECRET, err)
        for path in ("relative-private", self.root / ".." / self.root.name / "wallet"):
            code, out, err = self.check("POLYMARKET_OWNER_POSITIONS", path)
            self.assertEqual((code, json.loads(err)["code"]), (2, "PRIVATE_FILE_PATH_OR_NAME"))
        path = self.write("mainnet-read.env", f"SX_MAINNET_READ_API_KEY={SECRET}\n")
        code, out, err = self.check("SX_MAINNET_OWNER_BALANCE", path)
        self.assertEqual((code, json.loads(err)["code"]), (2, "PRIVATE_FILE_FORMAT"))
        code, out, err = self.check("SX_MAINNET_OWNER_BALANCE", self.paths["KALSHI_OWNER_BALANCE"])
        self.assertEqual((code, json.loads(err)["code"]), (2, "PRIVATE_FILE_PATH_OR_NAME"))

    def test_file_is_not_opened_before_release_and_environment_checks(self):
        name, path = "SX_MAINNET_OWNER_BALANCE", self.paths["SX_MAINNET_OWNER_BALANCE"]
        with patch.object(profiles, "_private_server", side_effect=AssertionError("opened")):
            code, out, _ = self.check(name, path, receipt="RECEIPT_MISMATCH")
            self.assertEqual((code, json.loads(out)["code"]), (2, "LOCAL_RELEASE_RECEIPT_NOT_VERIFIED"))
            with patch.dict(os.environ, {"SIMMER_MASTER_ENABLE_LIVE": "false"}):
                code, _, err = self.check(name, path)
            self.assertEqual((code, json.loads(err)["code"]), (2, "FINANCIAL_CONFIGURATION_DENIED"))
            tail = ["--release-dir", "/private/release", "--artifact-sha256", "a" * 64]
            for args in (["--check-private-read", name, *tail], ["--check-private-read", name, "--private-file", str(path)],
                         ["--plan", "--private-file", str(path)], ["--private-file", str(path)],
                         ["--check-public-profile", "SX_MAINNET_PUBLIC", "--private-file", str(path), *tail],
                         ["--check-private-read", name, "--private-file", str(path), "--config-dir", "/x", *tail]):
                code, out, err = self.cli(*args)
                self.assertEqual((code, out, json.loads(err)["code"]), (2, "", "ACTION_ARGUMENTS"))
                self.assertNotIn(str(self.root), err)

    def test_unforeseen_failure_has_a_fixed_code_in_both_checks(self):
        public = ("--check-public-profile", "SX_MAINNET_PUBLIC", "--release-dir", "/private/release",
                  "--artifact-sha256", "a" * 64)
        runs = (lambda: self.check("KALSHI_OWNER_BALANCE", self.paths["KALSHI_OWNER_BALANCE"]), lambda: self.cli(*public))
        for error, code in ((RuntimeError(SECRET), "LOCAL_CHECK_FAILED"), (KeyError(SECRET), "LOCAL_CHECK_FAILED"),
                            (setup.FinancialBoundaryError(SECRET), "SETUP_FAILED")):
            for run in runs:
                with self.subTest(error=type(error).__name__), patch.object(profiles, "_descriptors", side_effect=error):
                    status, out, err = run()
                    self.assertEqual((status, out, json.loads(err)["code"]), (2, "", code))
                    self.assertNotIn(SECRET, err)
        for run in runs:
            with patch.object(profiles, "_descriptors", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                run()

    def test_unexpected_tool_is_refused(self):
        name = "KALSHI_OWNER_BALANCE"
        provider, module, _, guide = profiles.PRIVATE_READS[name]
        with patch.object(profiles, "PRIVATE_READS", {name: (provider, module, ("sm_other",), guide)}), \
                self.assertRaisesRegex(profiles.ProfileSetupError, "^DESCRIPTOR_INVENTORY_MISMATCH$"):
            asyncio.run(profiles.inspect_private_read(name, self.paths[name]))

    def test_a_tool_call_on_the_checked_server_only_reaches_the_refusal(self):
        for name, path in self.paths.items():
            with self.subTest(name=name), patch.object(
                    profiles, "_deny_io", side_effect=profiles.ProfileSetupError("PREFLIGHT_NETWORK_DENIED")) as deny:
                server = profiles._private_server(name, path)
                call = server.get_request_handler("tools/call").handler
                result = asyncio.run(call(None, types.CallToolRequestParams(name=MODULES[name].NAMES[0], arguments={})))
                self.assertTrue(result.is_error)
                deny.assert_called_once()


if __name__ == "__main__":
    unittest.main()
