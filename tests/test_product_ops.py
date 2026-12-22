"""Offline PRODUCT-OPS tranche tests. Only synthetic local setup material."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.ops import product_ops as ops, product_setup as setup


class PrivateOpsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / "config"
        self.config.mkdir(mode=0o700)
        self.backup = self.root / "backup"
        self.restored = self.root / "restored"
        self.write_config(setup.CATALOG)
        # These are genuine forbidden file types in the controlled fixture:
        # a read of one would either violate the spy or fail the schema guard.
        (self.config / setup.SECRET_FILE).symlink_to(self.root / "missing")
        for module, name in [(setup, 'load_read_env'), (setup, '_assemble'), (setup, '_port_status'),
                             (setup.toronto_http, 'application'), (setup.toronto_account_http, 'application'),
                             (socket, 'socket'), (subprocess, 'Popen')]:
            capture = patch.object(module, name, side_effect=AssertionError("PROHIBITED_OPERATION"))
            mock = capture.start()
            self.addCleanup(capture.stop)
            self.addCleanup(mock.assert_not_called)

    def write_config(self, profile, **changes):
        values = {"schema": 1, "profile": profile, "port": 18761,
                  "resource": "https://private.example.test" + ("/mcp/account" if profile == setup.ACCOUNT else "/mcp"),
                  "issuer": "https://auth.example.test/realms/private",
                  "introspection_url": "https://auth.example.test/realms/private/introspect",
                  "introspection_client_id": "fixture-private-client", "subject": "fixture-private-owner",
                  "discovery": profile == setup.CATALOG,
                  "read_env_path": str(self.root / "not-read" / "read.env") if profile == setup.ACCOUNT else None,
                  "artifact_sha256": "a" * 64} | changes
        self.source = self.config / setup.CONFIG_FILE
        self.source.write_text(json.dumps(values))
        self.source.chmod(0o600)
        return values

    def redact(self, report):
        for private in (str(self.root), "private.example.test", "fixture-private-owner", "fixture-private-client",
                        "a" * 64):
            self.assertNotIn(private, str(report))
        self.assertFalse(report["live_enabled"])
        self.assertFalse(report["public_ingress"])
        self.assertFalse(report["service_started"])
        self.assertEqual(report["provider_calls"], 0)

    def test_roundtrip_catalog_and_account_inert(self):
        for profile in (setup.CATALOG, setup.ACCOUNT):
            with self.subTest(profile=profile):
                values = self.write_config(profile)
                b = self.root / ("backup-" + profile)
                r = self.root / ("restore-" + profile)
                original = self.source.read_bytes()
                receipt = ops.backup(self.config, b)
                self.redact(receipt)
                f = b / ops.BACKUP
                raw = f.read_bytes()
                self.assertEqual(receipt["backup_sha256"], hashlib.sha256(raw).hexdigest())
                self.assertEqual(f.stat().st_mode & 0o777, 0o600)
                self.assertEqual(b.stat().st_mode & 0o777, 0o700)
                bundle = json.loads(raw)
                self.assertEqual(bundle["configuration"], values | {"artifact_sha256": None, "read_env_path": None})
                self.assertNotIn(str(self.root).encode(), raw)
                self.assertNotIn(("a" * 64).encode(), raw)
                restored = ops.restore(b, receipt["backup_sha256"], r)
                self.redact(restored)
                self.assertEqual(restored["activation"], "BLOCKED_DRAFT")
                self.assertEqual(restored["read_profile_rebind_required"], profile == setup.ACCOUNT)
                self.assertEqual(json.loads((r / ops.DRAFT).read_bytes()), bundle["configuration"])
                self.assertEqual(set(x.name for x in r.iterdir()), {ops.DRAFT})
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual((r / ops.DRAFT).stat().st_mode & 0o777, 0o600)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.backup(self.config, b)
                with self.assertRaises((OSError, setup.SetupError)):
                    ops.restore(b, receipt["backup_sha256"], r)
                self.assertEqual(f.read_bytes(), raw)

    def test_diagnostics_no_secret_no_listener_and_thresholds(self):
        self.write_config(setup.ACCOUNT)
        resources = {"ram_available_bytes": 1024 * 1024, "disk_free_bytes": None,
                     "disk_free_scope": "CWD_FILESYSTEM"}
        with patch.object(setup, "_resources", return_value=resources) as m:
            report = ops.diagnose(self.config, min_ram_mib=1, min_disk_mib=2)
            m.assert_called_once_with(None)
        self.redact(report)
        self.assertEqual(report["thresholds"], {"ram_available": "ABOVE_OR_EQUAL_THRESHOLD", "disk_free": "NOT_VERIFIABLE"})
        self.assertEqual(report["readiness"], "NOT_VERIFIED")
        self.assertEqual(report["credentials"], "NOT_INSPECTED")
        self.assertEqual(report["port_check"], "NOT_RUN")
        with self.assertRaisesRegex(setup.SetupError, "RESOURCE_THRESHOLD_INVALID"):
            ops.diagnose(self.config, min_ram_mib=True)
        with patch.object(setup, "_artifact", return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), patch.object(setup, "_resources", return_value=resources) as m:
            ops.diagnose(self.config, self.root / "release")
            m.assert_called_once_with(self.root / "release")

    def test_pin_mismatch_bad_schema_and_noncanonical(self):
        receipt = ops.backup(self.config, self.backup)
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIGEST_MISMATCH"):
            ops.restore(self.backup, "b" * 64, self.restored)
        self.assertFalse(self.restored.exists())
        f = self.backup / ops.BACKUP
        correct = f.read_bytes()
        original = json.loads(correct)
        for raw in (ops._json_bytes(original | {"unknown": True}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"artifact_sha256": "a" * 64}}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"read_env_path": "/secret/read.env"}}),
                    ops._json_bytes(original | {"configuration": original["configuration"] | {"profile": "PRODUCTION"}}),
                    b'{"schema":1,"schema":1}', b"x" * (ops._LIMIT + 1), correct + b"\n"):
            with self.subTest(size=len(raw)):
                f.write_bytes(raw)
                with self.assertRaises(setup.SetupError):
                    ops.restore(self.backup, hashlib.sha256(raw).hexdigest(), self.restored)
                self.assertFalse(self.restored.exists())
        f.write_bytes(correct)
        (self.backup / "extra").write_text("not part of backup")
        with self.assertRaisesRegex(setup.SetupError, "BACKUP_DIRECTORY_LAYOUT"):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)

    def test_unsafe_source_and_destination_denied(self):
        raw = self.source.read_bytes()
        self.source.unlink()
        self.source.symlink_to(self.root / "fake")
        with self.assertRaises((OSError, setup.SetupError)):
            ops.backup(self.config, self.backup)
        self.source.unlink()
        os.mkfifo(self.source, 0o600)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        self.source.unlink()
        self.source.write_bytes(raw)
        self.source.chmod(0o644)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        self.source.chmod(0o600)
        hard = self.root / "hard"
        os.link(self.source, hard)
        with self.assertRaises(setup.SetupError):
            ops.backup(self.config, self.backup)
        hard.unlink()
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        alias = self.root / "alias"
        alias.symlink_to(outside, target_is_directory=True)
        for dest in (alias / "backup", self.root / "config" / ".." / "backup", Path("relative")):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, dest)
        self.assertFalse(list(outside.iterdir()))
        self.assertFalse(self.backup.exists())

    def test_b1_final_directory_is_never_created_then_reopened_for_write(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        sentinel = outside / "sentinel"
        sentinel.write_bytes(b"PREEXISTING")
        real_mkdir = os.mkdir
        with patch.object(os, "mkdir", wraps=real_mkdir) as m:
            receipt = ops.backup(self.config, self.backup)
        self.assertNotIn("backup", [c.args[0] for c in m.call_args_list])
        self.assertEqual(hashlib.sha256((self.backup / ops.BACKUP).read_bytes()).hexdigest(), receipt["backup_sha256"])
        self.assertEqual(sentinel.read_bytes(), b"PREEXISTING")

    def test_b1_competing_existing_directory_at_publication_is_not_overwritten(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        (outside / "sentinel").write_bytes(b"PREEXISTING")
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            outside.rename(self.backup)  # real pre-existing same-UID private dir, not a symlink
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, self.backup)
        self.assertEqual(set(x.name for x in self.backup.iterdir()), {"sentinel"})
        self.assertEqual((self.backup / "sentinel").read_bytes(), b"PREEXISTING")

    def test_stage_name_swap_after_open_denied_without_foreign_writes(self):
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        (outside / "sentinel").write_bytes(b"PREEXISTING")
        real_open = os.open
        def swap(name, flags, *args, **kwargs):
            fd = real_open(name, flags, *args, **kwargs)
            if isinstance(name, str) and name.startswith(".product-ops-"):
                (self.root / name).rename(self.root / "moved")
                outside.rename(self.root / name)
            return fd
        with patch.object(os, "open", side_effect=swap):
            with self.assertRaises((OSError, setup.SetupError)):
                ops.backup(self.config, self.backup)
        self.assertFalse(self.backup.exists())
        other = next(self.root.glob(".product-ops-*"))
        self.assertEqual(set(x.name for x in other.iterdir()), {"sentinel"})
        self.assertEqual((other / "sentinel").read_bytes(), b"PREEXISTING")
        self.assertFalse(list((self.root / "moved").iterdir()))

    def test_b2_named_temp_link_not_used_and_digest_remains_bound(self):
        with patch.object(os, "link", side_effect=AssertionError("UNSAFE_PATH_LINK")) as link:
            receipt = ops.backup(self.config, self.backup)
        link.assert_not_called()
        self.assertEqual(hashlib.sha256((self.backup / ops.BACKUP).read_bytes()).hexdigest(), receipt["backup_sha256"])

    def test_b2_hardlink_replacement_between_verification_and_publish_is_denied(self):
        external = self.root / "external"
        external.write_bytes(b"PREEXISTING")
        external.chmod(0o600)
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            payload = self.root / stage / ops.BACKUP
            payload.unlink()
            os.link(external, payload)
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_IDENTITY_CHANGED"):
                ops.backup(self.config, self.backup)
        self.assertEqual(external.read_bytes(), b"PREEXISTING")
        # Failure may leave an untrusted, inert destination for owner inspection;
        # no digest receipt is returned, and the original external inode is untouched.
        self.assertEqual((self.backup / ops.BACKUP).read_bytes(), b"PREEXISTING")

    def test_same_inode_content_change_before_publish_rejected(self):
        publish = ops._rename_noreplace
        def swap(parent, stage, target):
            (self.root / stage / ops.BACKUP).write_bytes(b"PREEXISTING")
            publish(parent, stage, target)
        with patch.object(ops, "_rename_noreplace", side_effect=swap):
            with self.assertRaisesRegex(setup.SetupError, "PUBLICATION_CONTENT_CHANGED"):
                ops.backup(self.config, self.backup)

    def test_atomic_publication_unavailable_has_no_non_atomic_fallback(self):
        with patch.object(ops, "_rename_noreplace", side_effect=setup.SetupError("ATOMIC_PUBLICATION_UNAVAILABLE")):
            with self.assertRaisesRegex(setup.SetupError, "ATOMIC_PUBLICATION_UNAVAILABLE"):
                ops.backup(self.config, self.backup)
        self.assertFalse(self.backup.exists())

    def test_cli_no_print_private_errors_and_fail_closed_financial_flag(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(ops.main([]), 0)
            self.assertEqual(json.loads(out.getvalue())["mode"], "PLAN_ONLY")
            self.assertEqual(ops.main(["backup", "--config-dir", str(self.root / "private-nonexistent"),
                                       "--destination", str(self.backup)]), 2)
            self.assertNotIn(str(self.root), error.getvalue())
            with patch.dict(os.environ, {"SIMMER_MASTER_ENABLE_LIVE": "false"}):
                self.assertEqual(ops.main(["backup", "--config-dir", str(self.config),
                                           "--destination", str(self.backup)]), 2)
            self.assertFalse(self.backup.exists())
            self.assertIn("FINANCIAL_CONFIGURATION_DENIED", error.getvalue())
            self.assertEqual(ops.main(["unknown-private-value"]), 2)
            self.assertIn("ARGUMENTS_INVALID", error.getvalue())
            self.assertNotIn("unknown-private-value", error.getvalue())


    def observe_fixture(self, *, values=None, advance_on_emit=0, **changes):
        now = [0]
        samples = []
        def emit(item):
            samples.append(item)
            now[0] += advance_on_emit
        def sleep(seconds):
            now[0] += int(seconds * 1_000_000_000)
        kwargs = dict(duration_seconds=120, interval_seconds=60, max_gap_seconds=90,
                      min_ram_mib=1536, min_disk_mib=1024, emit=emit)
        kwargs.update(changes)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops.time, "sleep", side_effect=sleep), \
                patch.object(ops, "_sample_resources", side_effect=values,
                             return_value=(2 * 1024**3, 3 * 1024**3)) as reader:
            summary = ops.observe_resources(self.config, **kwargs)
        self.redact(summary)
        for sample in samples:
            self.redact(sample)
        return summary, samples, reader.call_count

    def test_resource_observation_completes_only_after_continuous_span(self):
        report, samples, calls = self.observe_fixture()
        self.assertEqual(calls, 3)
        self.assertEqual(report["observation"], "OBSERVATION_COMPLETE")
        self.assertEqual(report["guaranteed_span_ns"], 120 * 10**9)
        self.assertEqual(report["max_gap_upper_bound_ns"], 60 * 10**9)
        self.assertEqual([x["guaranteed_span_ns"] for x in samples], [0, 60 * 10**9, 120 * 10**9])
        self.assertEqual(report["workload"], "NOT_ATTESTED")
        self.assertEqual(report["h24"], "NOT_RUN")
        self.assertFalse(report["automatic_workload_stop"])

    def test_resource_observation_stops_on_counter_loss_or_low_threshold(self):
        good = (2 * 1024**3, 3 * 1024**3)
        for bad, reason in (((None, good[1]), "COUNTER_UNAVAILABLE"),
                            ((good[0], None), "COUNTER_UNAVAILABLE"),
                            ((1536*1024**2-1, good[1]), "RESOURCE_BELOW_THRESHOLD"),
                            ((good[0], 1024**3-1), "RESOURCE_BELOW_THRESHOLD")):
            with self.subTest(bad=bad):
                report, samples, calls = self.observe_fixture(values=[good, bad])
                self.assertEqual((report["observation"], report["reason"], calls),
                                 ("STOP_REQUIRED", reason, 2))
                self.assertEqual(samples[-1]["reason"], reason)
                self.assertEqual(report["h24"], "NOT_RUN")

    def test_resource_observation_does_not_turn_delayed_output_into_pass(self):
        report, samples, calls = self.observe_fixture(advance_on_emit=31 * 10**9)
        self.assertEqual((report["observation"], report["reason"], calls),
                         ("STOP_REQUIRED", "OBSERVATION_GAP", 2))
        self.assertEqual(report["max_gap_upper_bound_ns"], 91 * 10**9)

    def test_resource_observation_threshold_equality_and_short_final_interval(self):
        report, samples, calls = self.observe_fixture(
            duration_seconds=61, values=[(1536*1024**2, 1024**3)] * 3)
        self.assertEqual(calls, 3)
        self.assertEqual(report["observation"], "OBSERVATION_COMPLETE")
        self.assertEqual(samples[-1]["guaranteed_span_ns"], 61 * 10**9)
        self.assertEqual(report["minimum_ram_bytes"], 1536*1024**2)

    def test_resource_observation_invalid_inputs_and_unsafe_dir(self):
        for changes in ({"duration_seconds": 0}, {"interval_seconds": 90},
                        {"max_gap_seconds": True}, {"min_ram_mib": None},
                        {"min_disk_mib": 0}):
            with self.subTest(changes=changes):
                with self.assertRaises(setup.SetupError):
                    self.observe_fixture(**changes)
        public = self.root / "public"
        public.mkdir(mode=0o755)
        with self.assertRaises(setup.SetupError):
            ops.observe_resources(public, duration_seconds=1, interval_seconds=1,
                                  max_gap_seconds=2, min_ram_mib=1, min_disk_mib=1,
                                  emit=lambda _: self.fail("sample emitted"))

    def test_resource_observation_initial_read_latency_is_not_duration(self):
        now = [0]
        def sample(fd):
            now[0] += 5 * 10**9
            return 2 * 1024**3, 3 * 1024**3
        def sleep(seconds):
            now[0] += int(seconds * 10**9)
        events = []
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops, "_sample_resources", side_effect=sample), \
                patch.object(ops.time, "sleep", side_effect=sleep):
            report = ops.observe_resources(self.config, duration_seconds=1,
                interval_seconds=1, max_gap_seconds=12, min_ram_mib=1, min_disk_mib=1,
                emit=events.append)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["guaranteed_span_ns"], 0)
        self.assertEqual(report["guaranteed_span_ns"], 1 * 10**9)
        self.assertEqual(report["max_gap_upper_bound_ns"], 11 * 10**9)

    def delayed_samples_fixture(self, delays, *, duration, interval, gap):
        now = [0]
        events = []
        def read(fd):
            now[0] += next(delays) * 10**9
            return 2*1024**3, 3*1024**3
        def sleep(seconds):
            now[0] += int(seconds * 10**9)
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
                patch.object(ops, "_sample_resources", side_effect=read), \
                patch.object(ops.time, "sleep", side_effect=sleep):
            result = ops.observe_resources(self.config, duration_seconds=duration,
                interval_seconds=interval, max_gap_seconds=gap, min_ram_mib=1,
                min_disk_mib=1, emit=events.append)
        return result, events

    def test_b1_sequential_counter_gap_includes_previous_acquisition_latency(self):
        result, events = self.delayed_samples_fixture(iter([89, 0]),
            duration=60, interval=60, gap=90)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["acquisition_window_ns"], 89 * 10**9)
        self.assertEqual(events[1]["gap_upper_bound_ns"], 149 * 10**9)
        self.assertEqual((result["observation"], result["reason"]),
                         ("STOP_REQUIRED", "OBSERVATION_GAP"))

    def test_b2_last_slow_sample_cannot_complete_duration_early(self):
        result, events = self.delayed_samples_fixture(iter([0, 80, 0]),
            duration=60, interval=1, gap=90)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[1]["guaranteed_span_ns"], 1 * 10**9)
        self.assertEqual(events[2]["guaranteed_span_ns"], 81 * 10**9)
        self.assertEqual(result["observation"], "OBSERVATION_COMPLETE")

    def test_m1_impossible_disk_counters_are_unverifiable(self):
        from types import SimpleNamespace
        for data in (dict(f_bavail=4, f_bfree=3, f_blocks=5, f_frsize=1),
                     dict(f_bavail=3, f_bfree=5, f_blocks=4, f_frsize=1),
                     dict(f_bavail=-1, f_bfree=3, f_blocks=5, f_frsize=1),
                     dict(f_bavail=1, f_bfree=3, f_blocks=5, f_frsize=0)):
            with self.subTest(data=data), patch.object(ops.os, "fstatvfs",
                    return_value=SimpleNamespace(**data)), \
                    patch.object(ops, "_host_available_ram", return_value=123):
                self.assertEqual(ops._sample_resources(42), (123, None))

    def test_resource_observation_clock_regression(self):
        with patch.object(ops, "_boottime_ns", side_effect=[10, 11, 9]), \
                patch.object(ops, "_sample_resources", return_value=(2*1024**3, 2*1024**3)):
            report = ops.observe_resources(self.config, duration_seconds=1,
                interval_seconds=1, max_gap_seconds=2, min_ram_mib=1, min_disk_mib=1,
                emit=lambda _: None)
        self.assertEqual(report["reason"], "CLOCK_INVALID")
        self.assertEqual(report["observation"], "STOP_REQUIRED")

    def test_host_available_ram_strict_parse_and_disk_fd_scope(self):
        for raw, expected in ((b"MemTotal: 200 kB\nMemAvailable: 100 kB\n", 102400),
                              (b"MemTotal: 100 kB\nMemAvailable: 100 MB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: -1 kB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: 1 kB\nMemAvailable: 2 kB\n", None),
                              (b"MemTotal: 100 kB\nMemAvailable: 101 kB\n", None),
                              (b"MemAvailable: 100 kB\n", None)):
            with self.subTest(raw=raw):
                with patch("builtins.open", return_value=io.BytesIO(raw)):
                    self.assertEqual(ops._host_available_ram(), expected)
        fd = os.open(self.config, os.O_DIRECTORY)
        try:
            with patch.object(ops, "_host_available_ram", return_value=123):
                self.assertEqual(ops._sample_resources(fd),
                                 (123, os.fstatvfs(fd).f_bavail * os.fstatvfs(fd).f_frsize))
        finally:
            os.close(fd)

    def test_resource_cli_exit_only_when_observation_complete(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), \
                patch.object(ops, "_sample_resources", return_value=(0, 0)):
            code = ops.main(["observe-resources", "--filesystem-dir", str(self.config),
                             "--duration-seconds", "1", "--interval-seconds", "1",
                             "--max-gap-seconds", "2", "--min-ram-mib", "1",
                             "--min-disk-mib", "1"])
        self.assertEqual(code, 2)
        sample, summary = [json.loads(line) for line in stdout.getvalue().splitlines()]
        self.assertEqual(sample["reason"], "RESOURCE_BELOW_THRESHOLD")
        self.assertEqual(summary["observation"], "STOP_REQUIRED")
        self.redact(sample)
        self.redact(summary)


    def test_backup_symlink_and_hardlink_rejected_by_restore(self):
        receipt = ops.backup(self.config, self.backup)
        src = self.backup / ops.BACKUP
        saved = self.root / "saved"
        src.rename(saved)
        src.symlink_to(saved)
        with self.assertRaises((OSError, setup.SetupError)):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)
        src.unlink()
        os.link(saved, src)
        with self.assertRaises(setup.SetupError):
            ops.restore(self.backup, receipt["backup_sha256"], self.restored)
        self.assertFalse(self.restored.exists())


if __name__ == "__main__":
    unittest.main()
