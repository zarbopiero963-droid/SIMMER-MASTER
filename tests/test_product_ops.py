"""Offline PRODUCT-OPS tranche tests. Only synthetic local setup material."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.ops import product_ops as ops, product_setup as setup


class PrivateOpsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config"
        self.config.mkdir(mode=0o700)
        self.backup = self.root / "backup"
        self.restored = self.root / "restored"
        self.write_config(setup.CATALOG)
        # These are genuine forbidden file types in the controlled fixture:
        # a read of one would either violate the spy or fail the schema guard.
        (self.config / setup.SECRET_FILE).symlink_to(self.root / "missing")
        for module, name in [(setup, 'load_read_env'), (setup, '_assemble'), (setup, '_port_status'),
                             (setup.toronto_http, 'application'), (setup.toronto_account_http, 'application'),
                             (socket, 'socket'), (subprocess, 'Popen')]:
            capture = patch.object(module, name, side_effect=AssertionError("PROHIBITED_OPERATION"))
            mock = capture.start()
            self.addCleanup(capture.stop)
            self.addCleanup(mock.assert_not_called)

    def write_config(self, profile, **changes):
        values = {"schema": 1, "profile": profile, "port": 18761,
                  "resource": "https://private.example.test" + ("/mcp/account" if profile == setup.ACCOUNT else "/mcp"),
                  "issuer": "https://auth.example.test/realms/private",
                  "introspection_url": "https://auth.example.test/realms/private/introspect",
                  "introspection_client_id": "fixture-private-client", "subject": "fixture-private-owner",
                  "discovery": profile == setup.CATALOG,
                  "read_env_path": str(self.root / "not-read" / "read.env") if profile == setup.ACCOUNT else None,
                  "artifact_sha256": "a" * 64} | changes
        self.source = self.config / setup.CONFIG_FILE
        self.source.write_text(json.dumps(values))
        self.source.chmod(0o600)
        return values

    def redact(self, report):
        for private in (str(self.root), "private.example.test", "fixture-private-owner", "fixture-private-client",
                        "a" * 64):
            self.assertNotIn(private, str(report))
        self.assertFalse(report["live_enabled"])
        self.assertFalse(report["public_ingress"])
        self.assertFalse(report["service_started"])
        self.assertEqual(report["provider_calls"], 0)

    def test_roundtrip_catalog_and_account_inert(self):
        for profile in (setup.CATALOG, setup.ACCOUNT):
            with self.subTest(profile=profile):
                values = self.write_config(profile)
                b = self.root / ("backup-" + profile)
                r = self.root / ("restore-" + profile)
                original = self.source.read_bytes()
                receipt = ops.backup(self.config, b)
                self.redact(receipt)
                f = b / ops.BACKUP
                raw = f.read_bytes()
                self.assertEqual(receipt["backup_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(f.stat().st_mode & 0o777, 0o600)
                self.assertEqual(b.stat().st_mode & 0o777, 0o700)
                bundle = json.loads(raw)
                self.assertEqual(bundle["configuration"], values | {"artifact_sha256": None, "read_env_path": None})
                self.assertNotIn(str(self.root).encode(), raw)
                self.assertNotIn(("a" * 64).encode(), raw)
                restored = ops.restore(b, receipt["backup_sha256"], r)
                self.redact(restored)
                self.assertEqual(restored["activation"], "BLOCKED_DRAFT")
                self.assertEqual(restored["read_profile_rebind_required"], profile == setup.ACCOUNT)
                self.assertEqual(json.loads((r / ops.DRAFT).read_bytes()), bundle["configuration"])
                self.assertEqual(set(x.name for x in r.iterdir()), {ops.DRAFT})
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual((r / ops.DRAFT).stat().st_mode & 0o777, 0o600)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.backup(self.config, b)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.restore(b, receipt["backup_sha256"], r)
                self.assertEqual(f.read_bytes(), raw)

    def test_diagnostics_no_secret_no_listener_and_thresholds(self):
        self.write_config(setup.ACCOUNT)
        resources = {"ram_available_bytes": 1024 * 1024, "disk_free_bytes": None,
                     "disk_free_scope": "CWD_FILESYSTEM"}
        with patch.object(setup, "_resources", return_value=resources) as m:
            report = ops.diagnose(self.config, min_ram_mib=1, min_disk_mib=2)
            m.assert_called_once_with(None)
        self.redact(report)
        self.assertEqual(report["thresholds"], {"ram_available": "ABOVE_OR_EQUAL_THRESHOLD", "disk_free": "NOT_VERIFIABLE"})
        self.assertEqual(report["readiness"], "NOT_VERIFIED")
        self.assertEqual(report["credentials"], "NOT_INSPECTED")
        self.assertEqual(report["port_check"], "NOT_RUN")
        with self.assertRaisesRegex(setup.SetupError, "RESOURCE_THRESHOLD_INVALID"):
            ops.diagnose(self.config, min_ram_mib=True)
        with patch.object(setup, "_artifact", return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), patch.object(setup, "_resources", return_value=resources) as m:
            ops.diagnose(self.config, self.root / "release")
            m.assert_called_once_with(self.root / "release")

    def test_pin_mismatch_bad_schema_and_noncanonical(self):
        receipt = ops.backup(self.config, self.backup)
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIGEST_MISMATCH"):
            ops.restore(self.backup, "b" * 64, self.restored)
        self.assertFalse(self.restored.exists())
        f = self.backup / ops.BACKUP
        correct = f.read_bytes()
        original = json.loads(correct)
        for raw in (ops._json_bytes(original | {"unknown": True}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"artifact_sha256": "a" * 64}}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"read_env_path": "/secret/read.env"}}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"profile": "PRODUCTION"}}),
                    b'{"schema":1,"schema":1}', b"x" * (ops._LIMIT + 1), correct + b"\n"):
            with self.subTest(size=len(raw)):
                f.write_bytes(raw)
                with self.assertRaises(setup.SetupError):
                    ops.restore(self.backup, hashlib.sha256(raw).hexdigest(), self.restored)
                self.assertFalse(self.restored.exists())
        f.write_bytes(correct)
        (self.backup / "extra").write_text("not part of backup")
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIRECTORY_LAYOUT"):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)

    def test_unsafe_source_and_destination_denied(self):
        raw = self.source.read_bytes()
        self.source.unlink()
        self.source.symlink_to(self.root / "fake")
        with self.assertRaises((OSError, setup.SetupError)):
            ops.backup(self.config, self.backup)
        self.source.unlink()
        os.mkfifo(self.source, 0o600)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        self.source.unlink()
        self.source.write_bytes(raw)
        self.source.chmod(0o644)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        self.source.chmod(0o600)
        hard = self.root / "hard"
        os.link(self.source, hard)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        hard.unlink()
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        alias = self.root / "alias"
        alias.symlink_to(outside, target_is_directory=True)
        for dest in (alias / "backup", self.root / "config" / ".." / "backup", Path("relative")):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, dest)
        self.assertFalse(list(outside.iterdir()))
        self.assertFalse(self.backup.exists())

    def test_b1_final_directory_is_never_created_then_reopened_for_write(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        sentinel = outside / "sentinel"
        sentinel.write_bytes(b"PREEXISTING")
        real_mkdir = os.mkdir
        with patch.object(os, "mkdir", wraps=real_mkdir) as m:
            receipt = ops.backup(self.config, self.backup)
        self.assertNotIn("backup", [c.args[0] for c in m.call_args_list])
        self.assertEqual(hashlib.sha256((self.backup / ops.BACKUP).read_bytes()).hexdigest(), receipt["backup_sha256"])
        self.assertEqual(sentinel.read_bytes(), b"PREEXISTING")

    def test_b1_competing_existing_directory_at_publication_is_not_overwritten(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        (outside / "sentinel").write_bytes(b"PREEXISTING")
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            outside.rename(self.backup)  # real pre-existing same-UID private dir, not a symlink
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, self.backup)
        self.assertEqual(set(x.name for x in self.backup.iterdir()), {"sentinel"})
        self.assertEqual((self.backup / "sentinel").read_bytes(), b"PREEXISTING")

    def test_stage_name_swap_after_open_denied_without_foreign_writes(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        (outside / "sentinel").write_bytes(b"PREEXISTING")
        real_open = os.open
        def swap(name, flags, *args, **kwargs):
            fd = real_open(name, flags, *args, **kwargs)
            if isinstance(name, str) and name.startswith(".product-ops-"):
                (self.root / name).rename(self.root / "moved")
                outside.rename(self.root / name)
            return fd
        with patch.object(os, "open", side_effect=swap):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, self.backup)
        self.assertFalse(self.backup.exists())
        other = next(self.root.glob(".product-ops-*"))
        self.assertEqual(set(x.name for x in other.iterdir()), {"sentinel"})
        self.assertEqual((other / "sentinel").read_bytes(), b"PREEXISTING")
        self.assertFalse(list((self.root / "moved").iterdir()))

    def test_b2_named_temp_link_not_used_and_digest_remains_bound(self):
        with patch.object(os, "link", side_effect=AssertionError("UNSAFE_PATH_LINK")) as link:
            receipt = ops.backup(self.config, self.backup)
        link.assert_not_called()
        self.assertEqual(hashlib.sha256((self.backup / ops.BACKUP).read_bytes()).hexdigest(), receipt["backup_sha256"])

    def test_b2_hardlink_replacement_between_verification_and_publish_is_denied(self):
        external = self.root / "external"
        external.write_bytes(b"PREEXISTING")
        external.chmod(0o600)
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            payload = self.root / stage / ops.BACKUP
            payload.unlink()
            os.link(external, payload)
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_IDENTITY_CHANGED"):
                ops.backup(self.config, self.backup)
        self.assertEqual(external.read_bytes(), b"PREEXISTING")
        # Failure may leave an untrusted, inert destination for owner inspection;
        # no digest receipt is returned, and the original external inode is untouched.
        self.assertEqual((self.backup / ops.BACKUP).read_bytes(), b"PREEXISTING")

    def test_same_inode_content_change_before_publish_rejected(self):
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            (self.root / stage / ops.BACKUP).write_bytes(b"PREEXISTING")
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_CONTENT_CHANGED"):
                ops.backup(self.config, self.backup)

    def test_atomic_publication_unavailable_has_no_non_atomic_fallback(self):
        with patch.object(ops, "_rename_noreplace", side_effect=setup.SetupError("ATOMIC_PUBLICATION_UNAVAILABLE")):
            with self.assertRaisesRegex(setup.SetupError, "ATOMIC_PUBLICATION_UNAVAILABLE"):
                ops.backup(self.config, self.backup)
        self.assertFalse(self.backup.exists())

    def test_cli_no_print_private_errors_and_fail_closed_financial_flag(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(ops.main([]), 0)
            self.assertEqual(json.loads(out.getvalue())["mode"], "PLAN_ONLY")
            self.assertEqual(ops.main(["backup", "--config-dir", str(self.root / "private-nonexistent"),
                                       "--destination", str(self.backup)]), 2)
            self.assertNotIn(str(self.root), error.getvalue())
            with patch.dict(os.environ, {"SIMMER_MASTER_ENABLE_LIVE": "false"}):
                self.assertEqual(ops.main(["backup", "--config-dir", str(self.config),
                                           "--destination", str(self.backup)]), 2)
            self.assertFalse(self.backup.exists())
            self.assertIn("FINANCIAL_CONFIGURATION_DENIED", error.getvalue())
            self.assertEqual(ops.main(["unknown-private-value"]), 2)
            self.assertIn("ARGUMENTS_INVALID", error.getvalue())
            self.assertNotIn("unknown-private-value", error.getvalue())

    def test_backup_symlink_and_hardlink_rejected_by_restore(self):
        receipt = ops.backup(self.config, self.backup)
        src = self.backup / ops.BACKUP
        saved = self.root / "saved"
        src.rename(saved)
        src.symlink_to(saved)
        with self.assertRaises((OSError, setup.SetupError)):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)
        src.unlink()
        os.link(saved, src)
        with self.assertRaises(setup.SetupError):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)
        self.assertFalse(self.restored.exists())


if __name__ == "__main__":
    unittest.main()
