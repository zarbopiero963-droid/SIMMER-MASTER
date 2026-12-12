"""Development artifact regressions, never official external evidence."""
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from audit.r20_candidate import wheel_proof
from audit.release_evidence import require_promotion

SOURCE = "src/simmer_master/core.py"
SCRIPT = "simmer_master-0.2.0.dist-info/entry_points.txt"
ENTRIES = """[console_scripts]
simmer-master-mcp = simmer_master.mcp_stdio:main
simmer-master-http = simmer_master.mcp.http:main
simmer-master-offline = simmer_master.ops.cli:main
"""


class CandidateTests(unittest.TestCase):
    def test_exact_wheel_members_and_promotion_blocker(self):
        def fake_git(_, operation, *args):
            if operation == "ls-tree":
                return SOURCE.encode() + b"\0"
            if operation == "show":
                return b"fixture"
            raise subprocess.CalledProcessError(1, operation)

        with tempfile.TemporaryDirectory() as work, patch("audit.r20_candidate.git", side_effect=fake_git):
            whl = Path(work, "test.whl")
            for body, extra in ((b"fixture", None), (b"other", None), (b"fixture", "simmer_master/untracked.py")):
                with ZipFile(whl, "w") as archive:
                    archive.writestr(SOURCE.removeprefix("src/"), body)
                    archive.writestr(SCRIPT, ENTRIES)
                    if extra:
                        archive.writestr(extra, "local fixture")
                if body == b"fixture" and extra is None:
                    self.assertEqual(wheel_proof(Path(work), "1" * 40, whl)["source_members"], 1)
                else:
                    with self.assertRaises(ValueError):
                        wheel_proof(Path(work), "1" * 40, whl)
        with self.assertRaises(PermissionError):
            require_promotion({"promotion_authorized": True, "authentic": {"HRM-05": "PASS"}})
