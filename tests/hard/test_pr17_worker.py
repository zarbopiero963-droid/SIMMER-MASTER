from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.ops.replay_worker import Job, ReplayWorker
from simmer_master.ops.rollback import snapshot, restore

ART = "1"*64
NEXT = "2"*64
PLAN = "3"*64
JOBS = {"alpha":Job(60,"pr14-synthetic-v1"),"beta":Job(60,"pr17-synthetic-v2")}
BASE = Path(__file__).absolute().parents[2]


def private(root, name):
    out = Path(root,name)
    out.mkdir(mode=0o700)
    return out


class WorkerTests(unittest.TestCase):
    def test_atomic_slot_concurrent_restarts_and_durable_pause(self):
        with tempfile.TemporaryDirectory() as d:
            root = private(d,"State with spaces")
            worker = ReplayWorker(root,create=True)
            self.assertTrue(worker.status()["paused"])
            worker.resume(PLAN,ART)
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(lambda _: ReplayWorker(root).step(PLAN,JOBS,ART,180),range(12)))
            self.assertEqual(results.count("progress"),1)
            self.assertEqual(worker.status()["total"],2)
            with worker.connect() as db:
                self.assertEqual(db.execute("SELECT count(DISTINCT digest) FROM schedule").fetchone(),(2,))
            self.assertEqual(worker.step(PLAN,JOBS,ART,179),"clock-paused")
            self.assertTrue(ReplayWorker(root).status()["paused"])
            with self.assertRaises(ValueError):
                worker.resume(PLAN,NEXT)
            worker.resume(PLAN,ART)
            self.assertEqual(worker.step(PLAN,JOBS,ART,240),"progress")
            worker.pause()
            self.assertEqual(worker.step(PLAN,JOBS,ART,300),"paused")
            self.assertEqual(worker.status()["total"],4)

    def test_snapshot_digest_full_receipt_check_and_restore(self):
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as d:
            src = ReplayWorker(private(d,"source"),create=True)
            backup, dst = private(d,"backup"), private(d,"restore")
            src.resume(PLAN,ART)
            src.step(PLAN,JOBS,ART,180)
            with self.assertRaises(ValueError):
                snapshot(src,backup)
            src.pause()
            file,sha = snapshot(src,backup)
            for incorrect in (NEXT,):
                with self.assertRaises(ValueError):
                    restore(src,file,incorrect,dst,NEXT)
                self.assertEqual(list(dst.iterdir()),[])
            restored = restore(src,file,sha,dst,NEXT)
            self.assertTrue(src.status()["paused"])
            self.assertTrue(restored.status()["paused"])
            self.assertEqual(restored.status()["total"],2)
            self.assertEqual(restored.status()["last_slot"],180)
            with self.assertRaises(ValueError):
                restore(src,file,sha,dst,NEXT)
            restored.resume(PLAN,NEXT)
            self.assertEqual(restored.step(PLAN,JOBS,NEXT,180),"idle")
            src.resume(PLAN,ART)
            src.step(PLAN,JOBS,ART,240)
            src.pause()
            with self.assertRaisesRegex(ValueError,"stale"):
                restore(src,file,sha,private(d,"stale"),NEXT)
        self.assertLess(time.monotonic()-started,60)

    def test_native_process_kill_restart_and_windows_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            root = private(d,"Private state with spaces")
            plan = Path(d,"Offline manifest.json")
            plan.write_text(json.dumps({"version":1,"mode":"offline_replay",
                "jobs":[{"job_id":"alpha","interval_sec":86400,"dataset_ref":"pr14-synthetic-v1"}]}),encoding="utf-8")
            cmd=[sys.executable,"-m","simmer_master.ops.cli","--state-dir",str(root)]
            opts=["--manifest",str(plan),"--artifact-sha256",ART]
            subprocess.run([*cmd,"init"],check=True,timeout=15)
            subprocess.run([*cmd,"resume",*opts],check=True,timeout=15)
            with subprocess.Popen([*cmd,"run",*opts]) as proc:
                deadline = time.monotonic()+15
                while ReplayWorker(root).status()["total"] == 0:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        proc.kill()
                        self.fail("Native worker never recorded the fixture")
                    time.sleep(.05)
                proc.kill()
                self.assertNotEqual(proc.wait(timeout=10),0)
            first = ReplayWorker(root).status()
            command=[*cmd,"run",*opts,"--once"]
            if os.name == "nt":
                pwsh=shutil.which("pwsh")
                self.assertIsNotNone(pwsh)
                command=[pwsh,"-NoProfile","-NonInteractive","-File",str(BASE/"ops/windows/Run-OfflineReplay.ps1"),
                         "-Python",sys.executable,"-StateDir",str(root),"-Manifest",str(plan),"-ArtifactSha256",ART,"-Once"]
            subprocess.run(command,check=True,timeout=30)
            final = ReplayWorker(root).status()
            self.assertGreaterEqual(final["heartbeat"],first["heartbeat"])
            self.assertEqual(final["total"],1 if final["last_slot"]==first["last_slot"] else 2)
            if os.name != "nt":
                import socket
                target=Path(d,"notify.sock")
                try:
                    sock = socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
                except PermissionError:
                    if os.environ.get("SIMMER_PR17_REQUIRE_NOTIFY") == "1":
                        raise
                    return
                with sock as receiver:
                    receiver.bind(str(target))
                    receiver.settimeout(10)
                    nenv = {**os.environ, "NOTIFY_SOCKET": str(target)}
                    if os.environ.get("SIMMER_PR17_REQUIRE_NOTIFY") == "1":
                        with subprocess.Popen([*cmd,"run",*opts],env=nenv) as notified:
                            try:
                                self.assertTrue(receiver.recv(1024).startswith(b"READY=1\n"))
                                self.assertTrue(receiver.recv(1024).startswith(b"WATCHDOG=1\n"))
                                notified.terminate()
                                self.assertEqual(receiver.recv(1024),b"STOPPING=1")
                                self.assertEqual(notified.wait(timeout=10),0)
                            finally:
                                if notified.poll() is None:
                                    notified.kill()
                    else:
                        subprocess.run(command,check=True,timeout=15,env=nenv)
                        self.assertTrue(receiver.recv(1024).startswith(b"READY=1\n"))
                        self.assertEqual(receiver.recv(1024),b"STOPPING=1")


    def test_hard_exit_rolls_back_uncommitted_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root = private(d,"local")
            worker = ReplayWorker(root,create=True)
            worker.resume(PLAN,ART)
            code = ("from simmer_master.ops.replay_worker import Job, ReplayWorker;"
                    "import sys,os;"
                    "ctx=ReplayWorker(sys.argv[1]).connect(write=True);db=ctx.__enter__();"
                    "db.execute('PRAGMA cache_size=2');"
                    "db.executemany('INSERT INTO schedule VALUES(?,?,?)',"
                    "[(\"fixture\",n,\"a\"*64) for n in range(1,1500)]);os._exit(79)")
            proc = subprocess.run([sys.executable,"-c",code,str(root)],timeout=15)
            self.assertEqual(proc.returncode,79)
            recovered = ReplayWorker(root,recover=True)
            self.assertEqual(recovered.status()["total"],0)
            recovered.step(PLAN,JOBS,ART,180)
            self.assertEqual(recovered.status()["total"],2)

    @unittest.skipIf(os.name=="nt","STDIO owner profile is separately qualified in Linux CI")
    def test_local_mcp_status_read_only_and_typed(self):
        with tempfile.TemporaryDirectory() as d:
            root = private(d,"state")
            w = ReplayWorker(root,create=True)
            w.resume(PLAN,ART)
            w.step(PLAN,JOBS,ART,180)
            params=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
                    "--evidence-dir",str(Path(d,"evidence")),"--build-sha","1"*40,"--offline-status-dir",str(root)],
                    env={k:v for k,v in os.environ.items() if k in {"PYTHONPATH","PATH","SYSTEMROOT"}})
            async def check():
                with anyio.fail_after(15):
                    async with stdio_client(params) as (read,write):
                        async with ClientSession(read,write) as m:
                            await m.initialize()
                            names = {t.name for t in (await m.list_tools()).tools}
                            self.assertIn("sm_automation_status",names)
                            self.assertNotIn("sm_sim_order",names)
                            out=await m.call_tool("sm_automation_status",{"job_id":"alpha"})
                            self.assertFalse(out.is_error)
                            self.assertEqual(out.structured_content["provenance"],"derived")
                            fields={x["field_id"]:x["value"] for x in out.structured_content["data"]["records"][0]["fields"]}
                            self.assertEqual(fields["total"],1)
                            self.assertFalse(fields["fresh"])
                            denied=await m.call_tool("sm_automation_status",{"job_id":"missing"})
                            self.assertEqual(denied.structured_content["error"]["code"],"SCOPE_DENIED")
            anyio.run(check)
