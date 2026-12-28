"""Offline PRODUCT-OPS tranche tests. Only synthetic local setup material."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
                             (setup.toronto_unified_http, 'application'),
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
                  "discovery": profile in (setup.CATALOG, setup.UNIFIED),
                  "read_env_path": str(self.root / "not-read" / "read.env") if profile in (setup.ACCOUNT, setup.UNIFIED) else None,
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

    def update_manifest_fixture(self):
        old = self.root / "current-private-bundle"
        new = self.root / "candidate-private-bundle"
        old.mkdir(mode=0o700)
        new.mkdir(mode=0o700)
        return old, new

    def write_manifest(self, directory, wheels=None, *, raw=None):
        if raw is None:
            raw = json.dumps({"schema": 1, "wheels": wheels}, sort_keys=True).encode()
        target = directory / "manifest.json"
        target.write_bytes(raw)
        target.chmod(0o600)
        return hashlib.sha256(raw).hexdigest()

    def compare_manifest_fixture(self, old, new, old_sha, new_sha):
        # Deny any read beyond the single bounded manifest in each directory,
        # regardless of whether a wheels/ folder or secret exists beside it.
        real_file = setup._file
        def file(fd, name, limit, *, secret):
            self.assertEqual((name, limit, secret), ("manifest.json", 1048576, False))
            return real_file(fd, name, limit, secret=secret)
        with patch.object(setup, "_file", side_effect=file) as access:
            report = ops.compare_update_manifests(old, new,
                current_sha256=old_sha, candidate_sha256=new_sha)
        self.assertEqual(access.call_count, 2)
        self.redact(report)
        for private in (old_sha, new_sha, "simmer_master-",
                        "fixture-package", "manifest.json"):
            self.assertNotIn(private, str(report))
        self.assertEqual(report["wheel_payload_verification"], "NOT_RUN")
        self.assertEqual(report["source_provenance"], "NOT_ATTESTED_BY_PINS")
        self.assertEqual(report["version_ordering"], "NOT_INFERRED")
        self.assertEqual(report["installed_release_identity"], "NOT_VERIFIED")
        self.assertEqual(report["compatibility"], "NOT_VERIFIED")
        self.assertEqual(report["activation"], "BLOCKED_MANIFEST_ONLY")
        self.assertEqual(report["update_action"], "NONE")
        self.assertEqual(report["h24"], "NOT_RUN")
        return report

    def test_update_manifest_identical_and_declaration_equivalence(self):
        old, new = self.update_manifest_fixture()
        wheels = {"simmer_master-0.2.0-py3-none-any.whl": "a" * 64,
                  "fixture-package-1-py3-none-any.whl": "b" * 64}
        old_sha = self.write_manifest(old, wheels)
        new_sha = self.write_manifest(new, wheels)
        (old / "wheels").symlink_to(self.root / "never-open")
        (new / setup.SECRET_FILE).symlink_to(self.root / "never-open")
        report = self.compare_manifest_fixture(old, new, old_sha, new_sha)
        self.assertEqual(report["comparison"], "IDENTICAL_PINNED_MANIFEST")
        self.assertEqual(report["application"], "APPLICATION_WHEEL_DECLARATION_UNCHANGED")
        self.assertEqual(report["wheel_declaration_delta"],
                         {"unchanged": 2, "hash_changed": 0, "added": 0, "removed": 0})
        new_sha = self.write_manifest(new, raw=json.dumps(
            {"schema": 1, "wheels": wheels}, indent=2).encode())
        report = self.compare_manifest_fixture(old, new, old_sha, new_sha)
        self.assertEqual(report["comparison"], "DIFFERENT_BYTES_SAME_WHEEL_DECLARATIONS")

    def test_update_manifest_difference_not_upgrade_or_activation(self):
        old, new = self.update_manifest_fixture()
        app = "simmer_master-0.2.0-py3-none-any.whl"
        unchanged = "fixed-1-py3-none-any.whl"
        changed = "fixture-package-1-py3-none-any.whl"
        old_sha = self.write_manifest(old, {app: "a"*64, unchanged: "b"*64,
            changed: "c"*64, "retired-1-py3-none-any.whl": "d"*64})
        new_sha = self.write_manifest(new, {app: "b"*64, unchanged: "b"*64,
            changed: "b"*64, "added-1-py3-none-any.whl": "e"*64})
        before = {p: p.read_bytes() for p in (old / "manifest.json", new / "manifest.json")}
        report = self.compare_manifest_fixture(old, new, old_sha, new_sha)
        self.assertEqual(report["comparison"], "DIFFERENT_WHEEL_DECLARATIONS")
        self.assertEqual(report["application"], "APPLICATION_WHEEL_HASH_CHANGED")
        self.assertEqual(report["wheel_declaration_delta"],
                         {"unchanged": 1, "hash_changed": 2, "removed": 1, "added": 1})
        self.assertEqual(report["dependency_declaration_delta"],
                         {"unchanged": 1, "hash_changed": 1, "removed": 1, "added": 1})
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(set(old.iterdir()), {old / "manifest.json"})
        self.assertEqual(set(new.iterdir()), {new / "manifest.json"})
        # Same digest but lower-looking version: only name difference, not newer.
        new_sha = self.write_manifest(new, {"simmer_master-0.1.0-py3-none-any.whl": "a"*64,
                                           unchanged: "b"*64})
        report = self.compare_manifest_fixture(old, new, old_sha, new_sha)
        self.assertEqual(report["application"], "APPLICATION_WHEEL_NAME_CHANGED")
        self.assertEqual(report["version_ordering"], "NOT_INFERRED")

    def test_update_manifest_requires_two_exact_pins(self):
        old, new = self.update_manifest_fixture()
        wheels = {"simmer_master-0.2.0-py3-none-any.whl": "a"*64}
        old_sha = self.write_manifest(old, wheels)
        new_sha = self.write_manifest(new, wheels | {"new-1.whl": "b"*64})
        for pin in (None, True, "", "A"*64, "f"*63, "0"*64):
            for pair in ((pin, new_sha), (old_sha, pin)):
                with self.subTest(pin=pin, pair=pair), self.assertRaises(setup.SetupError):
                    ops.compare_update_manifests(old, new,
                        current_sha256=pair[0], candidate_sha256=pair[1])
        (new / "manifest.json").write_bytes((new / "manifest.json").read_bytes() + b" ")
        with self.assertRaisesRegex(setup.SetupError, "UPDATE_MANIFEST_PIN_MISMATCH"):
            ops.compare_update_manifests(old, new, current_sha256=old_sha, candidate_sha256=new_sha)

    def test_update_manifest_rejects_malformed_and_ambiguous_declarations(self):
        old, new = self.update_manifest_fixture()
        app = "simmer_master-0.2.0-py3-none-any.whl"
        old_sha = self.write_manifest(old, {app: "a"*64})
        malformed = [
            {"schema": True, "wheels": {app: "a"*64}},
            {"schema": 2, "wheels": {app: "a"*64}},
            {"schema": 1, "wheels": {app: "a"*64}, "extra": 0},
            {"schema": 1, "wheels": {}},
            {"schema": 1, "wheels": [app]},
            {"schema": 1, "wheels": {"only-dependency.whl": "a"*64}},
            {"schema": 1, "wheels": {app: "a"*64, "simmer_master-second.whl": "b"*64}},
            {"schema": 1, "wheels": {app: "a"*64, "fixture-package.whl": "b"*64,
                                     "FIXTURE-PACKAGE.WHL.whl": "b"*64, "FIXTURE-PACKAGE.whl": "b"*64}},
            {"schema": 1, "wheels": {app: "a"*64, "../escape.whl": "b"*64}},
            {"schema": 1, "wheels": {app: "a"*64, "invalid.txt": "b"*64}},
            {"schema": 1, "wheels": {app: None}},
            {"schema": 1, "wheels": {app: "A"*64}},
            {"schema": 1, "wheels": {app: "a"*64, **{f"dep-{i}.whl": "b"*64 for i in range(512)}}},
        ]
        for value in malformed:
            sha = self.write_manifest(new, raw=json.dumps(value).encode())
            with self.subTest(schema=type(value["schema"]), count=len(value["wheels"])), self.assertRaises(setup.SetupError):
                ops.compare_update_manifests(old, new, current_sha256=old_sha, candidate_sha256=sha)
        for raw in (b'{"schema":1,"schema":1,"wheels":{}}',
                    ('{"schema":1,"wheels":{"'+app+'":"'+("a"*64)+'","'+app+'":"'+("b"*64)+'"}}').encode(),
                    b'{"schema":1,"wheels":{"x":NaN}}', b"x"*(1048576+1)):
            sha = self.write_manifest(new, raw=raw)
            with self.assertRaises(setup.SetupError):
                ops.compare_update_manifests(old, new, current_sha256=old_sha, candidate_sha256=sha)

    def test_update_manifest_rejects_unsafe_file_and_directory(self):
        old, new = self.update_manifest_fixture()
        wheels = {"simmer_master-0.2.0-py3-none-any.whl": "a"*64}
        sha = self.write_manifest(old, wheels)
        self.write_manifest(new, wheels)
        file = new / "manifest.json"
        raw = file.read_bytes()
        file.unlink()
        for kind in ("symlink", "fifo", "hardlink", "writable"):
            with self.subTest(kind=kind):
                if kind == "symlink":
                    file.symlink_to(old / "manifest.json")
                elif kind == "fifo":
                    os.mkfifo(file, 0o600)
                elif kind == "hardlink":
                    os.link(old / "manifest.json", file)
                else:
                    file.write_bytes(raw)
                    file.chmod(0o666)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.compare_update_manifests(old, new, current_sha256=sha, candidate_sha256=sha)
                file.unlink()
        self.write_manifest(new, wheels)
        alias = self.root / "private-alias"
        alias.symlink_to(new, target_is_directory=True)
        for path in (alias, Path("relative"), new / ".." / new.name):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.compare_update_manifests(old, path, current_sha256=sha, candidate_sha256=sha)
        new.chmod(0o755)
        with self.assertRaisesRegex(setup.SetupError, "DIRECTORY_NOT_PRIVATE"):
            ops.compare_update_manifests(old, new, current_sha256=sha, candidate_sha256=sha)

    def test_update_manifest_cli_redacted_and_financial_guard(self):
        old, new = self.update_manifest_fixture()
        sha = self.write_manifest(old, {"simmer_master-0.2.0-py3-none-any.whl": "a"*64})
        self.write_manifest(new, {"simmer_master-0.2.0-py3-none-any.whl": "a"*64})
        args = ["compare-update-manifests", "--current-dir", str(old), "--candidate-dir", str(new),
                "--current-sha256", sha, "--candidate-sha256", sha]
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ops.main(args), 0)
            report = json.loads(out.getvalue())
            self.redact(report)
            self.assertEqual(report["comparison"], "IDENTICAL_PINNED_MANIFEST")
            self.assertEqual(err.getvalue(), "")
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            with patch.dict(os.environ, {"SIMMER_MASTER_ENABLE_LIVE": "false"}):
                self.assertEqual(ops.main(args), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("FINANCIAL_CONFIGURATION_DENIED", err.getvalue())
            self.assertNotIn(str(old), err.getvalue())
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ops.main(args[:-1] + ["invalid-private-pin"]), 2)
            self.assertNotIn("invalid-private-pin", err.getvalue())
            self.assertNotIn(str(new), err.getvalue())

    def test_roundtrip_catalog_and_account_inert(self):
        for profile in (setup.CATALOG, setup.ACCOUNT, setup.UNIFIED):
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
                self.assertEqual(restored["read_profile_rebind_required"], profile in (setup.ACCOUNT, setup.UNIFIED))
                self.assertEqual(json.loads((r / ops.DRAFT).read_bytes()), bundle["configuration"])
                self.assertEqual(set(x.name for x in r.iterdir()), {ops.DRAFT})
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual((r / ops.DRAFT).stat().st_mode & 0o777, 0o600)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.backup(self.config, b)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.restore(b, receipt["backup_sha256"], r)
                self.assertEqual(f.read_bytes(), raw)

    def test_marked_publication_explicit_roundtrip_and_modes(self):
        for profile in (setup.CATALOG, setup.ACCOUNT, setup.UNIFIED):
            with self.subTest(profile=profile):
                self.write_config(profile)
                b = self.root / ("marked-" + profile)
                r = self.root / ("marked-restore-" + profile)
                with patch.object(ops, "_rename_noreplace", side_effect=OSError(22, "unsupported")) as atomic:
                    receipt = ops.backup(self.config, b, publication_mode=ops.MARKED_PUBLICATION)
                    restored = ops.restore(b, receipt["backup_sha256"], r,
                                           backup_publication_mode=ops.MARKED_PUBLICATION,
                                           destination_publication_mode=ops.MARKED_PUBLICATION)
                    atomic.assert_not_called()
                digest = receipt["backup_sha256"]
                self.assertEqual(set(x.name for x in b.iterdir()), {ops.MARKED_BACKUP, "COMPLETE-" + digest})
                self.assertEqual(stat.S_IMODE((b / ops.MARKED_BACKUP).stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE((b / ("COMPLETE-" + digest)).stat().st_mode), 0o700)
                raw = (r / ops.MARKED_DRAFT).read_bytes()
                self.assertEqual(set(x.name for x in r.iterdir()), {ops.MARKED_DRAFT, "COMPLETE-" + hashlib.sha256(raw).hexdigest()})
                self.assertFalse((r / setup.CONFIG_FILE).exists())
                cfg = json.loads(raw)
                self.assertIsNone(cfg["read_env_path"])
                self.assertIsNone(cfg["artifact_sha256"])
                self.assertEqual(restored["activation"], "BLOCKED_DRAFT")
                self.assertEqual(receipt["publication_mode"], ops.MARKED_PUBLICATION)
                self.redact(receipt)
                self.redact(restored)
                with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIRECTORY_LAYOUT"):
                    ops.restore(b, digest, self.root / ("default-reader-" + profile))

    def test_marked_and_atomic_modes_cross_restore_only_explicit(self):
        legacy = ops.backup(self.config, self.backup)
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIRECTORY_LAYOUT"):
            ops.restore(self.backup, legacy["backup_sha256"], self.restored,
                        backup_publication_mode=ops.MARKED_PUBLICATION)
        ops.restore(self.backup, legacy["backup_sha256"], self.restored,
                    destination_publication_mode=ops.MARKED_PUBLICATION)
        self.assertTrue((self.restored / ops.MARKED_DRAFT).is_file())
        b = self.root / "marked"
        r = self.root / "atomic-draft"
        marked = ops.backup(self.config, b, publication_mode=ops.MARKED_PUBLICATION)
        ops.restore(b, marked["backup_sha256"], r, backup_publication_mode=ops.MARKED_PUBLICATION)
        self.assertEqual(set(x.name for x in r.iterdir()), {ops.DRAFT})

    def test_atomic_default_still_denies_unsupported_rename(self):
        with patch.object(ops, "_rename_noreplace", side_effect=OSError(22, "unsupported")), \
                patch.object(ops, "_new_marked_private_file") as marked:
            with self.assertRaises(OSError):
                ops.backup(self.config, self.backup)
            marked.assert_not_called()
        self.assertFalse(self.backup.exists())

    def test_marked_incomplete_never_readable_as_either_mode(self):
        b = self.backup
        with patch.object(ops, "_verify_staged", side_effect=setup.SetupError("FIXTURE_INTERRUPTED")):
            with self.assertRaisesRegex(setup.SetupError, "FIXTURE_INTERRUPTED"):
                ops.backup(self.config, b, publication_mode=ops.MARKED_PUBLICATION)
        self.assertEqual(set(x.name for x in b.iterdir()), {ops.MARKED_BACKUP})
        digest = hashlib.sha256((b / ops.MARKED_BACKUP).read_bytes()).hexdigest()
        for mode in (ops.ATOMIC_PUBLICATION, ops.MARKED_PUBLICATION):
            with self.subTest(mode=mode), self.assertRaisesRegex(setup.SetupError, "BACKUP_DIRECTORY_LAYOUT"):
                ops.restore(b, digest, self.restored, backup_publication_mode=mode)
        self.assertFalse(self.restored.exists())

    def test_marked_invalid_layout_marker_and_digest(self):
        receipt = ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        digest = receipt["backup_sha256"]
        marker = self.backup / ("COMPLETE-" + digest)
        (marker / "extra").write_text("fixture")
        with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_MARKER_NOT_EMPTY"):
            ops.restore(self.backup, digest, self.restored, backup_publication_mode=ops.MARKED_PUBLICATION)
        (marker / "extra").unlink()
        marker.chmod(0o755)
        with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_IDENTITY_CHANGED"):
            ops.restore(self.backup, digest, self.restored, backup_publication_mode=ops.MARKED_PUBLICATION)
        marker.chmod(0o700)
        marker.rmdir()
        marker.symlink_to(self.config, target_is_directory=True)
        with self.assertRaises(OSError):
            ops.restore(self.backup, digest, self.restored, backup_publication_mode=ops.MARKED_PUBLICATION)
        marker.unlink()
        marker.mkdir(mode=0o700)
        payload = self.backup / ops.MARKED_BACKUP
        payload.write_bytes(payload.read_bytes() + b" ")
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIGEST_MISMATCH"):
            ops.restore(self.backup, digest, self.restored, backup_publication_mode=ops.MARKED_PUBLICATION)
        self.assertFalse(self.restored.exists())

    def test_marked_digest_rejects_other_canonical_valid_config(self):
        receipt = ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        payload = self.backup / ops.MARKED_BACKUP
        data = json.loads(payload.read_bytes())
        data["configuration"]["subject"] = "different-fixture-owner"
        raw = ops._json_bytes(data)
        ops._validate_bundle(raw)
        payload.write_bytes(raw)
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIGEST_MISMATCH"):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored,
                        backup_publication_mode=ops.MARKED_PUBLICATION)
        self.assertFalse(self.restored.exists())

    def test_marked_exclusive_payload_open_resists_preexisting_file(self):
        real_open = os.open
        def race(path, flags, *args, **kwargs):
            if path == ops.MARKED_BACKUP and flags & os.O_CREAT:
                f = real_open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=kwargs["dir_fd"])
                try:
                    os.write(f, b"sentinel")
                finally:
                    os.close(f)
            return real_open(path, flags, *args, **kwargs)
        with patch.object(ops.os, "open", side_effect=race):
            with self.assertRaises(FileExistsError):
                ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        self.assertEqual((self.backup / ops.MARKED_BACKUP).read_bytes(), b"sentinel")

    def test_marked_existing_destination_and_postmarker_failure(self):
        self.backup.mkdir(mode=0o700)
        sentinel = self.backup / "sentinel"
        sentinel.write_bytes(b"untouched")
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
            ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        self.assertEqual(sentinel.read_bytes(), b"untouched")
        self.assertEqual(set(x.name for x in self.backup.iterdir()), {"sentinel"})
        r = self.root / "uncertain"
        with patch.object(ops, "_verify_marked", side_effect=setup.SetupError("FIXTURE_UNCERTAIN")):
            with self.assertRaisesRegex(setup.SetupError, "FIXTURE_UNCERTAIN"):
                ops.backup(self.config, r, publication_mode=ops.MARKED_PUBLICATION)
        self.assertTrue(r.is_dir())
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
            ops.backup(self.config, r, publication_mode=ops.MARKED_PUBLICATION)

    def test_marked_fsync_after_marker_does_not_report_success(self):
        real = os.fsync
        calls = 0
        def fail_marker(fd):
            nonlocal calls
            calls += 1
            if calls == 4:
                raise OSError(5, "fixture")
            return real(fd)
        with patch.object(ops.os, "fsync", side_effect=fail_marker):
            with self.assertRaises(OSError):
                ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        self.assertTrue(self.backup.is_dir())
        self.assertEqual(len([p for p in self.backup.iterdir() if p.name.startswith("COMPLETE-")]), 1)
        with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
            ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)

    def test_marked_payload_hardlink_rejected(self):
        receipt = ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)
        payload = self.backup / ops.MARKED_BACKUP
        os.link(payload, self.root / "hardlink")
        with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_IDENTITY_CHANGED"):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored,
                        backup_publication_mode=ops.MARKED_PUBLICATION)
        self.assertFalse(self.restored.exists())

    def test_marked_replaced_marker_inode_is_denied(self):
        original = ops._verify_marked
        calls = 0
        def replace_marker(parent, dirname, child, filename, fd, raw, marker, marker_fd):
            nonlocal calls
            calls += 1
            if calls == 2:
                target = self.backup / marker
                target.rename(self.root / "old-marker")
                target.mkdir(mode=0o700)
            return original(parent, dirname, child, filename, fd, raw, marker, marker_fd)
        with patch.object(ops, "_verify_marked", side_effect=replace_marker):
            with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_IDENTITY_CHANGED"):
                ops.backup(self.config, self.backup, publication_mode=ops.MARKED_PUBLICATION)

    def test_marked_cli_explicit_and_draft_inactive(self):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = ops.main(["backup", "--config-dir", str(self.config), "--destination", str(self.backup),
                             "--publication-mode", ops.MARKED_PUBLICATION])
        self.assertEqual(code, 0)
        receipt = json.loads(stream.getvalue())
        self.redact(receipt)
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = ops.main(["restore", "--backup-dir", str(self.backup), "--expected-sha256", receipt["backup_sha256"],
                             "--destination", str(self.restored), "--backup-publication-mode", ops.MARKED_PUBLICATION,
                             "--destination-publication-mode", ops.MARKED_PUBLICATION])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stream.getvalue())["activation"], "BLOCKED_DRAFT")
        self.assertFalse((self.restored / setup.CONFIG_FILE).exists())

    def test_unified_restore_requires_rebinding(self):
        self.write_config(setup.UNIFIED)
        receipt=ops.backup(self.config,self.backup)
        f=self.backup/ops.BACKUP
        obj=json.loads(f.read_bytes());obj['read_profile_rebind_required']=False
        raw=ops._json_bytes(obj);f.write_bytes(raw)
        with self.assertRaisesRegex(setup.SetupError,'BACKUP_SCHEMA'):
            ops.restore(self.backup,hashlib.sha256(raw).hexdigest(),self.restored)
        self.assertFalse(self.restored.exists())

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

    def test_diagnose_ram_counter_snapshot_and_threshold_fail_closed(self):
        valid = b"MemTotal: 4194304 kB\nMemAvailable: 2097152 kB\n"
        equal = b"MemTotal: 4194304 kB\nMemAvailable: 1572864 kB\n"
        below = b"MemTotal: 4194304 kB\nMemAvailable: 1048576 kB\n"
        zero = b"MemTotal: 4194304 kB\nMemAvailable: 0 kB\n"
        cases = [
            ("valid", valid, 4194304, 2097152, "ABOVE_OR_EQUAL_THRESHOLD", 0),
            ("equal", equal, 4194304, 1572864, "ABOVE_OR_EQUAL_THRESHOLD", 0),
            ("below", below, 4194304, 1048576, "BELOW_THRESHOLD", 2),
            ("zero", zero, 4194304, 0, "BELOW_THRESHOLD", 2),
        ]
        invalid = {
            "empty": b"",
            "over_total": b"MemTotal: 100 kB\nMemAvailable: 2097152 kB\n",
            "duplicate_available": valid + b"MemAvailable: 0 kB\n",
            "duplicate_total": valid + b"MemTotal: 4194304 kB\n",
            "wrong_unit": valid.replace(b"2097152 kB", b"2097152 MB"),
            "missing_total": b"MemAvailable: 2097152 kB\n",
            "missing_available": b"MemTotal: 4194304 kB\n",
            "negative": valid.replace(b"2097152", b"-1"),
            "plus": valid.replace(b"2097152", b"+2097152"),
            "malformed": valid.replace(b"2097152", b"no-number"),
            "bad_label": valid.replace(b"MemAvailable:", b"MemAvailable:suffix"),
            "extra_field": valid.replace(b"2097152 kB", b"2097152 kB extra"),
            "zero_total": valid.replace(b"4194304", b"0"),
            "oversize": valid + b"x" * (65537 - len(valid)),
        }
        cases.append(("max_bytes", valid + b"x" * (65536 - len(valid)),
                      4194304, 2097152, "ABOVE_OR_EQUAL_THRESHOLD", 0))
        cases.extend((name, raw, None, None, "NOT_VERIFIABLE", 2)
                     for name, raw in invalid.items())
        cases.append(("read_error", None, None, None, "NOT_VERIFIABLE", 2))
        for name, raw, total_kib, avail_kib, status, exit_code in cases:
            with self.subTest(case=name):
                reads = []
                class CounterFile(io.BytesIO):
                    def read(self, size=-1):
                        reads.append(size)
                        self.assert_bound(size)
                        return super().read(size)

                    @staticmethod
                    def assert_bound(size):
                        if size != 65537:
                            raise AssertionError("MEMINFO_READ_NOT_BOUNDED")
                def open_counter(path, mode):
                    self.assertEqual((path, mode), ("/proc/meminfo", "rb"))
                    if raw is None:
                        raise OSError("fixture")
                    return CounterFile(raw)
                stdout = io.StringIO()
                with patch("builtins.open", side_effect=open_counter), \
                        patch.object(setup.shutil, "disk_usage",
                                     return_value=type("Disk", (), {"free": 4 * 1024**3})()), \
                        contextlib.redirect_stdout(stdout):
                    code = ops.main(["diagnose", "--config-dir", str(self.config),
                                     "--min-ram-mib", "1536", "--min-disk-mib", "1024"])
                    running_counter = ops._host_available_ram()
                report = json.loads(stdout.getvalue())
                self.redact(report)
                expected_total = total_kib * 1024 if total_kib is not None else None
                expected_avail = avail_kib * 1024 if avail_kib is not None else None
                self.assertEqual(report["resource_check"]["ram_total_bytes"], expected_total)
                self.assertEqual(report["resource_check"]["ram_available_bytes"], expected_avail)
                self.assertEqual(running_counter, expected_avail)
                self.assertEqual(report["thresholds"]["ram_available"], status)
                self.assertEqual(report["thresholds"]["disk_free"], "ABOVE_OR_EQUAL_THRESHOLD")
                self.assertEqual(report["readiness"], "NOT_VERIFIED")
                self.assertEqual(report["credentials"], "NOT_INSPECTED")
                self.assertEqual(report["port_check"], "NOT_RUN")
                self.assertEqual(report["resource_check"]["resource_h24"], "NOT_RUN")
                self.assertEqual(code, exit_code)
                self.assertEqual(reads, [] if raw is None else [65537, 65537])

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


    def observe_fixture(self, *, values=None, advance_on_emit=0, **changes):
        now = [0]
        samples = []
        def emit(item):
            samples.append(item)
            now[0] += advance_on_emit
        def sleep(seconds):
            now[0] += int(seconds * 1_000_000_000)
        kwargs = dict(duration_seconds=120, interval_seconds=60, max_gap_seconds=90,
                      min_ram_mib=1536, min_disk_mib=1024, emit=emit)
        kwargs.update(changes)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops.time, "sleep", side_effect=sleep), \
                patch.object(ops, "_sample_resources", side_effect=values,
                             return_value=(2 * 1024**3, 3 * 1024**3)) as reader:
            summary = ops.observe_resources(self.config, **kwargs)
        self.redact(summary)
        for sample in samples:
            self.redact(sample)
        return summary, samples, reader.call_count


    def verify_transcript_fixture(self, rows, **changes):
        path = self.config / ops._OBSERVATION_FILE
        raw = (b"".join(json.dumps(row).encode("ascii") + b"\n" for row in rows)
               if isinstance(rows, list) else rows)
        path.write_bytes(raw)
        path.chmod(0o600)
        kwargs = dict(expected_sha256=hashlib.sha256(raw).hexdigest(),
                      duration_seconds=120, interval_seconds=60, max_gap_seconds=90,
                      min_ram_mib=1536, min_disk_mib=1024)
        kwargs.update(changes)
        result = ops.verify_resource_transcript(self.config, **kwargs)
        self.assertEqual(path.read_bytes(), raw)
        self.redact(result)
        return result

    def test_resource_transcript_from_observer_with_acquisition_windows(self):
        now = [0]
        rows = []
        def sample(_fd):
            now[0] += 2 * 10**9
            return 2 * 1024**3, 3 * 1024**3
        def sleep(delay):
            now[0] += int(delay * 10**9)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops, "_sample_resources", side_effect=sample), \
                patch.object(ops.time, "sleep", side_effect=sleep):
            result = ops.observe_resources(self.config, duration_seconds=120,
                interval_seconds=60, max_gap_seconds=90, min_ram_mib=1536,
                min_disk_mib=1024, emit=rows.append)
        rows.append(result)
        report = self.verify_transcript_fixture(rows)
        self.assertEqual(report["transcript"], "PIN_MATCHED_INTERNAL_CONSISTENCY")
        for field in ("samples", "guaranteed_span_ns", "max_gap_upper_bound_ns",
                      "minimum_ram_bytes", "minimum_disk_bytes"):
            self.assertEqual(report[field], result[field])
        self.assertEqual(report["h24"], "NOT_RUN")
        self.assertEqual(report["workload"], "NOT_ATTESTED")
        self.assertEqual(report["host_identity"], "NOT_VERIFIED")
        self.assertFalse(report["automatic_workload_stop"])

    def test_resource_transcript_full_day_synthetic_not_h24_certified(self):
        duration = 86400
        summary, samples, calls = self.observe_fixture(duration_seconds=duration)
        self.assertEqual(calls, 1441)
        result = self.verify_transcript_fixture(samples + [summary], duration_seconds=duration)
        self.assertEqual(result["guaranteed_span_ns"], duration*10**9)
        self.assertEqual(result["h24"], "NOT_RUN")
        with self.assertRaises(setup.SetupError):
            self.verify_transcript_fixture(samples[:700] + samples[701:] + [summary],
                                           duration_seconds=duration)

    def test_resource_transcript_recomputes_summary_and_rejects_tampering(self):
        import copy
        summary, samples, _ = self.observe_fixture()
        original = samples + [summary]
        self.verify_transcript_fixture(original)
        changes = [
            (0, "sample_index", True), (1, "sample_index", 3),
            (1, "guaranteed_span_ns", 1), (1, "gap_upper_bound_ns", 91*10**9),
            (1, "acquisition_window_ns", 61*10**9),
            (1, "ram_available_bytes", 0), (1, "disk_free_bytes", -1),
            (1, "reason", "STOP_REQUIRED"), (1, "thresholds", {}),
            (1, "unexpected", "private-value"), (-1, "samples", 4),
            (-1, "minimum_ram_bytes", 1), (-1, "minimum_disk_bytes", 1),
            (-1, "max_gap_upper_bound_ns", 1), (-1, "guaranteed_span_ns", 1),
            (-1, "policy", {}), (-1, "h24", "PASS"), (-1, "workload", "ATTESTED"),
            (-1, "automatic_workload_stop", True),
        ]
        for index, key, value in changes:
            with self.subTest(key=key):
                altered = copy.deepcopy(original)
                altered[index][key] = value
                with self.assertRaises(setup.SetupError):
                    self.verify_transcript_fixture(altered)
        for incomplete in (original[:-1], original[1:], [samples[0], samples[-1], summary],
                           samples + [samples[-1], summary], original + [summary]):
            with self.assertRaises(setup.SetupError):
                self.verify_transcript_fixture(incomplete)

    def test_resource_transcript_rejects_wrong_pin_policy_and_truncation(self):
        summary, samples, _ = self.observe_fixture()
        original = samples + [summary]
        for changes in ({"expected_sha256": "0"*64}, {"duration_seconds": 121},
                        {"duration_seconds": 119}, {"interval_seconds": 59},
                        {"max_gap_seconds": 89}, {"min_ram_mib": 1600},
                        {"min_disk_mib": 1025}):
            with self.subTest(changes=changes):
                with self.assertRaises(setup.SetupError):
                    self.verify_transcript_fixture(original, **changes)
        raw = b"".join(json.dumps(row).encode("ascii") + b"\n" for row in original)
        for corrupted in (raw[:-1], raw + b"\n", raw.replace(b'"sample_index": 1',
                        b'"sample_index": 1,"sample_index": 1', 1),
                        b" " * 4097 + raw):
            with self.assertRaises(setup.SetupError):
                self.verify_transcript_fixture(corrupted)

    def test_resource_transcript_rejects_observer_stop_and_overlapping_windows(self):
        summary, samples, _ = self.observe_fixture(values=[(0, 0)])
        with self.assertRaises(setup.SetupError):
            self.verify_transcript_fixture(samples + [summary])
        summary, samples, _ = self.observe_fixture()
        samples[0]["acquisition_window_ns"] = 1
        samples[0]["gap_upper_bound_ns"] = 1
        samples[1]["gap_upper_bound_ns"] = 0
        with self.assertRaisesRegex(setup.SetupError, "OBSERVATION_TRANSCRIPT_CLOCK"):
            self.verify_transcript_fixture(samples + [summary])

    def test_resource_transcript_rejects_impossibly_fast_samples(self):
        summary, samples, _ = self.observe_fixture()
        # Forge an internally matching summary and gap/span arithmetic while
        # bypassing the actual requested 60 s observation cadence.
        samples[1]["gap_upper_bound_ns"] = 30*10**9
        samples[1]["guaranteed_span_ns"] = 30*10**9
        samples[2]["gap_upper_bound_ns"] = 90*10**9
        summary["max_gap_upper_bound_ns"] = 90*10**9
        with self.assertRaisesRegex(setup.SetupError, "OBSERVATION_TRANSCRIPT_CADENCE"):
            self.verify_transcript_fixture(samples + [summary])

    def test_resource_transcript_cli_privacy_and_fail_closed(self):
        summary, samples, _ = self.observe_fixture()
        self.verify_transcript_fixture(samples + [summary])
        path = self.config / ops._OBSERVATION_FILE
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        args = ["verify-resource-transcript", "--transcript-dir", str(self.config),
                "--expected-sha256", pin, "--duration-seconds", "120",
                "--interval-seconds", "60", "--max-gap-seconds", "90",
                "--min-ram-mib", "1536", "--min-disk-mib", "1024"]
        out = io.StringIO(); err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(ops.main(args), 0)
            path.chmod(0o644)
            self.assertEqual(ops.main(args), 2)
            path.unlink()
            path.symlink_to(self.root / "private-target")
            self.assertEqual(ops.main(args), 2)
        self.assertNotIn(str(self.root), out.getvalue() + err.getvalue())
        self.assertNotIn(pin, out.getvalue() + err.getvalue())

    def test_resource_observation_completes_only_after_continuous_span(self):
        report, samples, calls = self.observe_fixture()
        self.assertEqual(calls, 3)
        self.assertEqual(report["observation"], "OBSERVATION_COMPLETE")
        self.assertEqual(report["guaranteed_span_ns"], 120 * 10**9)
        self.assertEqual(report["max_gap_upper_bound_ns"], 60 * 10**9)
        self.assertEqual([x["guaranteed_span_ns"] for x in samples], [0, 60 * 10**9, 120 * 10**9])
        self.assertEqual(report["workload"], "NOT_ATTESTED")
        self.assertEqual(report["h24"], "NOT_RUN")
        self.assertFalse(report["automatic_workload_stop"])

    def test_resource_observation_stops_on_counter_loss_or_low_threshold(self):
        good = (2 * 1024**3, 3 * 1024**3)
        for bad, reason in (((None, good[1]), "COUNTER_UNAVAILABLE"),
                            ((good[0], None), "COUNTER_UNAVAILABLE"),
                            ((1536*1024**2-1, good[1]), "RESOURCE_BELOW_THRESHOLD"),
                            ((good[0], 1024**3-1), "RESOURCE_BELOW_THRESHOLD")):
            with self.subTest(bad=bad):
                report, samples, calls = self.observe_fixture(values=[good, bad])
                self.assertEqual((report["observation"], report["reason"], calls),
                                 ("STOP_REQUIRED", reason, 2))
                self.assertEqual(samples[-1]["reason"], reason)
                self.assertEqual(report["h24"], "NOT_RUN")

    def test_resource_observation_does_not_turn_delayed_output_into_pass(self):
        report, samples, calls = self.observe_fixture(advance_on_emit=31 * 10**9)
        self.assertEqual((report["observation"], report["reason"], calls),
                         ("STOP_REQUIRED", "OBSERVATION_GAP", 2))
        self.assertEqual(report["max_gap_upper_bound_ns"], 91 * 10**9)

    def test_resource_observation_threshold_equality_and_short_final_interval(self):
        report, samples, calls = self.observe_fixture(
            duration_seconds=61, values=[(1536*1024**2, 1024**3)] * 3)
        self.assertEqual(calls, 3)
        self.assertEqual(report["observation"], "OBSERVATION_COMPLETE")
        self.assertEqual(samples[-1]["guaranteed_span_ns"], 61 * 10**9)
        self.assertEqual(report["minimum_ram_bytes"], 1536*1024**2)

    def test_resource_observation_invalid_inputs_and_unsafe_dir(self):
        for changes in ({"duration_seconds": 0}, {"interval_seconds": 90},
                        {"max_gap_seconds": True}, {"min_ram_mib": None},
                        {"min_disk_mib": 0}):
            with self.subTest(changes=changes):
                with self.assertRaises(setup.SetupError):
                    self.observe_fixture(**changes)
        public = self.root / "public"
        public.mkdir(mode=0o755)
        with self.assertRaises(setup.SetupError):
            ops.observe_resources(public, duration_seconds=1, interval_seconds=1,
                                  max_gap_seconds=2, min_ram_mib=1, min_disk_mib=1,
                                  emit=lambda _: self.fail("sample emitted"))

    def test_resource_observation_initial_read_latency_is_not_duration(self):
        now = [0]
        def sample(fd):
            now[0] += 5 * 10**9
            return 2 * 1024**3, 3 * 1024**3
        def sleep(seconds):
            now[0] += int(seconds * 10**9)
        events = []
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops, "_sample_resources", side_effect=sample), \
                patch.object(ops.time, "sleep", side_effect=sleep):
            report = ops.observe_resources(self.config, duration_seconds=1,
                interval_seconds=1, max_gap_seconds=12, min_ram_mib=1, min_disk_mib=1,
                emit=events.append)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["guaranteed_span_ns"], 0)
        self.assertEqual(report["guaranteed_span_ns"], 1 * 10**9)
        self.assertEqual(report["max_gap_upper_bound_ns"], 11 * 10**9)

    def delayed_samples_fixture(self, delays, *, duration, interval, gap):
        now = [0]
        events = []
        def read(fd):
            now[0] += next(delays) * 10**9
            return 2*1024**3, 3*1024**3
        def sleep(seconds):
            now[0] += int(seconds * 10**9)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops, "_sample_resources", side_effect=read), \
                patch.object(ops.time, "sleep", side_effect=sleep):
            result = ops.observe_resources(self.config, duration_seconds=duration,
                interval_seconds=interval, max_gap_seconds=gap, min_ram_mib=1,
                min_disk_mib=1, emit=events.append)
        return result, events

    def test_b1_sequential_counter_gap_includes_previous_acquisition_latency(self):
        result, events = self.delayed_samples_fixture(iter([89, 0]),
            duration=60, interval=60, gap=90)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["acquisition_window_ns"], 89 * 10**9)
        self.assertEqual(events[1]["gap_upper_bound_ns"], 149 * 10**9)
        self.assertEqual((result["observation"], result["reason"]),
                         ("STOP_REQUIRED", "OBSERVATION_GAP"))

    def test_b2_last_slow_sample_cannot_complete_duration_early(self):
        result, events = self.delayed_samples_fixture(iter([0, 80, 0]),
            duration=60, interval=1, gap=90)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[1]["guaranteed_span_ns"], 1 * 10**9)
        self.assertEqual(events[2]["guaranteed_span_ns"], 81 * 10**9)
        self.assertEqual(result["observation"], "OBSERVATION_COMPLETE")

    def test_m1_impossible_disk_counters_are_unverifiable(self):
        from types import SimpleNamespace
        for data in (dict(f_bavail=4, f_bfree=3, f_blocks=5, f_frsize=1),
                     dict(f_bavail=3, f_bfree=5, f_blocks=4, f_frsize=1),
                     dict(f_bavail=-1, f_bfree=3, f_blocks=5, f_frsize=1),
                     dict(f_bavail=1, f_bfree=3, f_blocks=5, f_frsize=0)):
            with self.subTest(data=data), patch.object(ops.os, "fstatvfs",
                    return_value=SimpleNamespace(**data)), \
                    patch.object(ops, "_host_available_ram", return_value=123):
                self.assertEqual(ops._sample_resources(42), (123, None))

    def test_resource_observation_clock_regression(self):
        with patch.object(ops, "_boottime_ns", side_effect=[10, 11, 9]), \
                patch.object(ops, "_sample_resources", return_value=(2*1024**3, 2*1024**3)):
            report = ops.observe_resources(self.config, duration_seconds=1,
                interval_seconds=1, max_gap_seconds=2, min_ram_mib=1, min_disk_mib=1,
                emit=lambda _: None)
        self.assertEqual(report["reason"], "CLOCK_INVALID")
        self.assertEqual(report["observation"], "STOP_REQUIRED")

    def test_host_available_ram_strict_parse_and_disk_fd_scope(self):
        for raw, expected in ((b"MemTotal: 200 kB\nMemAvailable: 100 kB\n", 102400),
                              (b"MemTotal: 100 kB\nMemAvailable: 100 MB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: -1 kB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: 1 kB\nMemAvailable: 2 kB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: 101 kB\n", None),
                              (b"MemAvailable: 100 kB\n", None)):
            with self.subTest(raw=raw):
                with patch("builtins.open", return_value=io.BytesIO(raw)):
                    self.assertEqual(ops._host_available_ram(), expected)
        fd = os.open(self.config, os.O_DIRECTORY)
        try:
            # Fixed numbers, all different: the free space of a real disk changes between two reads.
            disk = SimpleNamespace(f_bavail=7, f_bfree=11, f_blocks=13, f_frsize=512, f_bsize=4096)
            with patch.object(ops, "_host_available_ram", return_value=123), \
                    patch.object(ops.os, "fstatvfs", return_value=disk) as asked:
                self.assertEqual(ops._sample_resources(fd), (123, 7 * 512))
            asked.assert_called_with(fd)
        finally:
            os.close(fd)

    def test_resource_cli_exit_only_when_observation_complete(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                patch.object(ops, "_sample_resources", return_value=(0, 0)):
            code = ops.main(["observe-resources", "--filesystem-dir", str(self.config),
                             "--duration-seconds", "1", "--interval-seconds", "1",
                             "--max-gap-seconds", "2", "--min-ram-mib", "1",
                             "--min-disk-mib", "1"])
        self.assertEqual(code, 2)
        sample, summary = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(sample["reason"], "RESOURCE_BELOW_THRESHOLD")
        self.assertEqual(summary["observation"], "STOP_REQUIRED")
        self.redact(sample)
        self.redact(summary)


    def health_fixture(self):
        directory = self.root / "private-health-inbox"
        directory.mkdir(mode=0o700)
        return directory

    def health_cli(self, action, directory, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                patch.object(setup, "_file", side_effect=AssertionError("NO_CONFIG_ACCESS")), \
                patch.object(ops, "_setup_config", side_effect=AssertionError("NO_CONFIG_ACCESS")):
            code = ops.main([action, "--health-inbox-dir", str(directory), *extra])
        output = [json.loads(line) for line in stdout.getvalue().splitlines()]
        errors = [json.loads(line) for line in stderr.getvalue().splitlines()]
        for row in output + errors:
            self.redact(row)
        return code, output, errors

    def health_observe_cli(self, directory, *, values, clock, output=None):
        stdout, stderr = output if output is not None else io.StringIO(), io.StringIO()
        filesystem = self.root / "private-resource-filesystem"
        filesystem.mkdir(mode=0o700, exist_ok=True)
        args = ["observe-resources", "--filesystem-dir", str(filesystem),
                "--duration-seconds", "1", "--interval-seconds", "1",
                "--max-gap-seconds", "2", "--min-ram-mib", "1", "--min-disk-mib", "1"]
        if directory is not None:
            args += ["--health-inbox-dir", str(directory)]
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                patch.object(setup, "_file", side_effect=AssertionError("NO_CONFIG_ACCESS")), \
                patch.object(ops, "_setup_config", side_effect=AssertionError("NO_CONFIG_ACCESS")), \
                patch.object(ops, "_sample_resources", side_effect=values) as samples, \
                patch.object(ops, "_boottime_ns", side_effect=clock), \
                patch.object(ops.time, "sleep", side_effect=AssertionError("NO_REAL_WAIT")):
            code = ops.main(args)
        result = [json.loads(line) for line in stdout.getvalue().splitlines()]
        errors = [json.loads(line) for line in stderr.getvalue().splitlines()]
        for row in result + errors:
            self.redact(row)
        return code, result, errors, samples.call_count

    def test_health_inbox_cli_explicit_initialize_report_ack_resolve(self):
        directory = self.health_fixture()
        code, result, errors = self.health_cli("health-inbox-report", directory)
        self.assertEqual((code, result), (2, []))
        self.assertEqual(errors[0]["code"], "HEALTH_INBOX_NOT_INITIALIZED")
        code, result, errors = self.health_cli("health-inbox-init", directory)
        self.assertEqual((code, errors), (0, []))
        self.assertEqual(result[0]["result"]["records"], [])
        self.assertEqual(result[0]["external_delivery"], "NOT_RUN")
        self.assertEqual(result[0]["h24"], "NOT_RUN")
        self.health_observe_cli(directory, values=[(0, 0)], clock=[0, 0, 0])
        code, result, errors = self.health_cli("health-inbox-report", directory)
        self.assertEqual((code, errors), (0, []))
        record = result[0]["result"]["records"][0]
        self.assertEqual(record["incident_id"], 1)
        self.assertFalse(record["acknowledged"])
        self.assertFalse(record["resolved"])
        code, result, errors = self.health_cli("health-inbox-ack", directory,
                                              "--incident-id", "1")
        self.assertEqual((code, errors), (0, []))
        self.assertTrue(result[0]["result"]["acknowledged"])
        self.assertFalse(result[0]["result"]["resolved"])
        code, result, errors = self.health_cli("health-inbox-resolve", directory,
                                              "--incident-id", "1")
        self.assertEqual((code, errors), (0, []))
        self.assertTrue(result[0]["result"]["resolved"])
        code, result, errors = self.health_cli("health-inbox-resolve", directory,
                                              "--incident-id", "private-value")
        self.assertEqual((code, result), (2, []))
        self.assertEqual(errors[0]["code"], "ARGUMENTS_INVALID")
        self.assertNotIn("private-value", str(errors))

    def test_health_observer_all_terminal_reason_mappings_and_durable_dedup(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        good = (2 * 1024**3, 3 * 1024**3)
        cases = [
            ([(0, 0)], [0, 0, 0], "RESOURCE_BELOW_THRESHOLD", "RESOURCE_BELOW_THRESHOLD", 1),
            ([good], [0, 0, 3*10**9], "OBSERVATION_GAP", "OBSERVATION_GAP", 2),
            ([(None, good[1])], [0, 0, 0], "COUNTER_UNAVAILABLE", "DIAGNOSTIC_UNAVAILABLE", 3),
            ([good], [10, 11, 9], "CLOCK_INVALID", "DIAGNOSTIC_UNAVAILABLE", 3),
        ]
        for values, clock, reason, kind, expected_id in cases:
            with self.subTest(reason=reason):
                for _ in range(2):
                    code, rows, errors, calls = self.health_observe_cli(
                        directory, values=values, clock=clock)
                    self.assertEqual((code, errors, calls), (2, [], 1))
                    sample, summary = rows
                    self.assertEqual(sample["reason"], reason)
                    self.assertEqual(summary["reason"], reason)
                    self.assertEqual(summary["observation"], "STOP_REQUIRED")
                    self.assertFalse(summary["automatic_workload_stop"])
                    self.assertEqual(summary["h24"], "NOT_RUN")
                    self.assertEqual(sample["health_inbox"], summary["health_inbox"])
                    self.assertEqual(summary["health_inbox"]["registration"], "DURABLE_RECORD_CONFIRMED")
                    incident = summary["health_inbox"]["incident"]
                    self.assertEqual((incident["kind"], incident["incident_id"]), (kind, expected_id))
        code, result, errors = self.health_cli("health-inbox-report", directory)
        self.assertEqual((code, errors), (0, []))
        self.assertEqual(len(result[0]["result"]["records"]), 3)

    def test_health_observer_healthy_no_auto_resolution_or_new_incident(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        self.health_observe_cli(directory, values=[(0, 0)], clock=[0, 0, 0])
        before = ops.health_inbox.report(directory)
        good = (2 * 1024**3, 3 * 1024**3)
        code, rows, errors, calls = self.health_observe_cli(directory,
            values=[good, good], clock=[0, 0, 0, 10**9, 10**9, 10**9])
        self.assertEqual((code, errors, calls), (0, [], 2))
        self.assertEqual(rows[-1]["observation"], "OBSERVATION_COMPLETE")
        self.assertEqual(rows[-1]["health_inbox"], {"registration": "NO_INCIDENT_REQUIRED"})
        self.assertEqual(ops.health_inbox.report(directory), before)

    def test_health_observer_without_opt_in_no_inbox_calls_or_output_change(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        before = (directory / "health-inbox.json").read_bytes()
        with patch.object(ops.health_inbox, "report", side_effect=AssertionError("NO_INBOX")), \
                patch.object(ops.health_inbox, "record", side_effect=AssertionError("NO_INBOX")), \
                patch.object(ops.health_inbox, "initialize", side_effect=AssertionError("NO_INBOX")):
            code, rows, errors, calls = self.health_observe_cli(
                None, values=[(0, 0)], clock=[0, 0, 0])
        self.assertEqual((code, errors, calls), (2, [], 1))
        self.assertEqual(rows[-1]["reason"], "RESOURCE_BELOW_THRESHOLD")
        self.assertEqual(rows[-1]["observation"], "STOP_REQUIRED")
        self.assertTrue(all("health_inbox" not in row for row in rows))
        self.assertEqual((directory / "health-inbox.json").read_bytes(), before)

    def test_health_observer_invalid_storage_blocks_before_first_sample(self):
        directory = self.health_fixture()
        code, result, errors, calls = self.health_observe_cli(
            directory, values=[], clock=[])
        self.assertEqual((code, result, calls), (2, [], 0))
        self.assertEqual(errors[0]["health_inbox"], "NOT_CONFIRMED")
        self.assertEqual(errors[0]["code"], "HEALTH_INBOX_NOT_INITIALIZED")
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        state = directory / "health-inbox.json"
        state.write_bytes(b'{"schema":1,"records":[],"free_text":"synthetic-private"}')
        before = state.read_bytes()
        code, result, errors, calls = self.health_observe_cli(
            directory, values=[], clock=[])
        self.assertEqual((code, result, calls), (2, [], 0))
        self.assertEqual(errors[0]["code"], "HEALTH_INBOX_INVALID")
        self.assertNotIn("synthetic-private", str(errors))
        self.assertEqual(state.read_bytes(), before)

    def test_health_observer_invalid_policy_does_not_invent_incident(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        before = (directory / "health-inbox.json").read_bytes()
        with patch.object(ops, "_sample_resources",
                          side_effect=AssertionError("NO_SAMPLE")) as samples:
            code, rows, errors = self.health_cli("observe-resources", directory,
                "--filesystem-dir", str(directory), "--duration-seconds", "1",
                "--interval-seconds", "1", "--max-gap-seconds", "2",
                "--min-ram-mib", "0", "--min-disk-mib", "1")
        self.assertEqual((code, rows), (2, []))
        self.assertEqual(errors[0]["code"], "RESOURCE_THRESHOLD_INVALID")
        self.assertEqual((directory / "health-inbox.json").read_bytes(), before)
        samples.assert_not_called()

    def test_health_observer_capacity_failure_no_false_success(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        self.health_observe_cli(directory, values=[(0, 0)], clock=[0, 0, 0])
        before = (directory / "health-inbox.json").read_bytes()
        good = (2*1024**3, 3*1024**3)
        with patch.object(ops.health_inbox, "_MAX_INCIDENTS", 1):
            code, rows, errors, calls = self.health_observe_cli(
                directory, values=[good], clock=[0, 0, 3*10**9])
        self.assertEqual((code, rows, calls), (2, [], 1))
        self.assertEqual(errors[0]["code"], "HEALTH_INBOX_CAPACITY")
        self.assertEqual(errors[0]["health_inbox"], "NOT_CONFIRMED")
        self.assertNotIn("DURABLE_RECORD_CONFIRMED", str(errors))
        self.assertEqual((directory / "health-inbox.json").read_bytes(), before)

    def test_health_observer_retry_confirms_directory_sync_before_emitting(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        state = directory / "health-inbox.json"
        real_fsync = os.fsync
        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("synthetic directory sync failure")
            real_fsync(fd)
        with patch.object(ops.health_inbox.os, "fsync", side_effect=fail_directory):
            for retry in range(2):
                code, rows, errors, calls = self.health_observe_cli(
                    directory, values=[(0, 0)], clock=[0, 0, 0])
                self.assertEqual((code, rows, calls), (2, [], 1))
                self.assertEqual(len(errors), 1)
                self.assertEqual(errors[0]["code"], "HEALTH_INBOX_IO")
                self.assertEqual(errors[0]["health_inbox"], "NOT_CONFIRMED")
                self.assertNotIn("DURABLE_RECORD_CONFIRMED", str(errors))
                visible = ops.health_inbox.report(directory)["records"]
                self.assertEqual(len(visible), 1)
                self.assertEqual(visible[0]["incident_id"], 1)
                if retry == 0:
                    before = state.read_bytes()
                self.assertEqual(state.read_bytes(), before)
        synced = []
        def track(fd):
            synced.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            real_fsync(fd)
        with patch.object(ops.health_inbox.os, "fsync", side_effect=track), \
                patch.object(ops.health_inbox.os, "replace", side_effect=AssertionError("NO_REWRITE")):
            code, rows, errors, calls = self.health_observe_cli(
                directory, values=[(0, 0)], clock=[0, 0, 0])
        self.assertEqual(synced, [False, True])
        self.assertEqual((code, errors, calls), (2, [], 1))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["health_inbox"]["registration"], "DURABLE_RECORD_CONFIRMED")
        self.assertEqual(rows[-1]["health_inbox"]["registration"], "DURABLE_RECORD_CONFIRMED")
        self.assertEqual(rows[-1]["health_inbox"]["incident"], visible[0])
        self.assertEqual(state.read_bytes(), before)

    def test_health_observer_persists_before_terminal_output_and_retry_dedups(self):
        directory = self.health_fixture()
        self.assertEqual(self.health_cli("health-inbox-init", directory)[0], 0)
        observed = []

        class BrokenOutput(io.StringIO):
            def write(self, text):
                observed.extend(ops.health_inbox.report(directory)["records"])
                raise OSError("synthetic output interruption")

        code, rows, errors, calls = self.health_observe_cli(
            directory, values=[(0, 0)], clock=[0, 0, 0], output=BrokenOutput())
        self.assertEqual((code, rows, calls), (2, [], 1))
        self.assertEqual(errors[0]["code"], "PRIVATE_OPERATION_FAILED")
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0]["kind"], "RESOURCE_BELOW_THRESHOLD")
        code, rows, errors, calls = self.health_observe_cli(
            directory, values=[(0, 0)], clock=[0, 0, 0])
        self.assertEqual((code, errors, calls), (2, [], 1))
        self.assertEqual(rows[-1]["health_inbox"]["incident"], observed[0])
        self.assertEqual(ops.health_inbox.report(directory)["records"], observed)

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


@unittest.skipUnless(os.name == "posix", "private POSIX inbox")
class NeutralWrapperContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inbox = self.root / "private"
        self.inbox.mkdir(mode=0o700)
        self.fs = self.root / "synthetic-fs"
        self.fs.mkdir(mode=0o700)
        self.emitted = []
        for module, name in [(setup, "_file"), (ops, "_setup_config"), (setup, "_assemble"),
                             (ops, "_sample_resources"), (socket, "socket"), (subprocess, "Popen")]:
            capture = patch.object(module, name, side_effect=AssertionError("PROHIBITED_OPERATION"))
            mock = capture.start()
            self.addCleanup(capture.stop)
            self.addCleanup(mock.assert_not_called)

    def invoke(self, fake):
        with patch.object(ops, "observe_resources", side_effect=fake):
            return ops._observe_with_health_inbox(self.fs, self.inbox, emit=self.emitted.append)

    def test_preflight_invalid_storage_blocks_mock_observer(self):
        mock = Mock(return_value={"reason": None, "observation": "OBSERVATION_COMPLETE"})
        with patch.object(ops, "observe_resources", mock):
            with self.assertRaisesRegex(ops.health_inbox.HealthInboxError, "HEALTH_INBOX_NOT_INITIALIZED"):
                ops._observe_with_health_inbox(self.fs, self.inbox, emit=self.emitted.append)
        mock.assert_not_called()
        self.assertEqual(self.emitted, [])

    def test_unknown_terminal_rejected_without_writing(self):
        ops.health_inbox.initialize(self.inbox)
        def fake(directory, *, emit):
            emit({"reason": "UNKNOWN_SYNTHETIC_REASON"})
            return {"reason": "UNKNOWN_SYNTHETIC_REASON", "observation": "STOP_REQUIRED"}
        with self.assertRaisesRegex(setup.SetupError, "HEALTH_INBOX_OBSERVATION_INVALID"):
            self.invoke(fake)
        self.assertEqual(self.emitted, [])
        self.assertEqual(ops.health_inbox.report(self.inbox)["records"], [])

    def test_second_terminal_rejected_without_second_record(self):
        ops.health_inbox.initialize(self.inbox)
        def fake(directory, *, emit):
            emit({"reason": "RESOURCE_BELOW_THRESHOLD"})
            emit({"reason": "OBSERVATION_GAP"})
            return {"reason": "OBSERVATION_GAP", "observation": "STOP_REQUIRED"}
        with self.assertRaisesRegex(setup.SetupError, "HEALTH_INBOX_OBSERVATION_INVALID"):
            self.invoke(fake)
        self.assertEqual(len(self.emitted), 1)
        self.assertEqual([r["kind"] for r in ops.health_inbox.report(self.inbox)["records"]],
                         ["RESOURCE_BELOW_THRESHOLD"])

    def test_summary_reason_mismatch_rejected_preserving_durable_record(self):
        ops.health_inbox.initialize(self.inbox)
        def fake(directory, *, emit):
            emit({"reason": "RESOURCE_BELOW_THRESHOLD"})
            return {"reason": "OBSERVATION_GAP", "observation": "STOP_REQUIRED"}
        with self.assertRaisesRegex(setup.SetupError, "HEALTH_INBOX_OBSERVATION_INVALID"):
            self.invoke(fake)
        self.assertEqual(len(self.emitted), 1)
        self.assertEqual([r["kind"] for r in ops.health_inbox.report(self.inbox)["records"]],
                         ["RESOURCE_BELOW_THRESHOLD"])

    def test_summary_stop_without_terminal_rejected(self):
        ops.health_inbox.initialize(self.inbox)
        def fake(directory, *, emit):
            emit({"reason": None})
            return {"reason": None, "observation": "STOP_REQUIRED"}
        with self.assertRaisesRegex(setup.SetupError, "HEALTH_INBOX_OBSERVATION_INVALID"):
            self.invoke(fake)
        self.assertEqual(ops.health_inbox.report(self.inbox)["records"], [])
        self.assertEqual(self.emitted, [{"reason": None}])


if __name__ == "__main__":
    unittest.main()
