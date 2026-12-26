import contextlib
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "r26_install", Path(__file__).resolve().parents[2] / "ops/portable/install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class PortableBundle(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.wh = self.root / "wheels"
        self.wh.mkdir()
        self.name = "simmer_master-0.2.0-py3-none-any.whl"
        (self.wh / self.name).write_bytes(b"fixture only")
        self.wheels = {self.name: installer.digest(self.wh / self.name)}

    def seal(self, wheels=None):
        raw = json.dumps({"schema": 1, "wheels": self.wheels if wheels is None else wheels}).encode()
        (self.root / "manifest.json").write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_exact_manifest_and_wheel(self):
        want = self.seal()
        self.assertEqual(installer.read_bundle(self.root, want), (self.name, self.wheels))
        with self.assertRaisesRegex(ValueError, "Manifest SHA"):
            installer.read_bundle(self.root, "a" * 64)

    def test_changed_and_unlisted_wheels_fail(self):
        want = self.seal()
        (self.wh / self.name).write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError, "Wheel SHA"):
            installer.read_bundle(self.root, want)
        (self.wh / "other.whl").touch()
        with self.assertRaisesRegex(ValueError, "unlisted"):
            installer.read_bundle(self.root, want)

    def test_nested_or_case_duplicate_rejected(self):
        for name, why in [("elsewhere/original.whl", "Invalid wheel"), (self.name.upper(), "duplicate")]:
            want = self.seal({**self.wheels, name: "0" * 64})
            with self.assertRaisesRegex(ValueError, why):
                installer.read_bundle(self.root, want)

    def test_existing_release_is_not_overwritten(self):
        target = self.root / "previous"
        target.mkdir()
        marker = target / "old"
        marker.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            installer.install(self.root, self.seal(), target)
        self.assertEqual(marker.read_bytes(), b"preserve")

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits")
    def test_receipt_is_private_whatever_the_umask(self):
        want = self.seal()
        for umask in (0o000, 0o002, 0o022, 0o077):
            with self.subTest(umask=oct(umask)):
                target = self.root / f"release-{umask:o}"
                previous = os.umask(umask)
                try:
                    # Fixture wheel: no interpreter is created and nothing is installed.
                    with patch.object(installer.venv, "EnvBuilder"), patch.object(installer.subprocess, "run"):
                        installer.install(self.root, want, target)
                finally:
                    os.umask(previous)
                receipt = target / "offline-install.json"
                self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o700)
                self.assertEqual(json.loads(receipt.read_text(encoding="utf-8")), {
                    "manifest_sha256": want, "application_wheel": self.name,
                    "network": "NO_INDEX", "service_started": False})

    @unittest.skipUnless(os.name == "posix", "POSIX permission bits and symlinks")
    def test_unsafe_release_parent_rejected_before_staging(self):
        want = self.seal()
        sentinel = self.root / "old-release"
        sentinel.mkdir(mode=0o700)
        marker = sentinel / "preserve"
        marker.write_bytes(b"old release")
        exposed = self.root / "exposed"
        exposed.mkdir(mode=0o700)
        exposed.chmod(0o755)
        writable = self.root / "writable-ancestor"
        writable.mkdir(mode=0o700)
        inner = writable / "private"
        inner.mkdir(mode=0o700)
        writable.chmod(0o777)
        alias = self.root / "alias"
        alias.symlink_to(sentinel, target_is_directory=True)
        nested_alias = self.root / "nested-alias"
        nested_alias.symlink_to(self.root, target_is_directory=True)
        sticky = self.root / "sticky"
        sticky.mkdir(mode=0o700)
        sticky.chmod(0o1777)
        unsafe_targets = (
            exposed / "new", inner / "new", alias / "new",
            nested_alias / "old-release" / "new", sticky / "new",
            self.root / "old-release" / ".." / "new",
        )
        for target in unsafe_targets:
            with self.subTest(target=target):
                with patch.object(installer.venv, "EnvBuilder") as env, \
                        patch.object(installer.subprocess, "run") as run:
                    with self.assertRaisesRegex(ValueError, "[Uu]nsafe release parent|Release parent must be owned and private"):
                        installer.install(self.root, want, target)
                    env.assert_not_called()
                    run.assert_not_called()
                self.assertFalse(os.path.lexists(target))
                self.assertEqual(marker.read_bytes(), b"old release")

    @unittest.skipUnless(os.name == "posix", "POSIX UID ownership")
    def test_non_owned_private_release_parent_is_rejected(self):
        parent = self.root / "private"
        parent.mkdir(mode=0o700)
        target = parent / "release"
        want = self.seal()
        original_lstat = Path.lstat

        def wrong_owner(path):
            info = original_lstat(path)
            if path != parent:
                return info
            values = list(info)
            values[4] = info.st_uid + 1
            return os.stat_result(values)

        with patch.object(Path, "lstat", new=wrong_owner), \
                patch.object(installer.venv, "EnvBuilder") as env, \
                patch.object(installer.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "Release parent must be owned and private"):
                installer.install(self.root, want, target)
            env.assert_not_called()
            run.assert_not_called()
        self.assertFalse(os.path.lexists(target))

    @unittest.skipUnless(hasattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT"), "reparse marker fixture")
    def test_reparse_marker_is_rejected_before_staging(self):
        parent = self.root / "private-reparse"
        parent.mkdir(mode=0o700)
        target = parent / "release"
        want = self.seal()
        original_lstat = Path.lstat

        def marked(path):
            info = original_lstat(path)
            if path != parent:
                return info
            marked_info = mock_stat(info)
            return marked_info

        def mock_stat(info):
            # Synthetic marker models a directory reparse point; no actual Windows ACL claim.
            from types import SimpleNamespace
            return SimpleNamespace(st_mode=info.st_mode, st_uid=info.st_uid,
                                   st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)

        with patch.object(Path, "lstat", new=marked), \
                patch.object(installer.venv, "EnvBuilder") as env, \
                patch.object(installer.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "Unsafe release parent path"):
                installer.install(self.root, want, target)
            env.assert_not_called()
            run.assert_not_called()
        self.assertFalse(os.path.lexists(target))

    @unittest.skipUnless(os.name == "posix", "POSIX sticky bit")
    def test_private_parent_below_sticky_ancestor_is_allowed(self):
        sticky = self.root / "sticky"
        sticky.mkdir(mode=0o700)
        sticky.chmod(0o1777)
        private = sticky / "private"
        private.mkdir(mode=0o700)
        with patch.object(installer.venv, "EnvBuilder"), patch.object(installer.subprocess, "run"):
            installer.install(self.root, self.seal(), private / "release")
        self.assertTrue((private / "release" / "offline-install.json").is_file())

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_recorded_inventory_and_readonly_cli(self):
        target, pin, sentinel = self._recorded_release()
        receipt = json.loads((target / installer._RECEIPT).read_text())
        self.assertEqual(set(receipt), {"manifest_sha256", "application_wheel", "network", "service_started"})
        sidecar = target / installer._INVENTORY
        self.assertEqual(stat.S_IMODE(sidecar.stat().st_mode), 0o600)
        self.assertEqual(hashlib.sha256(sidecar.read_bytes()).hexdigest(), pin)
        original = {p.name: p.read_bytes() for p in (sidecar, target / installer._RECEIPT)}
        report = installer.verify_inventory(target, pin)
        self.assertEqual(report, {"result": "INTEGRITY_MATCH_ONLY", "entries": 4,
            "service_status": "NOT_VERIFIED", "uninstall_authorized": False,
            "service_started": False, "state_deleted": False})
        out = io.StringIO()
        with patch.object(sys, "argv", ["install.py", "--verify-inventory", str(target), pin]), contextlib.redirect_stdout(out):
            installer.main()
        self.assertEqual(json.loads(out.getvalue()), report)
        self.assertNotIn(str(target), out.getvalue())
        denied = io.StringIO()
        with patch.object(sys, "argv", ["install.py", "--verify-inventory", str(target), "a" * 64]), contextlib.redirect_stdout(denied):
            with self.assertRaises(SystemExit) as exc:
                installer.main()
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(json.loads(denied.getvalue())["result"], "INVENTORY_BLOCKED")
        self.assertNotIn(str(target), denied.getvalue())
        self.assertEqual(sentinel.read_bytes(), b"outside remains untouched")
        self.assertEqual({p.name: p.read_bytes() for p in (sidecar, target / installer._RECEIPT)}, original)

    def _recorded_release(self, name="recorded", *, alteration=None):
        target = self.root / name
        sentinel = self.root / "outside-inventory"
        sentinel.write_bytes(b"outside remains untouched")
        def make_venv(path):
            path.mkdir(mode=0o700)
            (path / "bin").mkdir(mode=0o700)
            (path / "bin" / "python").symlink_to(sentinel)
            file = path / "fixture.txt"
            file.write_bytes(b"installed artifact")
            file.chmod(0o600)
            if alteration is not None:
                alteration(path, file)
        with patch.object(installer.venv, "EnvBuilder") as env, patch.object(installer.subprocess, "run"):
            env.return_value.create.side_effect = make_venv
            pin = installer.install(self.root, self.seal(), target, record_inventory=True)
        return target, pin, sentinel

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_denies_unknown_or_changed_before_content(self):
        for kind in ("unknown", "changed", "retargeted", "renamed"):
            with self.subTest(kind=kind):
                target, pin, sentinel = self._recorded_release(kind)
                v = target / "venv"
                if kind == "unknown":
                    (v / "unmanaged-user-data").write_bytes(b"must not read or remove")
                elif kind == "changed":
                    (v / "fixture.txt").write_bytes(b"modified! artifact")
                elif kind == "retargeted":
                    (v / "bin" / "python").unlink()
                    (v / "bin" / "python").symlink_to(self.root / "different")
                else:
                    (v / "fixture.txt").rename(v / "renamed")
                with patch.object(installer, "_hash_regular") as hash_file:
                    with self.assertRaisesRegex(ValueError, "Release inventory (metadata mismatch|entry set mismatch)"):
                        installer.verify_inventory(target, pin)
                    hash_file.assert_not_called()
                self.assertEqual(sentinel.read_bytes(), b"outside remains untouched")
                if kind == "unknown":
                    self.assertEqual((v / "unmanaged-user-data").read_bytes(), b"must not read or remove")

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_pin_receipt_and_layout_denials(self):
        target, pin, sentinel = self._recorded_release()
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            installer.verify_inventory(target, "a" * 64)
        receipt = target / installer._RECEIPT
        original = receipt.read_bytes()
        receipt.write_bytes(b"not the pinned receipt")
        with self.assertRaisesRegex(ValueError, "receipt mismatch"):
            installer.verify_inventory(target, pin)
        receipt.write_bytes(original)
        (target / "user-state.db").write_bytes(b"untouched")
        with self.assertRaisesRegex(ValueError, "entry limit|unexpected layout"):
            installer.verify_inventory(target, pin)
        self.assertEqual((target / "user-state.db").read_bytes(), b"untouched")
        self.assertEqual(sentinel.read_bytes(), b"outside remains untouched")

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_rechecks_metadata_before_second_pass_file_hash(self):
        target, pin, sentinel = self._recorded_release()
        original_scan = installer._scan_inventory
        def changed(root, mount, *, with_hash, expected=None):
            if with_hash:
                (target / "venv" / "fixture.txt").write_bytes(b"modified! artifact")
            return original_scan(root, mount, with_hash=with_hash, expected=expected)
        with patch.object(installer, "_scan_inventory", side_effect=changed), \
                patch.object(installer, "_hash_regular", wraps=installer._hash_regular) as hash_file:
            with self.assertRaisesRegex(ValueError, "metadata mismatch"):
                installer.verify_inventory(target, pin)
            hash_file.assert_not_called()
        self.assertEqual(sentinel.read_bytes(), b"outside remains untouched")

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_sidecar_privacy_and_duplicate_schema(self):
        target, pin, sentinel = self._recorded_release()
        sidecar = target / installer._INVENTORY
        original = sidecar.read_bytes()
        sidecar.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "metadata file not private"):
            installer.verify_inventory(target, pin)
        sidecar.chmod(0o600)
        duplicate = b'{"schema":1,' + original[1:]
        sidecar.write_bytes(duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate manifest key"):
            installer.verify_inventory(target, hashlib.sha256(duplicate).hexdigest())
        nested = b"[" * 2000 + b"0" + b"]" * 2000
        sidecar.write_bytes(nested)
        denied = io.StringIO()
        with patch.object(sys, "argv", ["install.py", "--verify-inventory", str(target), hashlib.sha256(nested).hexdigest()]), contextlib.redirect_stdout(denied):
            with self.assertRaises(SystemExit) as exc:
                installer.main()
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(json.loads(denied.getvalue())["result"], "INVENTORY_BLOCKED")
        self.assertNotIn(str(target), denied.getvalue())
        # Parser recursion behavior differs across Python builds; the CLI must
        # redact this specific exception even when the decoder raises it.
        denied = io.StringIO()
        with patch.object(installer, "verify_inventory", side_effect=RecursionError("private-fixture-value")), \
                patch.object(sys, "argv", ["install.py", "--verify-inventory", str(target), pin]), contextlib.redirect_stdout(denied):
            try:
                with self.assertRaises(SystemExit) as exc:
                    installer.main()
            except RecursionError:
                self.fail("Unredacted recursion error escaped")
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(json.loads(denied.getvalue())["result"], "INVENTORY_BLOCKED")
        self.assertNotIn("private-fixture-value", denied.getvalue())
        self.assertEqual(sentinel.read_bytes(), b"outside remains untouched")

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_fails_closed_before_receipt_on_unsafe_new_release(self):
        variants = {
            "hardlink": lambda v, f: os.link(f, v / "hardlink"),
            "fifo": lambda v, f: os.mkfifo(v / "fifo"),
            "writable": lambda v, f: f.chmod(0o666),
            "too-large": lambda v, f: f.write_bytes(b"x" * 65),
        }
        for name, alter in variants.items():
            with self.subTest(name=name):
                with patch.object(installer, "_INVENTORY_FILE", 64):
                    with self.assertRaisesRegex(ValueError, "unsafe entry|byte limit"):
                        self._recorded_release(name, alteration=alter)
                self.assertFalse((self.root / name / installer._RECEIPT).exists())
                self.assertFalse((self.root / name / installer._INVENTORY).exists())
        with patch.object(installer, "_mint_inventory", side_effect=OSError("synthetic sidecar failure")):
            with self.assertRaises(OSError):
                self._recorded_release("sidecar-fail")
        self.assertFalse((self.root / "sidecar-fail" / installer._RECEIPT).exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux descriptor inventory")
    def test_inventory_refuses_mount_mismatch_and_unrecorded_release(self):
        target, pin, _ = self._recorded_release()
        actual_mount = installer._mount
        calls = 0
        def changed_mount(fd):
            nonlocal calls
            calls += 1
            return actual_mount(fd) if calls == 1 else actual_mount(fd) + 1
        with patch.object(installer, "_mount", side_effect=changed_mount), patch.object(installer, "_hash_regular", wraps=installer._hash_regular) as hash_file:
            with self.assertRaisesRegex(ValueError, "identity or mount changed"):
                installer.verify_inventory(target, pin)
            hash_file.assert_not_called()
        (target / installer._INVENTORY).unlink()  # Synthetic fixture only.
        with self.assertRaisesRegex(ValueError, "unexpected layout"):
            installer.verify_inventory(target, pin)

    def test_inventory_unsupported_platform_denied_before_creation(self):
        with patch.object(installer.sys, "platform", "win32"):
            with self.assertRaisesRegex(ValueError, "requires Linux"):
                installer.install(self.root, self.seal(), self.root / "unsupported", record_inventory=True)
        self.assertFalse((self.root / "unsupported").exists())

    @unittest.skipUnless(os.name == "posix", "symlinks without privileges")
    def test_unexpected_receipt_is_never_overwritten_or_followed(self):
        want = self.seal()
        outside = self.root / "outside"
        outside.write_bytes(b"preserve")
        for kind in ("file", "symlink"):
            with self.subTest(kind=kind):
                target = self.root / f"release-{kind}"
                receipt = target / "offline-install.json"

                def appear(*args, **kwargs):
                    if not os.path.lexists(receipt):
                        receipt.symlink_to(outside) if kind == "symlink" else receipt.write_bytes(b"preserve")

                with patch.object(installer.venv, "EnvBuilder"), \
                        patch.object(installer.subprocess, "run", side_effect=appear):
                    with self.assertRaises(FileExistsError):
                        installer.install(self.root, want, target)
                self.assertEqual(receipt.read_bytes(), b"preserve")
        self.assertEqual(outside.read_bytes(), b"preserve")
