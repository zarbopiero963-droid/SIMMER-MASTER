"""Offline process lifecycle tests; no actual listener, provider or credentials."""
import hashlib
import io
from contextlib import redirect_stderr
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from simmer_master.ops import product_ops as ops, product_setup as setup, readonly_supervisor as sup


class ReadonlySupervisorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.root.chmod(0o700)
        self.destination = self.root / "capture"
        self.policy = dict(duration_seconds=2, interval_seconds=1, max_gap_seconds=3,
                           min_ram_mib=1536, min_disk_mib=1024)

    def rows(self):
        now = [0]
        rows = []
        with patch.object(ops, "_boottime_ns", side_effect=lambda: now[0]), \
             patch.object(ops.time, "sleep", side_effect=lambda s: now.__setitem__(0, now[0]+int(s*1e9))), \
             patch.object(ops, "_sample_resources", return_value=(2*1024**3, 2*1024**3)):
            summary = ops.observe_resources(self.root, emit=rows.append, **self.policy)
        return rows + [summary]

    def fixture(self, rows, end="", delay=False):
        parts = ["import time"]
        for index, row in enumerate(rows):
            if delay and index in (1, 2):
                parts.append("time.sleep(1.05)")
            parts.append("print("+repr(json.dumps(row))+",flush=True)")
        if end:
            parts.append(end)
        return ";".join(parts)

    def run_fixture(self, observe_code, *, service_code="import time;time.sleep(30)", error=None, capture=False, observe_listener=False):
        real = subprocess.Popen
        started = []
        def argv(kind, *args, **kwargs):
            return [sys.executable,"-I","-c",observe_code if kind=="observe" else service_code]
        def popen(*a, **k):
            child = real(*a, **k)
            started.append(child)
            return child
        with patch.object(ops,"_setup_config",return_value=SimpleNamespace(profile=setup.UNIFIED,port=18763)), \
             patch.object(setup,"_artifact",return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), \
             patch.object(sup,"_fingerprint",return_value="a"*64), \
             patch.object(sup,"_fixed_child_args",side_effect=argv), \
             patch.object(sup.subprocess,"Popen",side_effect=popen):
            if error:
                with self.assertRaisesRegex(setup.SetupError,error):
                    sup.supervise_readonly(self.root,self.root,self.root,self.destination,
                                           capture_verified_resource_stop=capture,observe_local_listener=observe_listener,**self.policy)
                self.assertFalse(self.destination.exists())
                result = None
            else:
                result = sup.supervise_readonly(self.root,self.root,self.root,self.destination,
                                                capture_verified_resource_stop=capture,observe_local_listener=observe_listener,**self.policy)
        self.assertTrue(all(c.poll() is not None for c in started))
        return result, len(started)

    def test_valid_frames_supervise_only_own_children(self):
        result, count = self.run_fixture(self.fixture(self.rows(),delay=True))
        self.assertEqual(count,2)
        self.assertTrue(result["owned_children_stopped"])
        self.assertTrue(result["service_process_launched"])
        self.assertIsNone(result["service_started"])
        self.assertIsNone(result["provider_calls"])
        self.assertEqual(result["network"],"NOT_VERIFIED_FOR_WORKLOAD")
        self.assertEqual(result["service_readiness"],"NOT_VERIFIED")
        self.assertEqual(result["h24"],"NOT_RUN")
        raw=(self.destination / ops._OBSERVATION_FILE).read_bytes()
        self.assertEqual(result["transcript_sha256"],hashlib.sha256(raw).hexdigest())

    def test_opt_in_listener_evidence_only_after_valid_completion(self):
        with patch("simmer_master.ops.readonly_listener.observe_owned_listener",
                   return_value="OWN_CHILD_LOOPBACK_LISTENER_OBSERVED") as check:
            result,count = self.run_fixture(self.fixture(self.rows(),delay=True),
                                            observe_listener=True)
        self.assertEqual(count,2)
        check.assert_called_once()
        self.assertEqual(check.call_args.args[1],18763)
        self.assertEqual(result["local_listener_observation"],
                         "OWN_CHILD_LOOPBACK_LISTENER_OBSERVED")
        self.assertEqual(result["service_readiness"],"NOT_VERIFIED")
        self.assertEqual(result["h24"],"NOT_RUN")

    def test_opt_in_listener_uncertainty_fails_without_capture(self):
        with patch("simmer_master.ops.readonly_listener.observe_owned_listener",
                   side_effect=setup.SetupError("READONLY_LISTENER_UNVERIFIED")):
            _,count = self.run_fixture(self.fixture(self.rows(),delay=True),
                   observe_listener=True,error="READONLY_LISTENER_UNVERIFIED")
        self.assertEqual(count,2)

    def test_opt_in_does_not_weaken_protective_stop(self):
        rows=self.rows(); rows[1]=self.low_row(rows[1])
        with patch("simmer_master.ops.readonly_listener.observe_owned_listener") as check:
            result,count=self.run_fixture(self.fixture(rows[:2],end="time.sleep(20)",delay=True),
                                          capture=True,observe_listener=True)
        check.assert_not_called()
        self.assertEqual(count,2)
        self.assertEqual(result["protective_stop"],"VERIFIED_OWN_CHILDREN_STOPPED")
        self.assertNotIn("local_listener_observation",result)

    def test_invalid_first_frame_never_launches_workload(self):
        _, count = self.run_fixture("print('not JSON',flush=True)", error="CONFIG_PARSE")
        self.assertEqual(count,1)

    def test_under_floor_first_sample_never_launches_workload(self):
        first=self.rows()[0] | {"ram_available_bytes":0}
        _, count = self.run_fixture(self.fixture([first],end="time.sleep(20)"),
                                    error="OBSERVER_SUPERVISOR_STOP_REQUIRED")
        self.assertEqual(count,1)

    def test_resource_stop_reaps_both_children(self):
        rows=self.rows(); rows[1]=rows[1] | {"ram_available_bytes":0}
        _, count = self.run_fixture(self.fixture(rows[:2],end="time.sleep(20)",delay=True),
                                    error="OBSERVER_SUPERVISOR_STOP_REQUIRED")
        self.assertEqual(count,2)

    def low_row(self, row, *, disk=False):
        result = dict(row)
        key = "disk_free_bytes" if disk else "ram_available_bytes"
        threshold = "disk_free" if disk else "ram_available"
        result[key] = 0
        result["thresholds"] = dict(row["thresholds"]) | {threshold:"BELOW_THRESHOLD"}
        result["reason"] = "RESOURCE_BELOW_THRESHOLD"
        return result

    def test_verified_low_after_launch_reaps_and_receipt_not_restart(self):
        rows = self.rows()
        rows[1] = self.low_row(rows[1])
        result,count=self.run_fixture(self.fixture(rows[:2],end="time.sleep(20)",delay=True),capture=True)
        self.assertEqual(count,2)
        self.assertEqual(result["protective_stop"],"VERIFIED_OWN_CHILDREN_STOPPED")
        self.assertTrue(result["owned_children_stopped"])
        self.assertFalse(result["automatic_restart"])
        self.assertFalse(result["launch_authorized"])
        self.assertEqual(result["h24"],"NOT_RUN")
        self.assertEqual(result["transcript"],"NOT_PUBLISHED_INCOMPLETE")
        self.assertFalse(self.destination.exists())

    def test_low_first_is_not_owned_child_stop(self):
        _,count=self.run_fixture(self.fixture([self.low_row(self.rows()[0])],end="time.sleep(20)"),
            capture=True,error="READONLY_RESOURCE_STOP_NOT_CONFIRMED")
        self.assertEqual(count,1)

    def test_capture_invalid_low_frame_no_confirmed_stop(self):
        rows=self.rows()
        base=self.low_row(rows[1],disk=True)
        for change, code in [
            ({"detail":"unverified"},"OBSERVATION_TRANSCRIPT_SAMPLE"),
            ({"disk_free_bytes":2*1024**3},"OBSERVATION_TRANSCRIPT_STOP_REQUIRED"),
            ({"thresholds":rows[1]["thresholds"]},"OBSERVATION_TRANSCRIPT_SAMPLE"),
            ({"gap_upper_bound_ns":4*10**9},"OBSERVATION_TRANSCRIPT_GAP"),
            ({"reason":"COUNTER_UNAVAILABLE"},"OBSERVER_SUPERVISOR_STOP_REQUIRED"),
        ]:
            with self.subTest(change=change):
                _,count=self.run_fixture(self.fixture([rows[0],base|change],end="time.sleep(20)",delay=True),
                    capture=True,error=code)
                self.assertEqual(count,2)

    def test_low_premature_or_child_exit_not_recovery(self):
        rows=self.rows()
        low=self.low_row(rows[1])
        _,count=self.run_fixture(self.fixture([rows[0],low],end="time.sleep(20)"),
            capture=True,error="OBSERVER_SUPERVISOR_PREMATURE")
        self.assertEqual(count,2)
        _,count=self.run_fixture(self.fixture([rows[0],low],end="time.sleep(20)",delay=True),
            service_code="pass",capture=True,error="READONLY_CHILD_EXIT")
        self.assertEqual(count,2)

    def test_capture_cleanup_error_preempts_receipt(self):
        rows=self.rows()
        cleanup=sup._stop_owned
        visited=[]
        def stop_then_fail(proc):
            cleanup(proc)
            visited.append(proc)
            if len(visited)==1:
                raise setup.SetupError("READONLY_CLEANUP_UNVERIFIED")
        with patch.object(sup,"_stop_owned",side_effect=stop_then_fail):
            self.run_fixture(self.fixture([rows[0],self.low_row(rows[1])],end="time.sleep(20)",delay=True),
                             capture=True,error="READONLY_CLEANUP_UNVERIFIED")
        self.assertEqual(len(visited),2)
        self.assertTrue(all(child.poll() is not None for child in visited))

    def test_capture_scope_change_preempts_receipt(self):
        rows=self.rows()
        identity=sup._directory_identity(self.root)
        values=[identity]*8+[(identity[0],identity[1]+1)]+[identity]*3
        with patch.object(sup,"_directory_identity",side_effect=values):
            self.run_fixture(self.fixture([rows[0],self.low_row(rows[1])],end="time.sleep(20)",delay=True),
                             capture=True,error="READONLY_FILESYSTEM_CHANGED")

    def test_cli_capture_uses_explicit_flag_and_nonzero_stop(self):
        args=["supervise-readonly-workload","--config-dir",str(self.root),"--release-dir",str(self.root),
              "--filesystem-dir",str(self.root),"--destination",str(self.destination)]
        for k,v in self.policy.items(): args.extend(("--"+k.replace("_","-"),str(v)))
        from contextlib import redirect_stdout
        with patch.object(sup,"supervise_readonly",return_value={
                "protective_stop":"VERIFIED_OWN_CHILDREN_STOPPED","automatic_restart":False,
                "launch_authorized":False}) as called,redirect_stdout(io.StringIO()):
            self.assertEqual(ops.main(args+["--capture-verified-resource-stop"]),2)
            self.assertTrue(called.call_args.kwargs["capture_verified_resource_stop"])

    def test_default_low_capture_unchanged(self):
        rows=self.rows()
        _,count=self.run_fixture(self.fixture([rows[0],self.low_row(rows[1])],end="time.sleep(20)",delay=True),
            error="OBSERVER_SUPERVISOR_STOP_REQUIRED")
        self.assertEqual(count,2)

    def test_child_exit_fails_closed(self):
        _, count = self.run_fixture(self.fixture(self.rows(),delay=True),service_code="pass",error="READONLY_CHILD_EXIT")
        self.assertEqual(count,2)

    def test_observer_timeout_after_first_frame_stops_owned_service(self):
        _, count = self.run_fixture(self.fixture(self.rows()[:1],end="time.sleep(20)"),
                                    error="OBSERVER_SUPERVISOR_TIMEOUT")
        self.assertEqual(count,2)

    def test_child_rejects_changed_configuration_before_assembly(self):
        with patch.object(sup,"_child_parent"), patch.object(ops,"_guard"), \
             patch.object(setup,"load_config",return_value=(SimpleNamespace(profile=setup.UNIFIED),"fixture-only")), \
             patch.object(sup,"_fingerprint",return_value="b"*64), \
             patch.object(setup,"_assemble") as assemble:
            self.assertEqual(sup._child_entry(["1","serve",str(self.root),str(self.root),"a"*64]),2)
            assemble.assert_not_called()

    def test_different_filesystem_scope_fails_before_launch(self):
        with patch.object(ops,"_setup_config",return_value=SimpleNamespace(profile=setup.UNIFIED)), \
             patch.object(setup,"_artifact",return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), \
             patch.object(sup,"_fingerprint",return_value="a"*64), \
             patch.object(setup,"_directory",side_effect=lambda p: os.open(p,os.O_RDONLY|os.O_DIRECTORY)), \
             patch.object(sup.os,"fstat",side_effect=[SimpleNamespace(st_dev=n,st_ino=1) for n in (1,1,1,2)]), \
             patch.object(sup.subprocess,"Popen") as launch:
            with self.assertRaisesRegex(setup.SetupError,"READONLY_FILESYSTEM_SCOPE"):
                sup.supervise_readonly(self.root,self.root,self.root,self.destination,**self.policy)
            launch.assert_not_called()

    def test_scope_identity_change_before_launch_or_capture_fails_closed(self):
        identity=sup._directory_identity(self.root)
        different=(identity[0],identity[1]+1)
        for count_before, expected_count in ((4,1),(8,2)):
            with self.subTest(count_before=count_before):
                values=[identity]*count_before+[different]+[identity]*3
                with patch.object(sup,"_directory_identity",side_effect=values):
                    _, count=self.run_fixture(self.fixture(self.rows(),delay=True),
                        error="READONLY_FILESYSTEM_CHANGED")
                self.assertEqual(count,expected_count)

    def test_actual_fixed_observer_uses_parent_fence(self):
        # Real local observer, no service. The low threshold here applies to
        # the observer alone and never to supervise_readonly.
        policy = self.policy | {"duration_seconds":1,"min_ram_mib":1,"min_disk_mib":1}
        p = subprocess.run(sup._fixed_child_args("observe",self.root,policy=policy),
            env={},capture_output=True,timeout=8)
        self.assertEqual(p.returncode,0)
        rows=[json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(rows[-1]["observation"],"OBSERVATION_COMPLETE")
        self.assertEqual(sup._child_entry([str(os.getpid()),"observe"]),2)

    def test_parent_loss_kills_and_reaps_only_fixture_grandchild(self):
        # The test harness itself is a Linux subreaper; no orphan is left to
        # the container's PID1. The grandchild is a harmless timed sleeper.
        root = str(Path(sup.__file__).resolve().parents[2])
        child = ("import os,sys,time;sys.path.insert(0,sys.argv[1]);"
                 "from simmer_master.ops.readonly_supervisor import _child_parent;"
                 "_child_parent(int(sys.argv[2]));print('READY',flush=True);time.sleep(5)")
        parent = ("import os,sys,subprocess;"
                  "c=subprocess.Popen([sys.executable,'-I','-c',sys.argv[1],sys.argv[2],str(os.getpid())],"
                  "stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env={});"
                  "assert c.stdout.readline()==b'READY\\n';print(c.pid,flush=True);os._exit(0)")
        harness = ("import os,sys,time,ctypes,subprocess,signal;"
                   "assert ctypes.CDLL(None,use_errno=True).prctl(36,1,0,0,0)==0;"
                   "p=subprocess.run([sys.executable,'-I','-c',sys.argv[1],sys.argv[2],sys.argv[3]],"
                   "capture_output=True,timeout=8,env={});assert p.returncode==0;"
                   "pid=int(p.stdout);r,status=os.waitpid(pid,0);"
                   "assert r==pid and os.WIFSIGNALED(status) and os.WTERMSIG(status)==signal.SIGKILL")
        p = subprocess.run([sys.executable,"-I","-c",harness,parent,child,root],
                           env={},capture_output=True,timeout=12)
        self.assertEqual(p.returncode,0,p.stderr.decode(errors="replace"))

    def test_cli_failure_does_not_claim_historical_launch_or_teardown(self):
        err=io.StringIO()
        with patch.object(sup,"supervise_readonly",side_effect=setup.SetupError("READONLY_CLEANUP_UNVERIFIED")), \
             redirect_stderr(err):
            args=["supervise-readonly-workload","--config-dir",str(self.root),"--release-dir",str(self.root),
                  "--filesystem-dir",str(self.root),"--destination",str(self.destination)]
            for k,v in self.policy.items(): args.extend(("--"+k.replace("_","-"),str(v)))
            self.assertEqual(ops.main(args),2)
        result=json.loads(err.getvalue())
        self.assertIsNone(result["service_started"])
        self.assertIsNone(result["provider_calls"])
        self.assertEqual(result["owned_children_stopped"],"NOT_VERIFIED")
        self.assertNotIn(str(self.root),err.getvalue())

    def test_interrupt_stops_both_owned_children_without_capture(self):
        real=subprocess.Popen
        started=[]
        def launch(*args,**kwargs):
            child=real(*args,**kwargs);started.append(child);return child
        def interrupted(proc, beginning, validator, *, on_sample, guard):
            on_sample()
            raise KeyboardInterrupt
        with patch.object(ops,"_setup_config",return_value=SimpleNamespace(profile=setup.UNIFIED)), \
             patch.object(setup,"_artifact",return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), \
             patch.object(sup,"_fingerprint",return_value="a"*64), \
             patch.object(sup,"_fixed_child_args",return_value=[sys.executable,"-I","-c","import time;time.sleep(20)"]), \
             patch.object(sup.subprocess,"Popen",side_effect=launch), \
             patch.object(sup.observer,"_collect",side_effect=interrupted):
            with self.assertRaises(KeyboardInterrupt):
                sup.supervise_readonly(self.root,self.root,self.root,self.destination,**self.policy)
        self.assertEqual(len(started),2)
        self.assertTrue(all(c.poll() is not None for c in started))
        self.assertFalse(self.destination.exists())

    def test_exact_child_binding_is_loopback_only(self):
        config=SimpleNamespace(profile=setup.UNIFIED,port=18763)
        app=object()
        with patch.object(sup,"_child_parent"),patch.object(ops,"_guard"), \
             patch.object(setup,"load_config",return_value=(config,"fixture-key")), \
             patch.object(sup,"_fingerprint",return_value="a"*64), \
             patch.object(setup,"_artifact",return_value="MATCHED_LOCAL_INSTALL_RECEIPT"), \
             patch.object(setup,"_assemble",return_value=(config,app,{"local_launch_ready":True})), \
             patch.object(setup.uvicorn,"run") as run:
            self.assertEqual(sup._child_entry(["1","serve",str(self.root),str(self.root),"a"*64]),0)
        run.assert_called_once_with(app,host="127.0.0.1",port=18763,proxy_headers=False,
            access_log=False,server_header=False,ws="none",timeout_keep_alive=5,
            limit_concurrency=20,log_level="warning",workers=1,reload=False)

    def test_unreaped_child_cleanup_is_unverified_and_pipe_closed(self):
        child=MagicMock();child.poll.return_value=None
        child.wait.side_effect=subprocess.TimeoutExpired("fixture-only",2)
        with self.assertRaisesRegex(setup.SetupError,"READONLY_CLEANUP_UNVERIFIED"):
            sup._stop_owned(child)
        child.terminate.assert_called_once_with()
        child.kill.assert_called_once_with()
        child.stdout.close.assert_called_once_with()

    def test_fixed_child_does_not_accept_other_program_or_pid(self):
        with self.assertRaisesRegex(setup.SetupError,"READONLY_CHILD_KIND"):
            sup._fixed_child_args("/bin/sh",self.root)
        with patch.object(sup,"_child_parent"),patch.object(ops,"_guard"), \
             patch.object(setup,"load_config") as load:
            self.assertEqual(sup._child_entry(["1","/bin/sh",str(self.root)]),2)
            load.assert_not_called()
        with patch.object(sup,"_child_parent"),patch.object(ops,"_guard"), \
             patch.object(ops,"main") as main:
            malformed=["1","observe",str(self.root),"--filesystem-dir",str(self.root)]
            # Five argument pairs, but first flag is not an allowed policy field.
            malformed.extend(["--interval-seconds","1","--max-gap-seconds","2", "--min-ram-mib","1536","--min-disk-mib","1024"])
            self.assertEqual(sup._child_entry(malformed),2)
            main.assert_not_called()

    def test_preflight_rejects_floor_and_nonunified(self):
        with patch.object(sup.subprocess,"Popen") as launch:
            with self.assertRaisesRegex(setup.SetupError,"READONLY_RESOURCE_FLOOR"):
                sup.supervise_readonly(self.root,self.root,self.root,self.destination,**(self.policy|{"min_ram_mib":1535}))
            with patch.object(ops,"_setup_config",return_value=SimpleNamespace(profile=setup.ACCOUNT)):
                with self.assertRaisesRegex(setup.SetupError,"READONLY_PROFILE_OR_RECEIPT"):
                    sup.supervise_readonly(self.root,self.root,self.root,self.destination,**self.policy)
            with patch.object(ops,"_setup_config",return_value=SimpleNamespace(profile=setup.UNIFIED)), \
                 patch.object(setup,"_artifact",return_value="RECEIPT_MISMATCH"):
                with self.assertRaisesRegex(setup.SetupError,"READONLY_PROFILE_OR_RECEIPT"):
                    sup.supervise_readonly(self.root,self.root,self.root,self.destination,**self.policy)
            launch.assert_not_called()
