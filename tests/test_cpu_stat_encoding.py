"""Synthetic neutral parser checks; never opens /proc or imports the product."""
import ast
import types
import unittest
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[1]/"src/simmer_master/ops/cpu_observation.py"

class SetupError(RuntimeError): pass

def parser():
    tree=ast.parse(SOURCE.read_text())
    selected=[n for n in tree.body if isinstance(n,ast.FunctionDef)
              and n.name in {"parse_cpu","_delta"}]
    constants=[n for n in tree.body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name) and t.id in {"_MAX_STAT","_MAX_COUNTER"}
                       for t in n.targets)]
    assert len(selected)==2 and len(constants)==2
    env={"setup":types.SimpleNamespace(SetupError=SetupError)}
    exec(compile(ast.Module(body=constants+selected,type_ignores=[]),str(SOURCE),"exec"),env)
    return env

class TestCPUStatEncoding(unittest.TestCase):
    def setUp(self):
        self.env=parser()
        self.parse=self.env["parse_cpu"]

    def test_valid_space_lf_tabs(self):
        for raw in (b"cpu 1 2 3 4 5 6 7 8\n",
                    b"cpu  1\t2 3 4 5 6 7 8\ncpu0 999\nintr 3\n",
                    b"cpu 1 2 3 4 5 6 7 8"):
            with self.subTest(raw=raw):
                self.assertEqual(self.parse(raw),(1,2,3,4,5,6,7,8))

    def test_no_hidden_control_delimiters(self):
        for value in (0,1,7,8,11,12,13,27,31,127,128,255):
            with self.subTest(value=value),self.assertRaisesRegex(SetupError,"^CPU_STAT_INVALID$"):
                self.parse(b"cpu 1 2 3 4 5 6 7"+bytes([value])+b"8\n")

    def test_nonaggregate_corrupt_record_fails_closed(self):
        for raw in (b"cpu 1 2 3 4 5 6 7 8\nx\x00\n",
                    b"cpu 1 2 3 4 5 6 7 8\rcpu0 9\n",
                    b"cpu 1 2 3 4 5 6 7 8\nother\xff\n"):
            with self.subTest(raw=raw),self.assertRaisesRegex(SetupError,"^CPU_STAT_INVALID$"):
                self.parse(raw)

    def test_existing_counter_denials(self):
        for raw in (b"",b"cpu0 1 2 3 4 5 6 7 8",b"cpu 1 2 3 4 5 6 7",
                    b"cpu 1 2 3 4 5 6 7 8\ncpu 1 2 3 4 5 6 7 8",
                    b"cpu 1 2 3 -4 5 6 7 8",b"cpu 1 2 3 4 5 6 7 8 2",
                    b"cpu 1 2 3 4 5 6 7 8 1 3",b"cpu 18446744073709551616 0 0 0 0 0 0 0",
                    b"cpu 1 2 3 4 5 6 7 8 0 0 0"):
            with self.subTest(raw=raw),self.assertRaises(SetupError):
                self.parse(raw)

    def test_delta_preserved(self):
        delta,total=self.env["_delta"]((10,20,30,40,50,60,70,80,3,4),
                                         (20,22,33,60,55,61,72,87,9,5))
        self.assertEqual((total,delta[8:]),(50,(6,1)))

if __name__=="__main__":
    unittest.main()
