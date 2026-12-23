"""Private CPU observation, synthetic counter and clock tests."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from simmer_master.ops import cpu_observation as cpu, product_ops as ops
from simmer_master.ops.product_setup import SetupError


class CPUObservationTests(unittest.TestCase):
    def test_aggregate_only(self):
        self.assertEqual(cpu.parse_cpu(b"cpu 1 2 3 4 5 6 7 8 1 2\ncpu0 999 999 999\nintr 3\n"),
                         (1, 2, 3, 4, 5, 6, 7, 8, 1, 2))

    def test_invalid_input(self):
        cases = [b"", b"cpu0 1 2 3 4 5 6 7 8", b"cpu 1 2 3 4 5 6 7",
                 b"cpu 1 2 3 4 5 6 7 8\ncpu 1 2 3 4 5 6 7 8",
                 b"cpu 1 2 3 -4 5 6 7 8", b"cpu 1 2 3 4 5 6 7 8 2",
                 b"cpu 1 2 3 4 5 6 7 8 1 3", b"cpu 18446744073709551616 0 0 0 0 0 0 0",
                 b"cpu 1 2 3 4 5 6 7 8 0 0 0", b"cpu 1 2 3 4 5 6 7 8\n" + b"x" * cpu._MAX_STAT]
        for raw in cases:
            with self.subTest(length=len(raw)), self.assertRaises(SetupError):
                cpu.parse_cpu(raw)

    def test_delta_guest_not_double_counted(self):
        delta,total = cpu._delta((10,20,30,40,50,60,70,80,3,4),
                                (20,22,33,60,55,61,72,87,9,5))
        self.assertEqual(total, 50)
        self.assertEqual(delta[8:], (6,1))

    def test_decrease_or_guest_discontinuity(self):
        start = (10,20,30,40,50,60,70,80,3,4)
        for end in [(10,20,30,40,49,60,70,80,3,4),
                    (11,20,30,40,50,60,70,80,5,4),
                    start[:8], start]:
            with self.subTest(end=end), self.assertRaises(SetupError):
                cpu._delta(start,end)

    def observation(self, times=(0, 100, 1_000_000_100, 1_000_000_200)):
        with (patch.object(cpu, "_read_cpu", side_effect=[(10,20,30,40,50,60,70,80),
                                                          (20,22,33,60,55,61,72,87)]),
              patch.object(cpu, "_clock", side_effect=times),
              patch.object(cpu.time, "sleep") as sleep,
              patch.object(cpu.setup, "_financial_guard")):
            result = cpu.observe_cpu(interval_seconds=1,max_gap_seconds=2)
            sleep.assert_called_once_with(1)
            return result

    def test_interval_and_metrics(self):
        result = self.observation()
        self.assertEqual(result["total_delta_ticks"], 50)
        self.assertEqual(result["nonidle_including_steal_bps"], 5000)
        self.assertEqual(result["idle_bps"], 4000)
        self.assertEqual(result["iowait_bps"], 1000)
        self.assertEqual(result["steal_bps"], 1400)
        self.assertEqual(result["interval_lower_bound_ns"], 1_000_000_000)
        self.assertEqual(result["interval_upper_bound_ns"], 1_000_000_200)
        for key in ("cpu_quota","cpuset_limit","cgroup_attribution"):
            self.assertEqual(result[key], "NOT_VERIFIABLE")
        self.assertEqual(result["h24"], "NOT_RUN")

    def test_early_gap_and_regression(self):
        for times in [(0,100,999_999_999,1_000_000_200),
                      (0,100,1_500_000_100,2_000_000_001),
                      (100,10,1_000_000_100,1_000_000_200),
                      (0,100,1_000_000_100,1_000_000_000)]:
            with self.subTest(times=times), self.assertRaisesRegex(SetupError, "CPU_INTERVAL_NOT_VERIFIABLE"):
                self.observation(times)

    def test_bounds_no_read(self):
        with patch.object(cpu,"_read_cpu") as read, patch.object(cpu.setup,"_financial_guard"):
            for interval,gap in [(0,2),(1,1),(90,91),(1,91),(True,2),(1,2.0)]:
                with self.assertRaises(SetupError):
                    cpu.observe_cpu(interval_seconds=interval,max_gap_seconds=gap)
            read.assert_not_called()

    def test_unsupported_platform(self):
        with patch.object(cpu.sys,"platform","win32"), patch.object(cpu.setup,"_financial_guard"), patch.object(cpu,"_read_cpu") as read:
            with self.assertRaisesRegex(SetupError,"CPU_CLOCK_NOT_AVAILABLE"):
                cpu.observe_cpu(interval_seconds=1,max_gap_seconds=2)
            read.assert_not_called()

    def test_guard_before_reads(self):
        with patch.object(cpu.setup,"_financial_guard",side_effect=SetupError("DENIED")), patch.object(cpu,"_read_cpu") as read:
            with self.assertRaisesRegex(SetupError,"DENIED"):
                cpu.observe_cpu(interval_seconds=1,max_gap_seconds=2)
            read.assert_not_called()

    def test_cli_status_and_redacted_failure(self):
        with patch.object(cpu,"observe_cpu",return_value={"schema":"PRIVATE_CPU_INTERVAL_V1","h24":"NOT_RUN"}), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ops.main(["observe-cpu","--interval-seconds","1","--max-gap-seconds","2"]),0)
        result = json.loads(out.getvalue())
        self.assertFalse(result["live_enabled"])
        self.assertFalse(result["service_started"])
        self.assertEqual(result["provider_calls"],0)
        with patch.object(cpu,"observe_cpu",side_effect=OSError("private path")), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ops.main(["observe-cpu","--interval-seconds","1","--max-gap-seconds","2"]),2)
        self.assertNotIn("private path",err.getvalue())
        self.assertEqual(json.loads(err.getvalue())["code"],"PRIVATE_OPERATION_FAILED")


if __name__ == "__main__":
    unittest.main()
