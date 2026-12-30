"""Pure synthetic listener table parsing. No procfs, socket or child process."""
import ast
import re
import unittest
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[1]/"src/simmer_master/ops/readonly_listener.py"
HEADER=b"sl local_address rem_address st tx_queue rx_queue tr uid timeout inode\n"

def load_parser():
    tree=ast.parse(SOURCE.read_text())
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)
              and n.name=="_matching_listener")
    env={"re":re,"_MAX_ROWS":8192,"_IPV4_LOOPBACK":"0100007F"}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),"exec"),env)
    return env["_matching_listener"]

def row(inode=b"12",state=b"0A",local=b"0100007F:4321",remote=b"00000000:0000"):
    return b" 0: "+local+b" "+remote+b" "+state+b" 0 0 0 1000 0 "+inode+b"\n"

class TestListenerEncoding(unittest.TestCase):
    def setUp(self):
        self.parse=load_parser()

    def test_valid_table_and_normal_delimiters(self):
        for raw in (HEADER+row(),HEADER+row().rstrip(b"\n"),
                    HEADER+row().replace(b" ",b"\t"),
                    HEADER+row(b"0",state=b"06")+row()):
            with self.subTest(raw=raw):
                self.assertEqual(self.parse(raw,{12},0x4321),12)

    def test_noncanonical_inode_does_not_match(self):
        for value in (b"+12",b"1_2",b"012",b"-12",b"1"*21,b"1a"):
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.parse(HEADER+row(value),{12},0x4321)

    def test_hidden_control_bytes_refused(self):
        for value in (0,1,7,8,11,12,13,27,31,127,128,255):
            bad=row().rstrip(b"\n")+bytes([value])+b"\n"
            with self.subTest(value=value),self.assertRaises(ValueError):
                self.parse(HEADER+bad,{12},0x4321)

    def test_unrelated_malformed_row_refused(self):
        for bad in (row(b"+13",state=b"01"),row(b"1_3",state=b"01"),
                    row(b"13",state=b"01").replace(b" 0A ",b"\x00 0A ")+b"\x0b"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.parse(HEADER+bad+row(),{12},0x4321)

    def test_existing_boundary_denials(self):
        for raw,owned,port in [(HEADER+row(),{13},0x4321),
                (HEADER+row(),{12},0x4322),(HEADER+row(local=b"00000000:4321"),{12},0x4321),
                (HEADER+row(state=b"01"),{12},0x4321),
                (HEADER+row(remote=b"0100007F:0001"),{12},0x4321),
                (HEADER+row()+row(),{12},0x4321),(HEADER+row()+b"bad\n",{12},0x4321)]:
            with self.subTest(raw=raw,owned=owned,port=port),self.assertRaises(ValueError):
                self.parse(raw,owned,port)

if __name__=="__main__":
    unittest.main()
