import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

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
