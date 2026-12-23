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

    def test_failures_are_not_published(self):
        for code, expected in (
            ("pass", "OBSERVER_SUPERVISOR_INCOMPLETE"),
            ("print('not JSON',flush=True)", "CONFIG_PARSE"),
            ("print('x'*4097,flush=True)", "OBSERVER_SUPERVISOR_FRAME"),
            ("print('{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SAMPLE\",\"sample_index\":2}',flush=True)",
             "OBSERVER_SUPERVISOR_SAMPLE"),
            ("print('{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SUMMARY\",\"observation\":\"STOP_REQUIRED\"}',flush=True)",
             "OBSERVER_SUPERVISOR_STOP_REQUIRED"),
            ("print('{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SUMMARY\",\"observation\":\"OBSERVATION_COMPLETE\"}',flush=True)",
             "OBSERVATION_TRANSCRIPT_SIZE"),
            ("import os,time; os.write(1,b'{\"mode\":\"PRIVATE_RESOURCE_OBSERVATION_SUMMARY\",\"observation\":\"OBSERVATION_COMPLETE\"}\\n'); os.close(1); time.sleep(20)",
             "OBSERVER_SUPERVISOR_EXIT"),
        ):
            with self.subTest(expected=expected):
                self.child_fixture(code, expected)

    def test_low_counter_terminates_own_observer_before_completion(self):
        row = dict(mode="PRIVATE_RESOURCE_OBSERVATION_SAMPLE", sample_index=1,
                   reason=None, ram_available_bytes=0, disk_free_bytes=1024**3,
                   gap_upper_bound_ns=0, acquisition_window_ns=0)
        code = "import time; print(" + repr(json.dumps(row)) + ",flush=True); time.sleep(20)"
        self.child_fixture(code, "OBSERVER_SUPERVISOR_STOP_REQUIRED")

    def test_validation_precedes_child_creation(self):
        self.destination.mkdir(mode=0o700)
        with patch.object(sup.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(setup.SetupError, "DESTINATION_EXISTS"):
                sup.supervise_observer(self.root, self.destination, **self.policy)
            launch.assert_not_called()
        self.assertEqual(list(self.destination.iterdir()), [])
