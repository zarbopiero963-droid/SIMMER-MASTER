"""Portable local cgroup diagnostics — synthetic hierarchy and redaction."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.ops import cgroup_observation as cg, product_ops
from simmer_master.ops.product_setup import SetupError

MOUNT = b"28 26 0:29 / /sys/fs/cgroup ro - cgroup2 cgroup rw\n"
LOC = (28, ("user.slice", "test.scope"))


class CgroupDiagnosticsTests(unittest.TestCase):
    def test_location(self):
        self.assertEqual(cg._location(b"0::/user.slice/test.scope\n", MOUNT), LOC)
        self.assertEqual(cg._location(b"0::/\n", MOUNT), (28, ()))

    def test_location_rejects_ambiguous_and_escape(self):
        for member, mount in [
            (b"",MOUNT), (b"1:cpu:/\n",MOUNT), (b"0::/\n1:cpu:/\n",MOUNT),
            (b"0::/a/../b\n",MOUNT), (b"0::/a//b\n",MOUNT),
            (b"0::/a/./b\n",MOUNT), (b"0::/a\\040b\n",MOUNT),
            (b"0::/\n",MOUNT.replace(b" / /sys",b" /hidden /sys")),
            (b"0::/\n",MOUNT+MOUNT),
            (b"0::/\n",MOUNT+b"28 26 0:30 / /other ro - tmpfs tmpfs ro\n"),
            (b"0::/\n",MOUNT+b"29 26 0:30 / /sys/fs/cgroup ro - tmpfs tmpfs ro\n"),
            (b"0::/\n",MOUNT+b"29 26 0:30 / /other ro - cgroup cgroup ro\n"),
            (b"0::/\n",b"broken"), (b"0::/\n",b""),
            (b"0::/" + b"a/"*33+b"a\n",MOUNT),
            (b"0::/\n",MOUNT+b"x"*(cg._MAX_META+1)),
        ]:
            with self.subTest(member=member, length=len(mount)), self.assertRaises(ValueError):
                cg._location(member,mount)

    def test_strict_mountinfo_grammar(self):
        for mount in [
            MOUNT.replace(b" 26 ",b" bogus "),
            MOUNT.replace(b" 26 ",b" 0 "),
            MOUNT.replace(b"0:29",b"XYZ"),
            MOUNT.replace(b"0:29",b"0:29:30"),
            MOUNT.replace(b" ro - ",b" nonoptions - "),
            MOUNT.replace(b" ro - ",b" ro,rw - "),
            MOUNT.replace(b"cgroup rw",b"cgroup rw extra"),
            MOUNT.replace(b" / /sys",b" relative /sys"),
            MOUNT+b"29 26 0:30 relative /other ro - tmpfs tmpfs ro\n",
            MOUNT+b"29 26 0:30 / /../other ro - tmpfs tmpfs ro\n",
            MOUNT.replace(b" ro - ",b" ro shared:not-numeric - "),
            MOUNT.replace(b" ro - ",b" ro bad: - "),
            MOUNT.replace(b" 26 ",b"\v26 "),
            MOUNT.replace(b" ro - ",b" ro -\t"),
            MOUNT+b"\n",
        ]:
            with self.subTest(mount=mount),self.assertRaises(ValueError):
                cg._location(b"0::/\n",mount)
        optional=MOUNT.replace(b" ro - ",b" ro,nosuid shared:5 future:tag unbindable - ")
        unrelated=b"29 26 0:30 / /other\\040dir ro - tmpfs tmpfs ro,size=1k\n"
        self.assertEqual(cg._location(b"0::/\n",optional+unrelated),(28,()))

    def test_invalid_ascii_separators_and_keys(self):
        for name,raw in [
            ("cpu.max",b"1\v2"), ("memory.max",b"\x0b1\x0c"),
            ("cpu.stat",b"usage_usec\v1"),
            ("cpu.stat",b"usage_usec 1\n\xff 2"),
            ("cpu.stat",b"usage_usec 1\nfut!ure 2"),
            ("cpu.stat",b"usage_usec 1\n\n"),
            ("memory.current",b"1\r\n"),
            ("cpu.max",b"1\t2"),
        ]:
            with self.subTest(name=name,raw=raw),self.assertRaises(ValueError):
                cg._parse_metric(name,raw)

    def test_parse_metrics(self):
        self.assertEqual(cg._parse_metric("cpu.max",b"max 100000\n"),
                         {"quota_usec":"MAX_LOCAL_DECLARATION","period_usec":100000})
        self.assertEqual(cg._parse_metric("cpu.max",b"200000 100000\n")["quota_usec"],200000)
        self.assertEqual(cg._parse_metric("cpu.stat",b"usage_usec 12\nuser_usec 10\nnew_counter 1\n"),
                         {"usage_usec":12,"user_usec":10})
        self.assertEqual(cg._parse_metric("cpuset.cpus.effective",b"0-2,7,9-10\n"),6)
        self.assertEqual(cg._parse_metric("memory.max",b"max\n"),"MAX_LOCAL_DECLARATION")
        self.assertEqual(cg._parse_metric("memory.current",b"4096\n"),4096)

    def test_parse_metrics_reject(self):
        for name,raw in [
            ("cpu.max",b"0 100"),("cpu.max",b"1 0"),("cpu.max",b"1 2 3"),
            ("cpu.max",b"1\n2"),("cpu.stat",b"usage_usec 1\nusage_usec 2"),
            ("cpu.stat",b"nr_periods 1"),("cpu.stat",b"usage_usec -1"),
            ("cpu.stat",b"usage_usec 1\nnew_counter bad"),
            ("cpuset.cpus.effective",b"0-2,2"),("cpuset.cpus.effective",b"2-1"),
            ("cpuset.cpus.effective",b""),("cpuset.cpus.effective",b"1,"),
            ("cpuset.cpus.effective",b"1048576"),
            ("memory.max",b"-1"),("memory.current",b"max"),
            ("memory.current",b"18446744073709551616"),
            ("memory.current",b"1\n2"),("memory.max",b"1"*(cg._MAX_VALUE+1))
        ]:
            with self.subTest(name=name,length=len(raw)),self.assertRaises(ValueError):
                cg._parse_metric(name,raw)

    def test_fdinfo_mount_id_grammar(self):
        for raw in (b"mnt_id:\v28\n",b"mnt_id: 0\n",b"mnt_id: 28\r\n",
                    b"mnt_id: 28\nmnt_id: 28\n",b"mnt_id: 28 extra\n"):
            with patch.object(cg,"_read_bounded",return_value=raw),self.assertRaises(ValueError):
                cg._mount_id(9)
        with patch.object(cg,"_read_bounded",return_value=b"pos:\t0\nmnt_id:\t28\n"):
            self.assertEqual(cg._mount_id(9),28)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "Linux descriptor-specific probe")
    def test_mount_id_mismatch_rejected(self):
        with patch.object(cg.os,"open",return_value=9), patch.object(cg.os,"close") as close, patch.object(cg,"_mount_id",return_value=29):
            with self.assertRaises(ValueError), contextlib.ExitStack() as stack:
                cg._opened_directory(stack,8,"test.scope",28)
            close.assert_called_once_with(9)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "Linux descriptor-specific probe")
    def test_open_group_no_symlink_and_mount_for_descendants(self):
        with patch.object(cg.os,"open",side_effect=[1,2,3,4,5,6]) as op, patch.object(cg.os,"close"), patch.object(cg,"_mount_id",return_value=28) as mid, contextlib.ExitStack() as stack:
            self.assertEqual(cg._open_group(stack,LOC),(4,6))
            self.assertEqual([x.args[0] for x in op.call_args_list], ["/","sys","fs","cgroup","user.slice","test.scope"])
            self.assertTrue(all(x.args[1] & cg.os.O_NOFOLLOW for x in op.call_args_list))
            self.assertEqual([x.args[0] for x in mid.call_args_list],[4,5,6])

    @unittest.skipUnless(hasattr(os, "O_PATH"), "Linux descriptor-specific probe")
    def test_metric_fd_pin_symlink_and_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            (directory/"cpu.max").write_bytes(b"max 100000\n")
            (directory/"memory.max").symlink_to("cpu.max")
            (directory/"memory.current").write_bytes(b"1"*(cg._MAX_VALUE+1))
            os.mkfifo(directory/"cpu.stat")
            fd=os.open(tmp,os.O_DIRECTORY|os.O_RDONLY)
            try:
                mount=cg._mount_id(fd)
                self.assertEqual(cg._read_metric(fd,mount,"cpu.max"),b"max 100000\n")
                for name in ("memory.max","memory.current","cpu.stat"):
                    with self.subTest(name=name),self.assertRaises(ValueError):
                        cg._read_metric(fd,mount,name)
                with self.assertRaises(ValueError):
                    cg._read_metric(fd,mount+1,"cpu.max")
            finally:
                os.close(fd)

    def run_observe(self, locations=None, identities=None, reads=None):
        with (patch.object(cg.sys,"platform","linux"), patch.object(cg.os,"O_PATH",0,create=True), patch.object(cg.setup,"_financial_guard"),
              patch.object(cg,"_current_location",side_effect=locations or [LOC]*3),
              patch.object(cg,"_open_group",side_effect=[(1,2),(3,4)]),
              patch.object(cg,"_identity",side_effect=identities or [(10,11,28),(10,12,28)]*2),
              patch.object(cg,"_read_metric",side_effect=reads or [b"max 100000",b"usage_usec 10",b"1-2",b"1000",b"1100"])):
            return cg.observe_local_cgroup()

    def test_declared_only_not_headroom(self):
        r=self.run_observe()
        self.assertEqual(r["hierarchy"],"VISIBLE_STANDARD_MOUNT_MATCHED")
        self.assertEqual(r["metrics"]["memory.current"],1100)
        self.assertEqual(r["metrics"]["memory.max"],1000)
        self.assertEqual(r["metrics"]["cpuset.cpus.effective"],2)
        self.assertEqual(r["ancestor_limits"],"NOT_VERIFIABLE")
        self.assertEqual(r["effective_capacity"],"NOT_VERIFIABLE")
        self.assertEqual(r["resource_headroom"],"NOT_VERIFIED")
        self.assertFalse(r["snapshot_atomic"])
        self.assertNotIn("test.scope",json.dumps(r))

    def test_changed_membership_or_inode_discards_all(self):
        for kwargs in [{"locations":[LOC,(28,("other",))]},
                       {"locations":[LOC,LOC,(28,("other",))]},
                       {"identities":[(10,11,28),(10,12,28),(10,11,28),(10,13,28)]}]:
            r=self.run_observe(**kwargs)
            self.assertEqual(r["hierarchy"],"NOT_VERIFIABLE")
            self.assertEqual(set(r["metrics"].values()),{"NOT_VERIFIABLE"})

    def test_bad_mount_blocks_before_open_and_invalid_metric_blocks_cli(self):
        bad=MOUNT.replace(b" 26 ",b" bogus ")
        with (patch.object(cg.sys,"platform","linux"),patch.object(cg.os,"O_PATH",0,create=True),
              patch.object(cg.setup,"_financial_guard"),
              patch.object(cg,"_read_bounded",side_effect=[b"0::/\n",bad]),
              patch.object(cg,"_open_group") as opened):
            r=cg.observe_local_cgroup()
            self.assertEqual(r["hierarchy"],"NOT_VERIFIABLE")
            opened.assert_not_called()
        r=self.run_observe(reads=[b"1\v2",b"usage_usec 1\n\xff 2",b"1-2",b"max",b"0"])
        self.assertEqual(r["metrics"]["cpu.max"],"NOT_VERIFIABLE")
        self.assertEqual(r["metrics"]["cpu.stat"],"NOT_VERIFIABLE")
        with patch.object(cg,"observe_local_cgroup",return_value=r),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(product_ops.main(["observe-cgroup"]),2)

    def test_partial_metric(self):
        r=self.run_observe(reads=[OSError("private"),b"usage_usec 1",b"1-2",b"max",b"bad"])
        self.assertEqual(r["metrics"]["cpu.max"],"NOT_VERIFIABLE")
        self.assertEqual(r["metrics"]["memory.max"],"MAX_LOCAL_DECLARATION")
        self.assertEqual(r["metrics"]["memory.current"],"NOT_VERIFIABLE")
        self.assertNotIn("private",json.dumps(r))

    def test_unsupported_and_guard(self):
        with patch.object(cg.sys,"platform","win32"),patch.object(cg.setup,"_financial_guard"),patch.object(cg,"_current_location") as loc:
            self.assertEqual(cg.observe_local_cgroup()["hierarchy"],"NOT_VERIFIABLE")
            loc.assert_not_called()
        with patch.object(cg.setup,"_financial_guard",side_effect=SetupError("DENIED")),patch.object(cg,"_current_location") as loc:
            with self.assertRaises(SetupError):cg.observe_local_cgroup()
            loc.assert_not_called()

    def test_cli_partial_nonzero(self):
        r=self.run_observe(reads=[OSError("private"),b"usage_usec 1",b"1-2",b"max",b"0"])
        with patch.object(cg,"observe_local_cgroup",return_value=r),contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(product_ops.main(["observe-cgroup"]),2)
        x=json.loads(out.getvalue())
        self.assertEqual(x["provider_calls"],0)
        self.assertFalse(x["service_started"])
        self.assertFalse(x["live_enabled"])


if __name__ == "__main__":
    unittest.main()
