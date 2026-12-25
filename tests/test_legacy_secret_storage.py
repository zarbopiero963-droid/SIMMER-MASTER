"""Offline fixtures for the legacy local secret file writer; no provider/SDK."""
import os
from pathlib import Path
import stat
import subprocess
import select
import time
import sys

import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "config" / "set-simmer-key.sh"


def invoke(home, value):
    env = {"PATH": str(Path(sys.executable).parent) + os.pathsep + os.defpath,
           "HOME": str(home), "LANG": "C.UTF-8"}
    return subprocess.run(
        ["bash", "-c", 'umask 000; exec bash "$1"', "fixture", str(SCRIPT)],
        input=value, capture_output=True, env=env, timeout=10,
    )


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def protected(home):
    home.mkdir(mode=0o700)
    directory = home / ".simmer"
    directory.mkdir(mode=0o700)
    return directory


@unittest.skipUnless(os.name == "posix", "POSIX secret helper")
class LegacySecretStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tmp_path = Path(self.temp.name)

    def test_terminal_input_is_not_echoed(self):
        import errno
        import pty

        home = self.tmp_path / "home"
        home.mkdir(mode=0o700)
        try:
            master, slave = pty.openpty()
        except OSError:
            self.skipTest("pseudo-terminal unavailable")
        env = {"PATH": str(Path(sys.executable).parent) + os.pathsep + os.defpath,
               "HOME": str(home), "LANG": "C.UTF-8"}
        process = subprocess.Popen(
            ["bash", str(SCRIPT)], stdin=slave, stdout=slave, stderr=slave,
            env=env, start_new_session=True,
        )
        os.close(slave)
        dummy = b"terminal-dummy-only"
        output = bytearray()
        sent = False
        deadline = time.monotonic() + 8
        try:
            while time.monotonic() < deadline:
                readable, _, _ = select.select([master], [], [], 0.1)
                if readable:
                    try:
                        chunk = os.read(master, 4096)
                    except OSError as exc:
                        if exc.errno == errno.EIO:
                            break
                        raise
                    if not chunk:
                        break
                    output.extend(chunk)
                    if not sent and b"Inserisci la tua chiave Simmer:" in output:
                        os.write(master, dummy + b"\n")
                        sent = True
                elif process.poll() is not None:
                    break
            self.assertTrue(sent)
            self.assertEqual(process.wait(timeout=2), 0)
            self.assertNotIn(dummy, output)
            self.assertEqual((home / ".simmer" / "secrets.env").read_bytes(),
                             b"SIMMER_API_KEY=terminal-dummy-only\nSIMMER_MCP_ALLOW_LIVE=false\n")
        finally:
            os.close(master)
            if process.poll() is None:
                process.kill()
                process.wait(timeout=2)

    def test_invalid_inputs(self):
        cases = [b"", b"\n", b"a\x00b\n", b"a\nb\n", b"a\rb\n",
                 b"a\x7fb\n", b"a" * 8193 + b"\n"]
        for index, value in enumerate(cases):
            with self.subTest(index=index):
                part = self.tmp_path / str(index)
                part.mkdir()
                self.check_invalid_input(part, value)

    def test_unsafe_paths(self):
        for variant in ["file_symlink", "file_hardlink", "file_mode",
                        "directory_symlink", "directory_mode", "home_symlink",
                        "home_mode", "file_directory"]:
            with self.subTest(variant=variant):
                part = self.tmp_path / variant
                part.mkdir()
                self.check_unsafe_path(part, variant)

    def test_private_creation_and_literal_input(self):
        tmp_path = self.tmp_path
        home = tmp_path / "home"
        home.mkdir(mode=0o700)
        marker = tmp_path / "must_not_exist"
        # Dummy input tests shell-literal handling; it is not an API credential.
        value = f"fixture-$(touch {marker})'\"\\\u00e0".encode()
        result = invoke(home, value + b"\n")
        assert result.returncode == 0
        assert value not in result.stdout + result.stderr
        directory = home / ".simmer"
        target = directory / "secrets.env"
        assert mode(directory) == 0o700
        assert mode(target) == 0o600
        assert sorted(p.name for p in directory.iterdir()) == ["secrets.env"]
        # Interpret only the generated dummy fixture file in a local shell.
        probe = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c",
             'set -eu; source "$1"; printf "%s\\n%s" "$SIMMER_API_KEY" "$SIMMER_MCP_ALLOW_LIVE"',
             "fixture", str(target)],
            capture_output=True, env={"PATH": os.defpath, "LANG": "C.UTF-8"}, timeout=10,
        )
        assert probe.returncode == 0
        assert probe.stdout == value + b"\nfalse"
        assert not marker.exists()


    def test_atomic_replacement_of_private_file(self):
        tmp_path = self.tmp_path
        home = tmp_path / "home"
        directory = protected(home)
        target = directory / "secrets.env"
        target.write_text("OLD_DUMMY\n")
        target.chmod(0o600)
        with target.open("rb") as old_inode:
            result = invoke(home, b"dummy-new\n")
            assert result.returncode == 0
            assert old_inode.read() == b"OLD_DUMMY\n"
        assert target.read_text() == "SIMMER_API_KEY=dummy-new\nSIMMER_MCP_ALLOW_LIVE=false\n"
        assert mode(target) == 0o600


    def check_invalid_input(self, tmp_path, value):
        home = tmp_path / "home"
        directory = protected(home)
        target = directory / "secrets.env"
        target.write_text("OLD_DUMMY")
        target.chmod(0o600)
        result = invoke(home, value)
        assert result.returncode != 0
        assert target.read_text() == "OLD_DUMMY"
        assert sorted(p.name for p in directory.iterdir()) == ["secrets.env"]


    def check_unsafe_path(self, tmp_path, variant):
        home = tmp_path / "home"
        directory = protected(home)
        target = directory / "secrets.env"
        external = tmp_path / "external"
        external.write_text("EXTERNAL_DUMMY")
        external.chmod(0o600)
        if variant == "file_symlink":
            target.symlink_to(external)
        elif variant == "file_hardlink":
            os.link(external, target)
        elif variant == "file_mode":
            target.write_text("OLD_DUMMY")
            target.chmod(0o644)
        elif variant == "directory_symlink":
            directory.rmdir()
            actual = tmp_path / "alternate"
            actual.mkdir(mode=0o700)
            directory.symlink_to(actual, target_is_directory=True)
        elif variant == "directory_mode":
            directory.chmod(0o755)
        elif variant == "home_symlink":
            alias = tmp_path / "alias"
            alias.symlink_to(home, target_is_directory=True)
            home = alias
        elif variant == "home_mode":
            home.chmod(0o777)
        else:
            target.mkdir(mode=0o700)
        result = invoke(home, b"dummy-ignored\n")
        assert result.returncode != 0
        assert b"dummy-ignored" not in result.stdout + result.stderr
        assert external.read_text() == "EXTERNAL_DUMMY"
        if variant == "file_mode":
            assert target.read_text() == "OLD_DUMMY"
            assert mode(target) == 0o644
        if variant == "directory_symlink":
            assert not list(actual.iterdir())

if __name__ == '__main__':
    unittest.main()
