import json
import unittest
from importlib.resources import files
from pathlib import Path

from jsonschema import Draft202012Validator
from simmer_master.mcp_stdio import DISPATCH


class FrozenContracts(unittest.TestCase):
    def test_exact_frozen_schemas_and_allowlist(self):
        root = Path(__file__).resolve().parents[2]
        proposed = json.loads((root / "contracts/mcp/tools-01.json").read_text())
        selected = [{k: row[k] for k in ("name", "description", "inputSchema", "outputSchema")}
                    for row in proposed if row["owner"] == "PR02" and row["pr02_discovery"] == "PROPOSED_ALLOW"]
        packed = json.loads(files("simmer_master").joinpath("pr02_tools.json").read_text(encoding="utf-8"))
        self.assertEqual(packed, selected)
        guard = json.loads((root / "contracts/mcp/EXECUTION_POLICY_V31.json").read_text())
        self.assertEqual(set(DISPATCH), set(guard["pr02"]["discovery"]))
        self.assertEqual(set(DISPATCH), {item["name"] for item in packed})
        for item in packed:
            for field in ("inputSchema", "outputSchema"):
                Draft202012Validator.check_schema(item[field])
                self.assertEqual(item[field]["type"], "object")
