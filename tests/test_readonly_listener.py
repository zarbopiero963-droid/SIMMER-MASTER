"""Synthetic local-only listener metadata tests. No HTTP or provider."""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import patch, MagicMock

from simmer_master.ops import readonly_listener as listener, product_ops as ops, product_setup as setup


class ListenerTests(unittest.TestCase):
    def row(self, addr=None, state="0A", inode=12):
        return f"  0: {addr or listener._IPV4_LOOPBACK + ':4321'} 00000000:0000 {state} 0 0 0 1000 0 {inode}\n"

    def table(self, *rows):
        return ("sl local_address rem_address st tx_queue rx_queue tr uid timeout inode\n" + "".join(rows)).encode()

    def test_exact_listener_requires_inode_port_address_state(self):
        row = self.row()
        self.assertEqual(listener._matching_listener(self.table(row), {12}, 0x4321), 12)
        for table, owned, port in [
            (self.table(row), {13}, 0x4321),
            (self.table(row), {12}, 0x4322),
            (self.table(self.row("00000000:4321")), {12}, 0x4321),
            (self.table(self.row(state="01")), {12}, 0x4321),
            (self.table(row.replace("00000000:0000", "0100007F:0001")), {12}, 0x4321),
            (self.table(row, row), {12}, 0x4321),
            (self.table(row) + b"bad\n", {12}, 0x4321),
        ]:
            with self.subTest(table=table, owned=owned, port=port), self.assertRaises(ValueError):
                listener._matching_listener(table, owned, port)

    def test_rejects_identity_change_and_missing_fd(self):
        child = MagicMock(pid=123)
        child.poll.return_value = None
        row = self.table(self.row())
        for identities, sockets in [
            ([(1, "net:[1]"), (2, "net:[1]"), (2, "net:[1]")], [{12}] * 4),
            ([(1, "net:[1]")] * 3, [{12}, set()]),
            ([(1, "net:[1]")] * 3, [{12}] * 2 + [{13}]),
        ]:
            with patch.object(listener.os, "open", return_value=99), patch.object(listener.os, "close"), \
                 patch.object(listener, "_identity", side_effect=identities), \
                 patch.object(listener, "_owned_sockets", side_effect=sockets), \
                 patch.object(listener, "_read", return_value=row):
                with self.assertRaisesRegex(setup.SetupError, "^READONLY_LISTENER_UNVERIFIED$"):
                    listener.observe_owned_listener(child, 0x4321)

    def test_bounded_reads_and_rows(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root,"fixture"),"wb") as file:
                file.write(b"abcde")
            fd = os.open(root,os.O_RDONLY | os.O_DIRECTORY)
            try:
                self.assertEqual(listener._read(fd,"fixture",5),b"abcde")
                with self.assertRaises(ValueError):
                    listener._read(fd,"fixture",4)
            finally:
                os.close(fd)
        with patch.object(listener,"_MAX_ROWS",1), self.assertRaises(ValueError):
            listener._matching_listener(self.table(self.row(),self.row(inode=13)),{12},0x4321)

    def test_descriptor_cap(self):
        entries = MagicMock()
        entries.__enter__.return_value = [MagicMock(name="1"), MagicMock(name="2")]
        entries.__enter__.return_value[0].name = "1"
        entries.__enter__.return_value[1].name = "2"
        with patch.object(listener,"_MAX_FDS",1), patch.object(listener.os,"open",return_value=9), \
             patch.object(listener.os,"close"), patch.object(listener.os,"scandir",return_value=entries), \
             patch.object(listener.os,"readlink",return_value="socket:[12]"):
            with self.assertRaises(ValueError):
                listener._owned_sockets(8)

    @unittest.skipUnless(sys.platform == "linux", "Linux procfs only")
    def test_real_synthetic_owned_child_loopback(self):
        script = ("import socket,time; s=socket.socket();s.bind(('127.0.0.1',0));"
                  "s.listen(1);print(s.getsockname()[1],flush=True);time.sleep(20)")
        p = subprocess.Popen([sys.executable, "-I", "-c", script],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={})
        try:
            import select
            self.assertTrue(select.select([p.stdout], [], [], 5)[0])
            line = p.stdout.readline()
            if not line:
                self.skipTest("local synthetic socket unavailable")
            port = int(line)
            self.assertEqual(listener.observe_owned_listener(p, port),
                             "OWN_CHILD_LOOPBACK_LISTENER_OBSERVED")
            with self.assertRaisesRegex(setup.SetupError, "^READONLY_LISTENER_UNVERIFIED$"):
                listener.observe_owned_listener(p, 1024 if port != 1024 else 1025)
            # A second owned synthetic child shares the namespace but not the socket.
            other = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(20)"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={})
            try:
                with self.assertRaisesRegex(setup.SetupError, "^READONLY_LISTENER_UNVERIFIED$"):
                    listener.observe_owned_listener(other, port)
            finally:
                if other.poll() is None:
                    other.kill()
                    other.wait(timeout=3)
            p.terminate()
            p.wait(timeout=3)
            with self.assertRaisesRegex(setup.SetupError, "^READONLY_LISTENER_UNVERIFIED$"):
                listener.observe_owned_listener(p, port)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=3)
            p.stdout.close()
            p.stderr.close()

    def test_cli_explicit_flag(self):
        args = ["supervise-readonly-workload", "--config-dir", "/private/config",
                "--release-dir", "/private/release", "--filesystem-dir", "/private/fs",
                "--destination", "/private/new", "--duration-seconds", "2",
                "--interval-seconds", "1", "--max-gap-seconds", "3",
                "--min-ram-mib", "1536", "--min-disk-mib", "1024"]
        with patch("simmer_master.ops.readonly_supervisor.supervise_readonly",
                   return_value={"local_listener_observation": "OWN_CHILD_LOOPBACK_LISTENER_OBSERVED",
                                 "service_readiness": "NOT_VERIFIED",
                                 "h24": "NOT_RUN"}) as fn, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ops.main(args + ["--observe-local-listener"]), 0)
            self.assertTrue(fn.call_args.kwargs["observe_local_listener"])
            self.assertEqual(ops.main(args), 0)
            self.assertNotIn("observe_local_listener", fn.call_args.kwargs)
