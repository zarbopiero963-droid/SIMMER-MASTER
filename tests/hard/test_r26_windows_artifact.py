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
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$user = $identity.User.Value
$admin = 'S-1-5-32-544'
$actual = Get-Acl -LiteralPath $env:R26_FIXTURE_PRIVATE
$owner = $actual.GetOwner([System.Security.Principal.SecurityIdentifier]).Value
$rules = @($actual.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
# Windows token default owner may be built-in Administrators on an elevated
# runner. Never grant, modify, or accept any other principal here.
$legacy = $env:R26_FIXTURE_NATIVE_MKDIR_ACL -eq '0'
$allowed = @($rules | Where-Object {
    $_.AccessControlType -ne 'Allow' -or
    ($_.IdentityReference.Value -ne $user -and ($legacy -or $_.IdentityReference.Value -ne $admin))
}).Count -eq 0
$userFull = @($rules | Where-Object {
    $_.IdentityReference.Value -eq $user -and $_.AccessControlType -eq 'Allow' -and
    ($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::FullControl) -eq
        [System.Security.AccessControl.FileSystemRights]::FullControl
}).Count -ge 1
$inherited = @($rules | Where-Object { -not $_.IsInherited }).Count -eq 0
[ordered]@{
    owner_user = ($owner -eq $user)
    owner_admin_default = ($owner -eq $admin -and $identity.Owner.Value -eq $admin)
    rules_allowed = ($rules.Count -gt 0 -and $allowed)
    user_full_control = $userFull
    all_inherited = $inherited
    rule_count = $rules.Count
} | ConvertTo-Json -Compress
"""
DISTRIBUTION_CHECK = """
from importlib.metadata import distribution
from pathlib import Path
import sys
d = distribution('simmer-master')
assert d.version == '0.0.0'
assert Path(d.locate_file('')).resolve().is_relative_to(Path(sys.prefix).resolve())
assert d.read_text('METADATA') == 'Metadata-Version: 2.1\\nName: simmer-master\\nVersion: 0.0.0\\n'
assert d.read_text('WHEEL') == 'Wheel-Version: 1.0\\nGenerator: fixture\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n'
print('FIXTURE_DISTRIBUTION_MATCH')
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
        # Windows runner cold startup can exceed 30s. Still bounded; no retry.
        env = self.bin_env | {"R26_FIXTURE_PRIVATE": str(path)}
        run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                             env=env, cwd=self.private, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, "native fixture ACL precondition failed")
        self.assertEqual(run.stdout.strip(), marker)

    def assert_child_acl(self, path):
        # 0o700 is specially handled on Windows as of CPython 3.11.10 /
        # 3.12.4; older interpreters rely on the private parent's inherited ACL.
        native = sys.version_info >= (3, 13) or (
            sys.version_info[:2] == (3, 12) and sys.version_info.micro >= 4) or (
            sys.version_info[:2] == (3, 11) and sys.version_info.micro >= 10)
        env = self.bin_env | {"R26_FIXTURE_PRIVATE": str(path),
                              "R26_FIXTURE_NATIVE_MKDIR_ACL": "1" if native else "0"}
        run = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ACL_CHILD_CHECK],
                             env=env, cwd=self.private, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, "native fixture child ACL inspection failed")
        acl = json.loads(run.stdout)
        self.assertEqual(set(acl), {"owner_user", "owner_admin_default", "rules_allowed",
                                    "user_full_control", "all_inherited", "rule_count"})
        self.assertTrue(all(type(acl[k]) is bool for k in acl if k != "rule_count"))
        self.assertTrue(type(acl["rule_count"]) is int and acl["rule_count"] > 0)
        # Redacted booleans only: neither SID, account name, nor directory path.
        print("FIXTURE_CHILD_ACL", json.dumps(acl, sort_keys=True))
        self.assertTrue(acl["owner_user"] or acl["owner_admin_default"], acl)
        self.assertTrue(acl["rules_allowed"] and acl["user_full_control"], acl)
        if not native:
            self.assertTrue(acl["all_inherited"], acl)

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
        installed = self.invoke(python, "-I", "-c", DISTRIBUTION_CHECK)
        self.assertEqual(installed.returncode, 0, "fixture distribution not installed or metadata mismatch")
        self.assertEqual(installed.stdout.strip(), "FIXTURE_DISTRIBUTION_MATCH")
        if os.name == "nt":
            self.assert_child_acl(target)
            self.assert_child_acl(receipt)
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin, target)
        self.assertNotEqual(deny.returncode, 0)
        self.assertEqual(receipt.read_bytes(), original)
        wrong = self.private / "wrong manifest"
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, "0" * 64, wrong)
        self.assertNotEqual(deny.returncode, 0)
        self.assertFalse(wrong.exists())

    @unittest.skipUnless(os.name == "nt", "requires actual Windows junction and NTFS ACL")
    def test_windows_input_wheelhouse_junction_denied(self):
        # Verification only: the existing empty wheel is never installed.
        ordinary = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin)
        self.assertEqual(ordinary.returncode, 0)
        self.assertEqual(json.loads(ordinary.stdout), {"application_wheel": NAME,
                         "verified_wheels": 1, "installed": False})
        actual = self.private / "actual wheelhouse"
        wheels = self.bundle / "wheels"
        wheels.rename(actual)
        original = (actual / NAME).read_bytes()
        manifest = self.bundle / "manifest.json"
        original_manifest = manifest.read_bytes()
        seal_bundle = self.private / "seal junction bundle"
        seal_bundle.mkdir()
        seal_wheels = seal_bundle / "wheels"
        for link in (wheels, seal_wheels):
            run = subprocess.run([self.bin_env["COMSPEC"], "/d", "/c", "mklink", "/J",
                                  str(link), str(actual)], env=self.bin_env, cwd=self.private,
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, "native input junction creation failed")
            self.addCleanup(link.rmdir)  # unlink fixture only, not its target
            self.assertTrue(link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        deny = self.invoke(sys.executable, "-I", INSTALLER, self.bundle, self.pin)
        self.assertNotEqual(deny.returncode, 0)
        self.assertIn("Invalid wheelhouse directory", deny.stderr)
        self.assertEqual(deny.stdout, "")
        # Isolated Python deliberately excludes script directory from sys.path.
        # Add only trusted source path explicitly; no application import.
        seal_script = INSTALLER.with_name("seal.py")
        entry = ("import runpy,sys; from pathlib import Path; "
                 "script=Path(sys.argv[1]); sys.path.insert(0,str(script.parent)); "
                 "sys.argv=sys.argv[1:]; runpy.run_path(str(script),run_name='__main__')")
        plain_bundle = self.private / "seal ordinary bundle"
        (plain_bundle / "wheels").mkdir(parents=True)
        (plain_bundle / "wheels" / NAME).write_bytes(original)
        sealed = self.invoke(sys.executable, "-I", "-B", "-c", entry, seal_script, plain_bundle)
        self.assertEqual(sealed.returncode, 0)
        sealed_pin = hashlib.sha256((plain_bundle / "manifest.json").read_bytes()).hexdigest()
        self.assertEqual(sealed.stdout.strip(), sealed_pin)
        check = self.invoke(sys.executable, "-I", INSTALLER, plain_bundle, sealed_pin)
        self.assertEqual(check.returncode, 0)
        wrong = self.invoke(sys.executable, "-I", INSTALLER, plain_bundle, "0" * 64)
        self.assertNotEqual(wrong.returncode, 0)
        self.assertIn("Manifest SHA-256 mismatch", wrong.stderr)
        denied_seal = self.invoke(sys.executable, "-I", "-B", "-c", entry, seal_script, seal_bundle)
        self.assertNotEqual(denied_seal.returncode, 0)
        self.assertIn("Supply a regular wheelhouse directory", denied_seal.stderr)
        self.assertEqual(denied_seal.stdout, "")
        self.assertFalse((seal_bundle / "manifest.json").exists())
        self.assertEqual(manifest.read_bytes(), original_manifest)
        self.assertEqual((actual / NAME).read_bytes(), original)
        self.assertEqual({p.name for p in actual.iterdir()}, {NAME})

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
