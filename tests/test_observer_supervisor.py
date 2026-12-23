"""Offline child-supervision tests: no external service or provider."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.ops import observer_supervisor as sup, product_ops as ops, product_setup as setup


class ObserverSupervisorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.root.chmod(0o700)
        self.policy = dict(duration_seconds=2, interval_seconds=1, max_gap_seconds=3,
                           min_ram_mib=1, min_disk_mib=1)
        self.destination = self.root / "capture"

    def test_actual_owned_observer_private_capture_and_recheck(self):
        result = sup.supervise_observer(self.root, self.destination, **self.policy)
        raw = (self.destination / ops._OBSERVATION_FILE).read_bytes()
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.destination / ops._OBSERVATION_FILE).stat().st_mode & 0o777, 0o600)
        self.assertEqual(result["transcript_sha256"], hashlib.sha256(raw).hexdigest())
        rechecked = ops.verify_resource_transcript(self.destination,
            expected_sha256=result["transcript_sha256"], **self.policy)
        self.assertEqual(rechecked["samples"], result["samples"])
        self.assertEqual(result["observer_supervision"], "COMPLETE")
        self.assertEqual(result["transcript"], "OWN_CAPTURE_INTERNAL_CONSISTENCY")
        self.assertFalse(result["automatic_workload_stop"])
        self.assertEqual(result["h24"], "NOT_RUN")

    def child_fixture(self, code, expected, **changes):
        policy = self.policy | changes
        real = subprocess.Popen
        spawned = []
        def launch(*args, **kwargs):
            proc = real(*args, **kwargs)
            spawned.append(proc)
            return proc
        with patch.object(sup, "_argv", return_value=[sys.executable, "-I", "-c", code]), \
                patch.object(sup.subprocess, "Popen", side_effect=launch):
            with self.assertRaisesRegex(setup.SetupError, expected):
                sup.supervise_observer(self.root, self.destination, **policy)
        self.assertEqual(len(spawned), 1)
        self.assertIsNotNone(spawned[0].poll(), "owned observer was not reaped")
        self.assertFalse(self.destination.exists())

    def test_silence_timeout_and_partial_frame_do_not_reset(self):
        for code in ("import time; time.sleep(20)",
                     "import os,time; os.write(1,b'{'); time.sleep(20)"):
            with self.subTest(code=code):
                self.child_fixture(code, "OBSERVER_SUPERVISOR_TIMEOUT", max_gap_seconds=2)

    def synthetic_rows(self):
        now = [0]
        rows = []
        def sleep(seconds):
            now[0] += int(seconds*10**9)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops.time, "sleep", side_effect=sleep), \
                patch.object(ops, "_sample_resources", return_value=(1024**3, 1024**3)):
            summary = ops.observe_resources(self.root, emit=rows.append, **self.policy)
        return rows + [summary]

    def child_lines(self, rows, *, delay=False, ending=""):
        parts = ["import os,time"]
        for index, row in enumerate(rows):
            if delay and index in (1, 2):
                parts.append("time.sleep(1.05)")
            parts.append("print(" + repr(json.dumps(row)) + ",flush=True)")
        if ending:
            parts.append(ending)
        return ";".join(parts)

    def test_failures_are_not_published(self):
        valid = self.synthetic_rows()
        wrong_index = valid[0] | {"sample_index": 2}
        for code, expected in (
            ("pass", "OBSERVER_SUPERVISOR_INCOMPLETE"),
            ("print('not JSON',flush=True)", "CONFIG_PARSE"),
            ("print('x'*4097,flush=True)", "OBSERVER_SUPERVISOR_FRAME"),
            (self.child_lines([wrong_index]), "OBSERVATION_TRANSCRIPT_SAMPLE"),
            ("print('{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SUMMARY\",\"observation\":\"STOP_REQUIRED\"}',flush=True)",
             "OBSERVER_SUPERVISOR_STOP_REQUIRED"),
            ("print('{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SUMMARY\",\"observation\":\"OBSERVATION_COMPLETE\"}',flush=True)",
             "OBSERVATION_TRANSCRIPT_INCOMPLETE"),
            (self.child_lines(valid, delay=True, ending="os.close(1); time.sleep(20)"),
             "OBSERVER_SUPERVISOR_EXIT"),
        ):
            with self.subTest(expected=expected):
                self.child_fixture(code, expected)

    def test_low_counter_terminates_own_observer_before_completion(self):
        row = self.synthetic_rows()[0] | {"ram_available_bytes": 0}
        self.child_fixture(self.child_lines([row], ending="time.sleep(20)"),
                           "OBSERVER_SUPERVISOR_STOP_REQUIRED")

    def test_premature_valid_transcript_never_published(self):
        rows = self.synthetic_rows()
        # The offline transcript is valid but it was emitted without waiting the
        # required real duration. A complete internally consistent transcript
        # can never substitute for the independent parent's clock.
        raw = b"".join(json.dumps(row).encode()+b"\n" for row in rows)
        self.assertEqual(ops._verify_observation_bytes(raw, **self.policy)["samples"], 3)
        self.child_fixture(self.child_lines(rows), "OBSERVER_SUPERVISOR_PREMATURE")
        self.child_fixture(self.child_lines(rows, ending="time.sleep(3)"),
                           "OBSERVER_SUPERVISOR_PREMATURE")

    def test_semantically_invalid_frames_never_renew_receipt_deadline(self):
        valid = self.synthetic_rows()[0]
        for row, expected in (
            ({k:v for k,v in valid.items() if k != "unix_time_ns"},
             "OBSERVATION_TRANSCRIPT_INTEGER"),
            (valid | {"extra": "not permitted"}, "OBSERVATION_TRANSCRIPT_SAMPLE"),
            (valid | {"guaranteed_span_ns": 1}, "OBSERVATION_TRANSCRIPT_SAMPLE"),
            (valid | {"thresholds": {}}, "OBSERVATION_TRANSCRIPT_SAMPLE"),
            (valid | {"operational_certification":"PASS"}, "OBSERVATION_TRANSCRIPT_SAMPLE"),
        ):
            with self.subTest(expected=expected):
                self.child_fixture(self.child_lines([row], ending="time.sleep(20)"), expected)

    def test_validation_precedes_child_creation(self):
        self.destination.mkdir(mode=0o700)
        with patch.object(sup.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
                sup.supervise_observer(self.root, self.destination, **self.policy)
            launch.assert_not_called()
        self.assertEqual(list(self.destination.iterdir()), [])
