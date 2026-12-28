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

    def test_cp311_input_reparse_metadata_denied(self):
        # Model Python 3.11 Path: no is_junction() method. Authenticated dummy
        # input bytes remain valid; denial must be the file type, not a bad pin.
        from types import SimpleNamespace
        from io import BytesIO

        name = self.name
        wheel = b"fixture only"
        wheels = {name: hashlib.sha256(wheel).hexdigest()}
        raw = json.dumps({"schema": 1, "wheels": wheels}).encode()
        pin = hashlib.sha256(raw).hexdigest()

        class Entry:
            def __init__(self, path, reparse):
                self.path, self.reparse = path, reparse
                self.name = path.rsplit("/", 1)[-1]

            def __truediv__(self, name):
                return Entry(self.path + "/" + name, self.reparse)

            def lstat(self):
                mode = stat.S_IFDIR if self.path == "root/wheels" else stat.S_IFREG
                return SimpleNamespace(st_mode=mode, st_file_attributes=(
                    stat.FILE_ATTRIBUTE_REPARSE_POINT if self.path == self.reparse else 0))

            def exists(self):
                return True

            def is_dir(self):
                return self.path == "root/wheels"

            def is_symlink(self):
                return False

            def iterdir(self):
                return iter([self / name])

            def open(self, mode):
                return BytesIO(raw if self.name == "manifest.json" else wheel)

        self.assertEqual(installer.read_bundle(Entry("root", None), pin), (name, wheels))
        for path, error in (("root/wheels", "Invalid wheelhouse directory"),
                            ("root/manifest.json", "Missing or nonregular manifest"),
                            ("root/wheels/" + name, "Wheel SHA-256 or file type mismatch")):
            with self.subTest(path=path):
                with self.assertRaisesRegex(ValueError, error):
                    installer.read_bundle(Entry("root", path), pin)
        with self.assertRaisesRegex(ValueError, "Manifest SHA-256 mismatch"):
            installer.read_bundle(Entry("root", None), "0" * 64)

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

    def test_existing_file_target_legacy_error_and_content_unchanged(self):
        target = self.root / "existing-file"
        target.write_bytes(b"outside remains untouched")
        with self.assertRaises(FileExistsError):
            installer.install(self.root, self.seal(), target)
        self.assertEqual(target.read_bytes(), b"outside remains untouched")

    def test_missing_ensurepip_denies_install_before_writes_but_not_verification(self):
        want = self.seal()
        for fault in (None, ImportError("fixture"), ValueError("fixture")):
            with self.subTest(fault=type(fault).__name__):
                target = self.root / "not-created"
                with patch("importlib.util.find_spec", side_effect=fault, return_value=None), \
                        patch.object(installer.venv, "EnvBuilder") as env:
                    self.assertEqual(installer.read_bundle(self.root, want), (self.name, self.wheels))
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with patch.object(sys, "argv", ["install.py", str(self.root), want, str(target)]), \
                            contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as exc:
                            installer.main()
                    self.assertEqual(exc.exception.code, 2)
                    self.assertEqual(stderr.getvalue(), "PYTHON_ENSUREPIP_UNAVAILABLE\n")
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertFalse(target.exists())
                    env.assert_not_called()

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

    def _managed_fixture(self):
        root = self.root / "managed"
        installer.managed_init(root)
        for name in installer._MANAGED_PROTECTED:
            sentinel = root / "protected" / name / "dummy"
            sentinel.write_bytes(("fixture-" + name).encode())
            sentinel.chmod(0o600)
        return root

    def _managed_add(self, root, name):
        def make_venv(path):
            path.mkdir(mode=0o700)
            (path / "bin").mkdir(mode=0o700)
            (path / "bin" / "python").symlink_to(sys.executable)
            (path / "artifact").write_bytes(b"dummy artifact")
        with patch.object(installer.venv, "EnvBuilder") as env, patch.object(installer.subprocess, "run"):
            env.return_value.create.side_effect = make_venv
            return installer.managed_install(root, name, self.root, self.seal())["inventory_sha256"]

    def _managed_state(self, root):
        return json.loads((root / installer._MANAGED_REGISTRY).read_bytes())

    def _assert_protected(self, root):
        for name in installer._MANAGED_PROTECTED:
            self.assertEqual((root / "protected" / name / "dummy").read_bytes(), ("fixture-" + name).encode())

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_missing_ensurepip_does_not_leave_managed_pending(self):
        root = self._managed_fixture()
        manifest = self.seal()
        registry = root / installer._MANAGED_REGISTRY
        before = registry.read_bytes()
        for fault in (None, ImportError("fixture"), ValueError("fixture")):
            with self.subTest(fault=type(fault).__name__):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch("importlib.util.find_spec", side_effect=fault, return_value=None), \
                        patch.object(installer.venv, "EnvBuilder") as env, \
                        contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as exc:
                        installer._managed_main(["--managed-install", str(root), "a", str(self.root), manifest])
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(stderr.getvalue(), "PYTHON_ENSUREPIP_UNAVAILABLE\n")
                self.assertEqual(json.loads(stdout.getvalue()), {
                    "result": "MANAGED_BLOCKED_OR_INCOMPLETE", "host_service_status": "NOT_VERIFIED",
                    "service_started": False, "state_deleted": False})
                env.assert_not_called()
                self.assertEqual(registry.read_bytes(), before)
                self.assertIsNone(self._managed_state(root)["pending"])
                self.assertFalse((root / "releases" / "a").exists())
                self.assertEqual(list((root / "quarantine").iterdir()), [])
                self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_fresh_copied_mode_tightens_only_new_regular_files(self):
        root = self._managed_fixture()
        external = self.root / "external-dummy"
        external.write_bytes(b"outside")
        external.chmod(0o777)
        def make_venv(path):
            path.mkdir(mode=0o700)
            (path / "bin").mkdir(mode=0o700)
            (path / "bin" / "python").symlink_to(sys.executable)
            (path / "bin" / "outside-link").symlink_to(external)
            for name, mode in (("copied", 0o777), ("data", 0o666), ("private", 0o700)):
                item = path / "bin" / name
                item.write_bytes(b"fixture")
                item.chmod(mode)
        with patch.object(installer.venv, "EnvBuilder") as env, patch.object(installer.subprocess, "run"):
            env.return_value.create.side_effect = make_venv
            try:
                pin = installer.managed_install(root, "a", self.root, self.seal())["inventory_sha256"]
            except (ValueError, OSError):
                self.fail("New copied-mode fixture must seal after tightening")
        target = root / "releases" / "a"
        for name, mode in (("copied", 0o755), ("data", 0o644), ("private", 0o700)):
            self.assertEqual(stat.S_IMODE((target / "venv" / "bin" / name).stat().st_mode), mode)
        self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o777)
        self.assertEqual(external.read_bytes(), b"outside")
        self.assertEqual(installer.verify_inventory(target, pin)["result"], "INTEGRITY_MATCH_ONLY")
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_fresh_preflight_denies_alias_special_mount_before_chmod(self):
        for case in ("hardlink", "fifo", "mount"):
            with self.subTest(case=case):
                root = self.root / ("managed-unsafe-" + case)
                installer.managed_init(root)
                external = self.root / ("external-" + case)
                external.write_bytes(b"outside")
                external.chmod(0o777)
                target = root / "releases" / "a"
                def make_venv(path):
                    path.mkdir(mode=0o700)
                    safe = path / "a-copied"
                    safe.write_bytes(b"fixture")
                    safe.chmod(0o777)
                    bad = path / "z-bad"
                    if case == "hardlink":
                        bad.hardlink_to(external)
                    elif case == "fifo":
                        os.mkfifo(bad, 0o600)
                    else:
                        bad.write_bytes(b"mock-only")
                        bad.chmod(0o777)
                original_mount = installer._mount
                def mocked_mount(fd):
                    result = original_mount(fd)
                    bad = target / "venv" / "z-bad"
                    if case == "mount" and bad.exists() and os.fstat(fd).st_ino == bad.stat().st_ino:
                        return result + 1
                    return result
                with patch.object(installer.venv, "EnvBuilder") as env, patch.object(installer.subprocess, "run"), patch.object(installer, "_mount", side_effect=mocked_mount):
                    env.return_value.create.side_effect = make_venv
                    with self.assertRaises((ValueError, OSError)):
                        installer.managed_install(root, "a", self.root, self.seal())
                self.assertEqual(stat.S_IMODE((target / "venv" / "a-copied").stat().st_mode), 0o777)
                self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o777)
                self.assertEqual(external.read_bytes(), b"outside")
                self.assertFalse((target / installer._INVENTORY).exists())
                self.assertFalse((target / installer._RECEIPT).exists())
                self.assertEqual(self._managed_state(root)["pending"], {"action": "INSTALL", "release": "a"})

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_selected_wrong_pin_confirmation_and_legacy_bypass(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "only-release")
        target = root / "releases" / "only-release"
        for slot in ("active", "rollback"):
            installer.managed_select(root, slot, "only-release")
            with self.assertRaisesRegex(ValueError, "MANAGED_SELECTED_OR_PIN"):
                installer.managed_remove(root, "only-release", pin, "only-release")
            installer.managed_select(root, slot, "none")
        for badpin, confirm in (("0" * 64, "only-release"), (pin, "other")):
            with self.assertRaises(ValueError):
                installer.managed_remove(root, "only-release", badpin, confirm)
        for bad in ("../outside", "a/b", "Mixed", "none", "", "x" * 64):
            with self.assertRaises(ValueError):
                installer.managed_remove(root, bad, pin, bad)
        with patch.object(installer.venv, "EnvBuilder") as env, patch.object(installer.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "Use the managed store"):
                installer.install(self.root, self.seal(), root / "releases" / "bypass")
            env.assert_not_called()
            run.assert_not_called()
        self.assertIsNone(self._managed_state(root)["pending"])
        self.assertEqual(installer.verify_inventory(target, pin)["result"], "INTEGRITY_MATCH_ONLY")
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_unknown_or_tampered_release_denied_before_rename(self):
        for tag in ("extra", "changed", "hardlink"):
            with self.subTest(tag=tag):
                root = self.root / f"managed-{tag}"
                installer.managed_init(root)
                pin = self._managed_add(root, "a")
                target = root / "releases" / "a" / "venv"
                artifact = target / "artifact"
                if tag == "extra":
                    (target / "user-file").write_bytes(b"never remove")
                elif tag == "changed":
                    artifact.write_bytes(b"changed")
                else:
                    (self.root / "hardlink-sentinel").hardlink_to(artifact)
                with patch.object(installer, "_managed_rename_noreplace") as rename:
                    with self.assertRaises((ValueError, OSError)):
                        installer.managed_remove(root, "a", pin, "a")
                    rename.assert_not_called()
                self.assertIsNone(self._managed_state(root)["pending"])
                self.assertTrue(target.is_dir())
                if tag == "extra":
                    self.assertEqual((target / "user-file").read_bytes(), b"never remove")
                if tag == "hardlink":
                    self.assertEqual((self.root / "hardlink-sentinel").read_bytes(), b"dummy artifact")

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_unrecorded_layout_and_protected_link_fail_closed(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        other = root / "releases" / "unrecorded"
        other.mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError, "MANAGED_RELEASE_LAYOUT"):
            installer.managed_remove(root, "a", pin, "a")
        other.rmdir()
        link = root / "protected" / "backup" / "alias"
        link.symlink_to(root / "releases" / "a" / "venv" / "artifact")
        with self.assertRaisesRegex(ValueError, "MANAGED_PROTECTED_ENTRY"):
            installer.managed_remove(root, "a", pin, "a")
        self.assertTrue(link.is_symlink())
        link.unlink()
        self._assert_protected(root)
        self.assertIsNone(self._managed_state(root)["pending"])
        self.assertTrue((root / "releases" / "a").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_lease_blocks_concurrent_writer_and_corrupt_registry(self):
        import fcntl
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        registry = root / installer._MANAGED_REGISTRY
        raw = registry.read_bytes()
        with (root / installer._MANAGED_LOCK).open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, "MANAGED_BUSY"):
                installer.managed_remove(root, "a", pin, "a")
        self.assertEqual(registry.read_bytes(), raw)
        registry.write_bytes(b'{"schema":1,"schema":1}')
        with self.assertRaises(ValueError):
            installer.managed_remove(root, "a", pin, "a")
        self.assertEqual(registry.read_bytes(), b'{"schema":1,"schema":1}')
        self.assertTrue((root / "releases" / "a").is_dir())
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_interrupted_quarantine_remains_pending_no_retry(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        bpin = self._managed_add(root, "b")
        # Simulated interruption in synthetic store after actual atomic rename,
        # before any recursive removal. Pending state prevents automatic cleanup.
        with patch.object(installer, "_managed_remove_verified", side_effect=OSError("dummy failure")):
            with self.assertRaises(OSError):
                installer.managed_remove(root, "a", pin, "a")
        self.assertFalse((root / "releases" / "a").exists())
        self.assertTrue((root / "quarantine" / "a" / "venv" / "artifact").is_file())
        self.assertEqual(self._managed_state(root)["pending"], {"action": "REMOVE", "release": "a"})
        for call in (lambda: installer.managed_remove(root, "a", pin, "a"),
                     lambda: installer.managed_remove(root, "b", bpin, "b"),
                     lambda: installer.managed_select(root, "active", "b")):
            with self.assertRaisesRegex(ValueError, "MANAGED_REGISTRY_OR_PENDING"):
                call()
        self.assertEqual(installer.verify_inventory(root / "releases" / "b", bpin)["result"], "INTEGRITY_MATCH_ONLY")
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_real_empty_wheel_cli_install_remove_reinstall(self):
        import subprocess
        import zipfile
        # Empty wheel, with no importable application and no dependencies.
        wheel = self.wh / self.name
        dist = "simmer_master-0.2.0.dist-info/"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr(dist + "METADATA", "Metadata-Version: 2.1\nName: simmer-master\nVersion: 0.2.0\n")
            archive.writestr(dist + "WHEEL", "Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            archive.writestr(dist + "RECORD", "")
        self.wheels[self.name] = installer.digest(wheel)
        manifest = self.seal()
        root = self.root / "managed-real"
        cli = Path(installer.__file__).resolve()

        def diagnose_install_failure(release_id):
            # This diagnostic is confined to this test's empty-wheel fixtures. Never
            # retry the pending archive, report only fixed phases/metadata, not paths,
            # raw process output or exception strings.
            release = root / "releases" / release_id
            existence = {name: (release / name).exists() for name in (
                ".verified_wheels", "venv", "venv/bin/python", installer._INVENTORY, installer._RECEIPT)}
            if existence["venv"]:
                existence["venv_mode"] = oct(stat.S_IMODE((release / "venv").lstat().st_mode))
            env = {"PATH": os.environ["PATH"], "HOME": str(self.root)}
            diagnostic_root = self.root / "managed-diagnostic"
            init = subprocess.run([sys.executable, "-B", str(cli), "--managed-init", str(diagnostic_root)],
                                  capture_output=True, text=True, timeout=120, umask=0o002, env=env)
            if init.returncode:
                return {"original": existence, "init_exit": init.returncode}
            for name in installer._MANAGED_PROTECTED:
                sentinel = diagnostic_root / "protected" / name / "dummy"
                sentinel.write_bytes(("fixture-" + name).encode())
                sentinel.chmod(0o600)
            probe = '''import json, os, runpy, subprocess, sys
cli = sys.argv[1]
sys.argv = sys.argv[1:]
def trace(frame, event, arg):
    if event == 'exception' and frame.f_code.co_filename == cli and frame.f_code.co_name == '_managed_main':
        kind, exc, tb = arg
        if kind is not SystemExit:
            chain = []
            details = {}
            while tb:
                f = tb.tb_frame
                if f.f_code.co_filename == cli:
                    chain.append([f.f_code.co_name, tb.tb_lineno])
                    if f.f_code.co_name == 'visit' and 'info' in f.f_locals:
                        i = f.f_locals['info']
                        details.update(mode=oct(i.st_mode), uid_matches=(i.st_uid == os.geteuid()), nlink=i.st_nlink, same_device=(i.st_dev == f.f_locals.get('device')))
                tb = tb.tb_next
            if isinstance(exc, OSError):
                details['errno'] = exc.errno
            if isinstance(exc, subprocess.CalledProcessError):
                details['returncode'] = exc.returncode
                c = exc.cmd if isinstance(exc.cmd, (list, tuple)) else []
                details['stage'] = 'ensurepip' if 'ensurepip' in c else 'pip_install' if 'pip' in c and 'install' in c else 'pip_check' if 'pip' in c and 'check' in c else 'other_subprocess'
            print('DIAG=' + json.dumps({'class': kind.__name__, 'frames': chain, 'details': details}, sort_keys=True), file=sys.stderr, flush=True)
    return trace
sys.settrace(trace)
runpy.run_path(cli, run_name='__main__')
'''
            diag = subprocess.run([sys.executable, "-B", "-c", probe, str(cli), "--managed-install",
                                   str(diagnostic_root), "a", str(self.root), manifest],
                                  capture_output=True, text=True, timeout=120, umask=0o002, env=env)
            rows = [line[5:] for line in diag.stderr.splitlines() if line.startswith("DIAG=") and len(line) <= 4096]
            return {"original": existence, "exit": diag.returncode, "trace": json.loads(rows[-1]) if rows else None}

        def command(*args, expected=0):
            # Reproduce a permissive inherited mask matching the CI failure:
            # the managed CLI must impose private creation permissions itself.
            proc = subprocess.run([sys.executable, "-B", str(cli), *map(str, args)],
                                  capture_output=True, text=True, timeout=120, umask=0o002,
                                  env={"PATH": os.environ["PATH"], "HOME": str(self.root)})
            if proc.returncode != expected and expected == 0 and args[0] == "--managed-install":
                self.fail(f"managed install exit {proc.returncode}; diagnostic={diagnose_install_failure(args[2])}")
            self.assertEqual(proc.returncode, expected, proc.stderr[-1000:])
            return json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(command("--managed-init", root)["result"], "MANAGED_STORE_CREATED")
        for name in installer._MANAGED_PROTECTED:
            sentinel = root / "protected" / name / "dummy"
            sentinel.write_bytes(("fixture-" + name).encode())
            sentinel.chmod(0o600)
        def add(name):
            return command("--managed-install", root, name, self.root, manifest)["inventory_sha256"]
        a, b = add("a"), add("b")
        for release_id in ("a", "b"):
            self.assertEqual(stat.S_IMODE((root / "releases" / release_id / "venv").stat().st_mode), 0o700)
        before = {name: installer.digest(root / "protected" / name / "dummy") for name in installer._MANAGED_PROTECTED}
        command("--managed-select", root, "active", "b")
        command("--managed-select", root, "rollback", "b")
        denied = command("--managed-remove", root, "b", b, "--confirm-remove", "b", expected=2)
        self.assertEqual(denied["result"], "MANAGED_BLOCKED_OR_INCOMPLETE")
        self.assertEqual(command("--managed-remove", root, "a", a, "--confirm-remove", "a"),
                         {"result": "MANAGED_ARTIFACT_REMOVED", "host_service_status": "NOT_VERIFIED",
                          "service_started": False, "state_deleted": False})
        self.assertFalse((root / "releases" / "a").exists())
        self.assertEqual(list((root / "quarantine").iterdir()), [])
        self.assertEqual(command("--verify-inventory", root / "releases" / "b", b)["result"], "INTEGRITY_MATCH_ONLY")
        new_a = add("a")
        self.assertNotEqual(a, new_a)
        self.assertEqual(command("--verify-inventory", root / "releases" / "a", new_a)["result"], "INTEGRITY_MATCH_ONLY")
        self.assertEqual(command("--verify-inventory", root / "releases" / "b", b)["result"], "INTEGRITY_MATCH_ONLY")
        self.assertEqual({name: installer.digest(root / "protected" / name / "dummy") for name in installer._MANAGED_PROTECTED}, before)
        self.assertEqual(self._managed_state(root)["selected"], {"active": "b", "rollback": "b"})
        self.assertIsNone(self._managed_state(root)["pending"])

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_protected_directory_replacement_detected_before_removal(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        protected = root / "protected" / "state"
        old = self.root / "saved-state"
        original = installer.verify_inventory
        def changed(path, expected):
            result = original(path, expected)
            protected.rename(old)
            protected.mkdir(mode=0o700)
            return result
        with patch.object(installer, "verify_inventory", side_effect=changed), \
                patch.object(installer, "_managed_rename_noreplace") as rename:
            with self.assertRaises((ValueError, OSError)):
                installer.managed_remove(root, "a", pin, "a")
            rename.assert_not_called()
        self.assertIsNone(self._managed_state(root)["pending"])
        self.assertEqual((old / "dummy").read_bytes(), b"fixture-state")
        self.assertTrue((root / "releases" / "a").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_partial_synthetic_removal_does_not_clear_pending(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        original_unlink = os.unlink
        def fail_second(name, *args, **kwargs):
            if name == "python" and kwargs.get("dir_fd") is not None:
                raise OSError("synthetic interruption after artifact removal")
            return original_unlink(name, *args, **kwargs)
        with patch.object(installer.os, "unlink", side_effect=fail_second):
            with self.assertRaises(OSError):
                installer.managed_remove(root, "a", pin, "a")
        quarantined = root / "quarantine" / "a" / "venv"
        self.assertFalse((quarantined / "artifact").exists())
        self.assertTrue((quarantined / "bin" / "python").is_symlink())
        self.assertIsNotNone(self._managed_state(root)["pending"])
        with self.assertRaisesRegex(ValueError, "MANAGED_REGISTRY_OR_PENDING"):
            installer.managed_remove(root, "a", pin, "a")
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_rename_unavailable_does_not_remove_release(self):
        root = self._managed_fixture()
        pin = self._managed_add(root, "a")
        with patch.object(installer, "_managed_rename_noreplace", side_effect=ValueError("MANAGED_RENAME_UNSUPPORTED")), \
                patch.object(installer, "_managed_remove_verified") as remove:
            with self.assertRaisesRegex(ValueError, "MANAGED_RENAME_UNSUPPORTED"):
                installer.managed_remove(root, "a", pin, "a")
            remove.assert_not_called()
        self.assertEqual(installer.verify_inventory(root / "releases" / "a", pin)["result"], "INTEGRITY_MATCH_ONLY")
        self.assertEqual(list((root / "quarantine").iterdir()), [])
        self.assertEqual(self._managed_state(root)["pending"], {"action": "REMOVE", "release": "a"})
        self._assert_protected(root)

    @unittest.skipUnless(sys.platform == "linux", "Linux local managed artifact store")
    def test_managed_registry_and_release_limits_are_fail_closed(self):
        root = self._managed_fixture()
        self.assertEqual(installer._MANAGED_RELEASES, 128)
        self.assertEqual(installer._MANAGED_LIMIT, 1048576)
        # Synthetic registry identities, not 128 installed releases: test schema bound only.
        with installer._managed_lease(root) as (_, fd, mount, dirs, state, _):
            identities = {name: installer._managed_identity(os.fstat(child)) for name, child in dirs.items()}
            state["releases"] = {f"r{i}": {"pin": "a" * 64, "root": [abs(os.fstat(fd).st_dev) + 1, i + 1]}
                                 for i in range(128)}
            installer._managed_validate(state, fd, mount, identities)
            state["releases"]["overflow"] = {"pin": "b" * 64, "root": [abs(os.fstat(fd).st_dev) + 1, 129]}
            with self.assertRaisesRegex(ValueError, "MANAGED_REGISTRY_OR_PENDING"):
                installer._managed_validate(state, fd, mount, identities)
        registry = root / installer._MANAGED_REGISTRY
        raw = registry.read_bytes()
        at_cap = raw + b" " * (installer._MANAGED_LIMIT - len(raw))
        registry.write_bytes(at_cap)
        with installer._release_root(root) as (fd, mount):
            self.assertEqual(installer._read_known(fd, installer._MANAGED_REGISTRY, installer._MANAGED_LIMIT, mount), at_cap)
        # Even the byte cap does not make noncanonical registry contents valid.
        with self.assertRaises(ValueError):
            installer.managed_select(root, "active", "none")
        registry.write_bytes(at_cap + b" ")
        with self.assertRaises(ValueError):
            installer.managed_select(root, "active", "none")
        self.assertEqual(registry.stat().st_size, installer._MANAGED_LIMIT + 1)
        self._assert_protected(root)
