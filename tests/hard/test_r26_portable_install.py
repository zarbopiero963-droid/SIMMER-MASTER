import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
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
