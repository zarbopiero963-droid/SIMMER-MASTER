"""Protected credential loader: format, permissions, symlinks, redaction, child env."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.credentials import (CredentialError, SimmerCredentials, credentials_path,
                                       load_credentials, DEFAULT_PATH, ENV_PATH)

KEY = "fixture-key_0123456789"
AGENT = "0000aaaa-1111-4222-8333-444455556666"
GOOD = "Simmer key: %s\nAgent ID: %s\n" % (KEY, AGENT)


class CredentialLoaderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name) / "private"
        self.dir.mkdir(mode=0o700)
        os.chmod(self.dir, 0o700)
        self.path = self.dir / "simmer_credenziali.txt"

    def write(self, text, mode=0o600):
        self.path.write_bytes(text.encode() if isinstance(text, str) else text)
        os.chmod(self.path, mode)
        return self.path

    def refused(self, code, path=None):
        with self.assertRaises(CredentialError) as ctx:
            load_credentials(path or self.path)
        self.assertEqual(ctx.exception.code, code)
        self.assertNotIn(KEY, str(ctx.exception))
        return ctx.exception

    def test_valid_file_loads(self):
        creds = load_credentials(self.write(GOOD))
        self.assertEqual((creds.api_key, creds.agent_id), (KEY, AGENT))
        self.assertEqual(set(creds.secrets()), {KEY, AGENT})

    def test_blank_lines_and_quotes_are_accepted(self):
        creds = load_credentials(self.write('\nSimmer key: "%s"\n\nAgent ID: \'%s\'\n' % (KEY, AGENT)))
        self.assertEqual((creds.api_key, creds.agent_id), (KEY, AGENT))

    def test_missing_file(self):
        self.refused("CREDENTIALS_MISSING")

    def test_format_errors(self):
        for text in ("Simmer key: %s\n" % KEY,                                   # agent id missing
                     GOOD + "Simmer key: other\n",                                # duplicate label
                     GOOD + "Extra: value\n",                                     # unknown label
                     "Simmer key %s\nAgent ID: %s\n" % (KEY, AGENT),              # no separator
                     "Simmer key: bad key!\nAgent ID: %s\n" % AGENT,              # forbidden characters
                     "Simmer key: \nAgent ID: %s\n" % AGENT,                      # empty value
                     "export SIMMER_API_KEY=%s\n" % KEY,                          # shell syntax
                     b"Simmer key: \xff\xfe\nAgent ID: x\n"):                     # not UTF-8
            with self.subTest(text=text[:20]):
                self.write(text)
                self.refused("CREDENTIALS_FORMAT")

    def test_permissions_are_enforced(self):
        for mode in (0o640, 0o604, 0o660, 0o700 | 0o044):
            with self.subTest(mode=oct(mode)):
                self.write(GOOD, mode)
                self.refused("CREDENTIALS_UNSAFE")

    def test_parent_directory_must_be_private(self):
        self.write(GOOD)
        os.chmod(self.dir, 0o750)
        self.addCleanup(os.chmod, self.dir, 0o700)
        self.refused("CREDENTIALS_UNSAFE")

    def test_symlink_is_refused(self):
        target = self.write(GOOD)
        link = self.dir / "link.txt"
        link.symlink_to(target)
        self.refused("CREDENTIALS_UNREADABLE", link)

    def test_directory_and_oversized_file_are_refused(self):
        sub = self.dir / "sub"
        sub.mkdir(mode=0o700)
        with self.assertRaises(CredentialError) as ctx:
            load_credentials(sub)
        self.assertIn(ctx.exception.code, ("CREDENTIALS_UNSAFE", "CREDENTIALS_UNREADABLE"))
        self.write(GOOD + "\n" * 5000)
        self.refused("CREDENTIALS_UNSAFE")

    def test_parent_directory_symlink_is_refused(self):
        self.write(GOOD)
        alias = self.dir.parent / "alias"
        alias.symlink_to(self.dir, target_is_directory=True)
        self.refused("CREDENTIALS_UNSAFE", alias / self.path.name)

    def test_repr_and_str_never_show_values(self):
        creds = SimmerCredentials(KEY, AGENT)
        for text in (repr(creds), str(creds), "%s" % creds, "{}".format(creds)):
            self.assertNotIn(KEY, text)
            self.assertNotIn(AGENT, text)

    def test_child_env_is_minimal(self):
        os.environ["CERT_PARENT_ONLY"] = "leak"
        self.addCleanup(os.environ.pop, "CERT_PARENT_ONLY", None)
        env = SimmerCredentials(KEY, AGENT).child_env(path="/usr/bin", home="/h", extra={"NODE_ENV": "production"})
        self.assertEqual(env, {"PATH": "/usr/bin", "HOME": "/h", "NODE_ENV": "production",
                               "SIMMER_API_KEY": KEY, "SIMMER_AGENT_ID": AGENT})

    def test_path_comes_from_env_or_default(self):
        self.assertEqual(credentials_path({}), DEFAULT_PATH)
        self.assertEqual(credentials_path({ENV_PATH: str(self.path)}), self.path)


if __name__ == "__main__":
    unittest.main()
