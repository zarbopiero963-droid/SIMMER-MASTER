"""Native Windows artifact-only qualification using an empty wheel, no application."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile


INSTALLER = Path(__file__).resolve().parents[2] / "ops/portable/install.py"
NAME = "simmer_master-0.0.0-py3-none-any.whl"
DIST = "simmer_master-0.0.0.dist-info/"
# A test fixture only: never install an actual application or import it.
ACL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$path = $env:R26_FIXTURE_PRIVATE
$acl = [System.Security.AccessControl.DirectorySecurity]::new()
$acl.SetOwner($sid)
$acl.SetAccessRuleProtection($true, $false)
$rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
    $sid, [System.Security.AccessControl.FileSystemRights]::FullControl,
    [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit',
    [System.Security.AccessControl.PropagationFlags]::None,
    [System.Security.AccessControl.AccessControlType]::Allow)
$acl.AddAccessRule($rule)
Set-Acl -LiteralPath $path -AclObject $acl
$actual = Get-Acl -LiteralPath $path
$rules = @($actual.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
if (-not $actual.AreAccessRulesProtected -or $actual.GetOwner([System.Security.Principal.SecurityIdentifier]) -ne $sid -or
    $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $sid -or
    $rules[0].IsInherited -or $rules[0].AccessControlType -ne 'Allow' -or
    $rules[0].FileSystemRights -ne 'FullControl' -or
    $rules[0].InheritanceFlags -ne 'ContainerInherit, ObjectInherit') {
    throw 'FIXTURE_ACL_NOT_PRIVATE'
}
Write-Output 'FIXTURE_ACL_PRIVATE'
"""
ACL_CHILD_CHECK = r"""
$ErrorActionPreference = 'Stop'
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$actual = Get-Acl -LiteralPath $env:R26_FIXTURE_PRIVATE
$rules = @($actual.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
if ($actual.GetOwner([System.Security.Principal.SecurityIdentifier]) -ne $sid -or
    $rules.Count -lt 1 -or @($rules | Where-Object {
        $_.IdentityReference -ne $sid -or $_.AccessControlType -ne 'Allow'
    }).Count -ne 0) { throw 'FIXTURE_CHILD_ACL_NOT_PRIVATE' }
Write-Output 'FIXTURE_CHILD_ACL_PRIVATE'
"""


def fixture_bundle(root):
    wheels = root / "wheels"
    wheels.mkdir(parents=True)
    wheel = wheels / NAME
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(DIST + "METADATA", "Metadata-Version: 2.1\nName: simmer-master\nVersion: 0.0.0\n")
        archive.writestr(DIST + "WHEEL", "Wheel-Version: 1.0\nGenerator: fixture\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        archive.writestr(DIST + "RECORD", "")
    raw = json.dumps({"schema": 1, "wheels": {NAME: hashlib.sha256(wheel.read_bytes()).hexdigest()}},
                     sort_keys=True).encode()
    (root / "manifest.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class ArtifactOnlyFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="r26 artifact only ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).absolute()
        self.private = self.root / "private"
        self.private.mkdir(mode=0o700)
        self.bin_env = {key: os.environ[key] for key in
                        ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC") if key in os.environ}
        self.bin_env.update(HOME=str(self.private), USERPROFILE=str(self.private),
                            TEMP=str(self.private), TMP=str(self.private), PIP_CONFIG_FILE=os.devnull)
        if os.name == "nt":
            self.assert_acl(self.private, ACL_SCRIPT, "FIXTURE_ACL_PRIVATE")
        self.bundle = self.private / "bundle"
        self.pin = fixture_bundle(self.bundle)

    def invoke(self, exe, *args):
        return subprocess.run([str(exe), *map(str, args)], env=self.bin_env, cwd=self.private,
                              capture_output=True, text=True, timeout=120)

    def assert_acl(self, path, command, marker):
        env = self.bin_env | {"R26_FIXTURE_PRIVATE": str(path)}
        run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                             env=env, cwd=self.private, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, "native fixture ACL precondition failed")
        self.assertEqual(run.stdout.strip(), marker)

    def test_real_empty_wheel_install_receipt_and_existing_target(self):
        # Linux also exercises the fixture generator, not the Windows ACL checks.
        target = self.private / "new release"
        report = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin, target)
        self.assertEqual(report.returncode, 0, "artifact-only installer failed")
        receipt = target / "offline-install.json"
        original = receipt.read_bytes()
        self.assertEqual(json.loads(original), {"manifest_sha256": self.pin,
                         "application_wheel": NAME, "network": "NO_INDEX", "service_started": False})
        self.assertFalse((target / ".verified_wheels").exists())
        python = target / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.assertEqual(self.invoke(python, "-I", "-m", "pip", "--disable-pip-version-check", "check").returncode, 0)
        if os.name == "nt":
            self.assert_acl(target, ACL_CHILD_CHECK, "FIXTURE_CHILD_ACL_PRIVATE")
            self.assert_acl(receipt, ACL_CHILD_CHECK, "FIXTURE_CHILD_ACL_PRIVATE")
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin, target)
        self.assertNotEqual(deny.returncode, 0)
        self.assertEqual(receipt.read_bytes(), original)
        wrong = self.private / "wrong manifest"
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, "0" * 64, wrong)
        self.assertNotEqual(deny.returncode, 0)
        self.assertFalse(wrong.exists())

    @unittest.skipUnless(os.name == "nt", "requires actual Windows junction and NTFS ACL")
    def test_windows_junction_ancestor_and_linux_inventory_denied(self):
        actual = self.private / "actual"
        actual.mkdir()
        sentinel = actual / "fixture.txt"
        sentinel.write_bytes(b"fixture unchanged")
        junction = self.private / "junction"
        # mklink is a cmd.exe built-in. All paths are under the private fixture.
        run = subprocess.run([self.bin_env["COMSPEC"], "/d", "/c", "mklink", "/J", str(junction), str(actual)],
                             env=self.bin_env, cwd=self.private, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, "native junction creation failed")
        try:
            self.assertTrue(junction.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin, junction / "release")
            self.assertNotEqual(deny.returncode, 0)
            self.assertIn("Unsafe release parent path", deny.stderr)
            self.assertEqual(sentinel.read_bytes(), b"fixture unchanged")
            self.assertFalse((actual / "release").exists())
        finally:
            junction.rmdir()  # remove the test junction only; never its target.
        inventory = self.private / "inventory release"
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin, inventory, "--record-inventory")
        self.assertNotEqual(deny.returncode, 0)
        self.assertIn("Release inventory requires Linux descriptor guards", deny.stderr)
        self.assertFalse(inventory.exists())


if __name__ == "__main__":
    unittest.main()
