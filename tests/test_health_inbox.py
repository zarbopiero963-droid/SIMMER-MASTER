"""Synthetic local-only service-health persistence tests."""

import json
import multiprocessing
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from simmer_master.ops import health_inbox as inbox

_KIND = "RESOURCE_BELOW_THRESHOLD"
_OTHER = "OBSERVATION_GAP"


def _concurrent_record(directory, gate, output):
    gate.wait()
    try:
        output.put(inbox.record(directory, _KIND)["incident_id"])
    except Exception:
        output.put("FAILED")


def _concurrent_mixed(directory, gate, output, action):
    gate.wait()
    try:
        if action == "record":
            result = inbox.record(directory, _OTHER)
        elif action == "ack":
            result = inbox.acknowledge(directory, 1)
        else:
            result = inbox.resolve(directory, 1)
        output.put(result["incident_id"])
    except Exception:
        output.put("FAILED")


def _crash_record(directory, after_replace):
    original = os.replace

    def interrupt(*args, **kwargs):
        if after_replace:
            original(*args, **kwargs)
        os._exit(73)

    with patch.object(inbox.os, "replace", interrupt):
        inbox.record(directory, _KIND)


@unittest.skipUnless(os.name == "posix", "private POSIX inbox")
class TestHealthInbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.state = self.directory / "health-inbox.json"

    def initialize(self):
        inbox.initialize(self.directory)

    def test_explicit_initialization_and_missing_state(self):
        with self.assertRaises(inbox.HealthInboxError):
            inbox.report(self.directory)
        self.initialize()
        self.assertEqual(inbox.report(self.directory), {"schema": 1, "records": []})
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.assertEqual(self.state.stat().st_nlink, 1)
        first = inbox.record(self.directory, _KIND)
        self.initialize()
        self.assertEqual(inbox.report(self.directory)["records"], [first])

    def test_episode_ack_resolution_and_reopen(self):
        self.initialize()
        first = inbox.record(self.directory, _KIND)
        self.assertEqual(inbox.record(self.directory, _KIND), first)
        other = inbox.record(self.directory, _OTHER)
        self.assertEqual((first["incident_id"], other["incident_id"]), (1, 2))
        ack = inbox.acknowledge(self.directory, 1)
        self.assertEqual(inbox.acknowledge(self.directory, 1), ack)
        self.assertTrue(ack["acknowledged"])
        self.assertFalse(ack["resolved"])
        self.assertEqual(inbox.record(self.directory, _KIND), ack)
        resolved = inbox.resolve(self.directory, 1)
        self.assertEqual(inbox.resolve(self.directory, 1), resolved)
        self.assertTrue(resolved["resolved"])
        third = inbox.record(self.directory, _KIND)
        self.assertEqual(third["incident_id"], 3)
        self.assertFalse(third["acknowledged"])
        self.assertFalse(third["resolved"])
        self.assertEqual(inbox.report(self.directory)["records"], [resolved, other, third])
        self.assertEqual(inbox.resolve(self.directory, 1), resolved)
        self.assertFalse(inbox.report(self.directory)["records"][-1]["resolved"])

    def test_invalid_inputs_are_not_reflected_or_persisted(self):
        self.initialize()
        before = self.state.read_bytes()
        for value in (None, {}, "token=synthetic-secret", 1, True):
            with self.subTest(value_type=type(value)):
                with self.assertRaisesRegex(inbox.HealthInboxError, "^HEALTH_INBOX_KIND$"):
                    inbox.record(self.directory, value)
        for value in (True, False, -1, 0, "1", 1, 100000):
            with self.subTest(value=value):
                with self.assertRaises(inbox.HealthInboxError):
                    inbox.acknowledge(self.directory, value)
        self.assertEqual(self.state.read_bytes(), before)

    def test_unknown_fields_duplicate_keys_invalid_json_and_invalid_state(self):
        self.initialize()
        valid = {"incident_id": 1, "kind": _KIND,
                 "acknowledged": False, "resolved": False}
        invalid = (
            b"{",
            b'{"schema":1,"schema":1,"records":[]}',
            b'{"schema":true,"records":[]}',
            b'{"schema":1,"records":[],"unexpected":1}',
            json.dumps({"schema": 1, "records": [valid | {"extra": True}]}).encode(),
            json.dumps({"schema": 1, "records": [valid | {"incident_id": True}]}).encode(),
            json.dumps({"schema": 1, "records": [valid | {"acknowledged": 0}]}).encode(),
            json.dumps({"schema": 1, "records": [valid | {"kind": "UNKNOWN"}]}).encode(),
            json.dumps({"schema": 1, "records": [valid, valid | {"incident_id": 2}]}).encode(),
            json.dumps({"schema": 1, "records": [valid, valid | {"incident_id": 2, "resolved": True}]}).encode(),
            b"x" * (inbox._MAX_BYTES + 1),
        )
        for raw in invalid:
            with self.subTest(size=len(raw)):
                self.state.write_bytes(raw)
                for call in (lambda: inbox.initialize(self.directory),
                             lambda: inbox.report(self.directory),
                             lambda: inbox.record(self.directory, _OTHER)):
                    with self.assertRaises(inbox.HealthInboxError):
                        call()
                self.assertEqual(self.state.read_bytes(), raw)

    def test_capacity_fails_closed_but_marks_work(self):
        self.initialize()
        with patch.object(inbox, "_MAX_INCIDENTS", 2):
            first = inbox.record(self.directory, _KIND)
            inbox.resolve(self.directory, first["incident_id"])
            second = inbox.record(self.directory, _KIND)
            before = self.state.read_bytes()
            self.assertEqual(inbox.record(self.directory, _KIND), second)
            with self.assertRaisesRegex(inbox.HealthInboxError, "^HEALTH_INBOX_CAPACITY$"):
                inbox.record(self.directory, _OTHER)
            self.assertEqual(self.state.read_bytes(), before)
            self.assertTrue(inbox.acknowledge(self.directory, second["incident_id"])["acknowledged"])
            self.assertEqual(len(inbox.report(self.directory)["records"]), 2)

    def test_real_capacity_boundary_with_valid_resolved_fixture(self):
        self.initialize()
        self.assertEqual(inbox._MAX_INCIDENTS, 512)
        resolved = [{"incident_id": i, "kind": _KIND,
                     "acknowledged": True, "resolved": True}
                    for i in range(1, 512)]
        self.state.write_text(json.dumps({"schema": 1, "records": resolved}),
                              encoding="utf-8")
        final = inbox.record(self.directory, _KIND)
        self.assertEqual(final["incident_id"], 512)
        before = self.state.read_bytes()
        self.assertEqual(inbox.record(self.directory, _KIND), final)
        with self.assertRaisesRegex(inbox.HealthInboxError, "^HEALTH_INBOX_CAPACITY$"):
            inbox.record(self.directory, _OTHER)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertTrue(inbox.acknowledge(self.directory, 512)["acknowledged"])
        self.assertEqual(len(inbox.report(self.directory)["records"]), 512)

    def test_real_byte_bound_accepts_valid_json_and_denies_oversize(self):
        self.initialize()
        self.assertEqual(inbox._MAX_BYTES, 131072)
        raw = self.state.read_bytes()
        at_cap = raw + b" " * (131072 - len(raw))
        self.state.write_bytes(at_cap)
        self.assertEqual(inbox.report(self.directory), {"schema": 1, "records": []})
        self.state.write_bytes(at_cap + b" ")
        with self.assertRaises(inbox.HealthInboxError):
            inbox.report(self.directory)
        with self.assertRaises(inbox.HealthInboxError):
            inbox.record(self.directory, _KIND)
        self.assertEqual(self.state.read_bytes(), at_cap + b" ")

    def test_directory_permissions_and_symlinks(self):
        child = self.directory / "private"
        child.mkdir(mode=0o700)
        alias = self.directory / "symlink"
        alias.symlink_to(child, target_is_directory=True)
        for path in (alias, alias / "missing", "relative/path"):
            with self.assertRaises(inbox.HealthInboxError):
                inbox.initialize(path)
        child.chmod(0o755)
        with self.assertRaises(inbox.HealthInboxError):
            inbox.initialize(child)
        self.assertFalse((child / "health-inbox.json").exists())

    def test_state_symlink_hardlink_mode_and_fifo(self):
        target = self.directory / "target"
        target.write_bytes(b"untouched")
        target.chmod(0o600)
        for operation in (lambda: self.state.symlink_to(target),
                          lambda: self.state.hardlink_to(target),
                          lambda: os.mkfifo(self.state, mode=0o600)):
            operation()
            with self.assertRaises(inbox.HealthInboxError):
                inbox.initialize(self.directory)
            with self.assertRaises(inbox.HealthInboxError):
                inbox.record(self.directory, _KIND)
            self.state.unlink()
            self.assertEqual(target.read_bytes(), b"untouched")
        self.initialize()
        self.state.chmod(0o644)
        with self.assertRaises(inbox.HealthInboxError):
            inbox.report(self.directory)

    def test_valid_state_hardlink_rejected_before_use(self):
        self.initialize()
        original = inbox.record(self.directory, _KIND)
        before = self.state.read_bytes()
        alias = self.directory / "retained-copy"
        alias.hardlink_to(self.state)
        for call in (lambda: inbox.initialize(self.directory),
                     lambda: inbox.report(self.directory),
                     lambda: inbox.record(self.directory, _OTHER),
                     lambda: inbox.acknowledge(self.directory, original["incident_id"])):
            with self.assertRaises(inbox.HealthInboxError):
                call()
        self.assertEqual(self.state.read_bytes(), before)
        self.assertEqual(alias.read_bytes(), before)
        self.assertEqual(self.state.stat().st_nlink, 2)

    def test_stage_symlink_and_hardlink_block_mutation(self):
        self.initialize()
        target = self.directory / "target"
        target.write_bytes(b"untouched")
        target.chmod(0o600)
        stage = self.directory / ".health-inbox-stage"
        before = self.state.read_bytes()
        for operation in (lambda: stage.symlink_to(target),
                          lambda: stage.hardlink_to(target)):
            operation()
            with self.assertRaises(inbox.HealthInboxError):
                inbox.record(self.directory, _KIND)
            self.assertEqual(self.state.read_bytes(), before)
            self.assertEqual(target.read_bytes(), b"untouched")
            stage.unlink()

    def test_concurrent_processes_serialize_and_deduplicate(self):
        self.initialize()
        context = multiprocessing.get_context("fork")
        gate, output = context.Event(), context.Queue()
        children = [context.Process(target=_concurrent_record,
                                    args=(self.directory, gate, output))
                    for _ in range(8)]
        try:
            for child in children:
                child.start()
            gate.set()
            observed = [output.get(timeout=10) for _ in children]
            self.assertEqual(observed, [1] * len(children))
            for child in children:
                child.join(10)
                self.assertEqual(child.exitcode, 0)
            self.assertEqual(len(inbox.report(self.directory)["records"]), 1)
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join()
            output.close()
            output.join_thread()

    def test_concurrent_distinct_record_and_marks_no_lost_updates(self):
        self.initialize()
        inbox.record(self.directory, _KIND)
        context = multiprocessing.get_context("fork")
        gate, output = context.Event(), context.Queue()
        actions = ["record", "ack", "resolve"] * 2
        children = [context.Process(target=_concurrent_mixed,
                                    args=(self.directory, gate, output, action))
                    for action in actions]
        try:
            for child in children:
                child.start()
            gate.set()
            observed = sorted(output.get(timeout=10) for _ in children)
            self.assertEqual(observed, [1, 1, 1, 1, 2, 2])
            for child in children:
                child.join(10)
                self.assertEqual(child.exitcode, 0)
            rows = inbox.report(self.directory)["records"]
            self.assertEqual(len(rows), 2)
            self.assertTrue(rows[0]["acknowledged"])
            self.assertTrue(rows[0]["resolved"])
            self.assertEqual(rows[1]["kind"], _OTHER)
            self.assertFalse(rows[1]["acknowledged"])
            self.assertFalse(rows[1]["resolved"])
        finally:
            for child in children:
                if child.is_alive():
                    child.terminate()
                    child.join()
            output.close()
            output.join_thread()

    def test_crash_before_replace_keeps_old_state_and_retry(self):
        self.initialize()
        context = multiprocessing.get_context("fork")
        child = context.Process(target=_crash_record, args=(self.directory, False))
        child.start()
        child.join(10)
        self.assertEqual(child.exitcode, 73)
        self.assertEqual(inbox.report(self.directory)["records"], [])
        self.assertTrue((self.directory / ".health-inbox-stage").is_file())
        self.assertEqual(inbox.record(self.directory, _KIND)["incident_id"], 1)
        self.assertFalse((self.directory / ".health-inbox-stage").exists())
        self.assertEqual(len(inbox.report(self.directory)["records"]), 1)

    def test_existing_operations_reconfirm_after_uncertain_directory_sync(self):
        real_fsync = os.fsync
        for action in ("initialize", "record", "acknowledge", "resolve"):
            with self.subTest(action=action):
                directory = self.directory / action
                directory.mkdir(mode=0o700)
                state = directory / "health-inbox.json"
                if action != "initialize":
                    inbox.initialize(directory)
                if action in ("acknowledge", "resolve"):
                    inbox.record(directory, _KIND)
                call = {"initialize": lambda: inbox.initialize(directory),
                        "record": lambda: inbox.record(directory, _KIND),
                        "acknowledge": lambda: inbox.acknowledge(directory, 1),
                        "resolve": lambda: inbox.resolve(directory, 1)}[action]
                def fail_directory(fd):
                    if stat.S_ISDIR(os.fstat(fd).st_mode):
                        raise OSError("synthetic directory sync failure")
                    real_fsync(fd)
                with patch.object(inbox.os, "fsync", side_effect=fail_directory):
                    with self.assertRaisesRegex(inbox.HealthInboxError, "^HEALTH_INBOX_IO$"):
                        call()
                    before = state.read_bytes()
                    visible = inbox.report(directory)
                    with patch.object(inbox.os, "replace", side_effect=AssertionError("NO_REWRITE")):
                        with self.assertRaisesRegex(inbox.HealthInboxError, "^HEALTH_INBOX_IO$"):
                            call()
                if action == "initialize":
                    self.assertEqual(visible["records"], [])
                else:
                    self.assertEqual(len(visible["records"]), 1)
                    self.assertEqual(visible["records"][0]["incident_id"], 1)
                    self.assertEqual(visible["records"][0]["acknowledged"], action == "acknowledge")
                    self.assertEqual(visible["records"][0]["resolved"], action == "resolve")
                directory_syncs = []
                def track(fd):
                    directory_syncs.append(stat.S_ISDIR(os.fstat(fd).st_mode))
                    real_fsync(fd)
                with patch.object(inbox.os, "fsync", side_effect=track), \
                        patch.object(inbox.os, "replace", side_effect=AssertionError("NO_REWRITE")):
                    result = call()
                self.assertEqual(directory_syncs, [False, True])
                self.assertEqual(result, None if action == "initialize" else visible["records"][0])
                self.assertEqual(state.read_bytes(), before)
                self.assertEqual(inbox.report(directory), visible)

    def test_crash_after_replace_retry_does_not_duplicate(self):
        self.initialize()
        context = multiprocessing.get_context("fork")
        child = context.Process(target=_crash_record, args=(self.directory, True))
        child.start()
        child.join(10)
        self.assertEqual(child.exitcode, 73)
        first = inbox.report(self.directory)["records"]
        self.assertEqual(len(first), 1)
        self.assertEqual(inbox.record(self.directory, _KIND), first[0])
        self.assertEqual(inbox.report(self.directory)["records"], first)


if __name__ == "__main__":
    unittest.main()
