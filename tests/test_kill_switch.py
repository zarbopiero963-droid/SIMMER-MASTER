"""The common stop of automated orders: anything but a valid private RUNNING file is a halt."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simmer_master.execution.kill_switch import AutomationKillSwitch, main as kill_switch_main


class KillSwitchUnitTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "k" / "switch.json"
        self.switch = AutomationKillSwitch(self.path)

    def write(self, data, mode=0o600):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(data)
        os.chmod(self.path, mode)

    def test_states(self):
        self.assertEqual(self.switch.state(), "HALTED_UNINITIALIZED")
        self.assertTrue(self.switch.halted())
        self.assertEqual(self.switch.set(True), "HALTED")
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertTrue(self.switch.halted())
        self.assertEqual(self.switch.set(False), "RUNNING")
        self.assertFalse(self.switch.halted())
        with self.assertRaises(ValueError):
            self.switch.set("yes")

    def test_untrusted_or_malformed_files_are_halted(self):
        valid = b'{"schema_version":"1","automation_halted":false}'
        cases = {
            "group_readable": (valid, 0o640),
            "world_readable": (valid, 0o604),
            "bad_json": (b"{", 0o600),
            "extra_field": (b'{"schema_version":"1","automation_halted":false,"x":1}', 0o600),
            "missing_field": (b'{"schema_version":"1"}', 0o600),
            "string_bool": (b'{"schema_version":"1","automation_halted":"false"}', 0o600),
            "int_bool": (b'{"schema_version":"1","automation_halted":0}', 0o600),
            "version": (b'{"schema_version":"2","automation_halted":false}', 0o600),
            "array": (b"[]", 0o600),
            "oversize": (b" " * 300 + valid, 0o600),
        }
        for name, (data, mode) in cases.items():
            with self.subTest(name):
                self.write(data, mode)
                self.assertEqual(self.switch.state(), "HALTED_INVALID")
        self.write(valid)
        self.assertEqual(self.switch.state(), "RUNNING")

    def test_symlink_and_directory_are_halted(self):
        target = self.path.parent / "target.json"
        self.path.parent.mkdir(parents=True)
        target.write_bytes(b'{"schema_version":"1","automation_halted":false}')
        os.chmod(target, 0o600)
        self.path.symlink_to(target)
        self.assertEqual(self.switch.state(), "HALTED_INVALID")
        self.path.unlink()
        self.path.mkdir()
        self.assertEqual(self.switch.state(), "HALTED_INVALID")
        # A path through something that is not a directory cannot be opened at all.
        self.assertEqual(AutomationKillSwitch(target / "switch.json").state(), "HALTED_INVALID")

    def test_cli(self):
        with patch("builtins.print") as printed:
            kill_switch_main([str(self.path), "--halt"])
            kill_switch_main([str(self.path), "--status"])
            kill_switch_main([str(self.path), "--resume"])
        self.assertEqual([json.loads(call.args[0])["sim_automation_kill_switch"]
                          for call in printed.call_args_list], ["HALTED", "HALTED", "RUNNING"])


if __name__ == "__main__":
    unittest.main()
