"""Governance: AGENTS.md in the root is the only agent instruction file.

FU-AGENTS-01 (issue #88). Clients that follow the AGENTS.md format, Codex,
GitHub Copilot and Claude Code load a nested AGENTS.md as a local
instruction. The archived OpenClaw template must therefore never live under
an instruction file name, while its bytes stay identical so the Atlas
historical blob record keeps verifying.
"""
from pathlib import Path
import csv
import hashlib
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Exact file names that supported AI clients load as instructions.
INSTRUCTION_NAMES = {
    "agents.md", "agents.override.md", "claude.md", "claude.local.md",
    "gemini.md", ".cursorrules", ".windsurfrules", "copilot-instructions.md",
}
# Instruction directories are matched at any depth, not only in the root.
INSTRUCTION_DIRS = (".cursor/rules/", ".github/instructions/", ".claude/")

# Case-insensitive collisions that cannot be renamed because their path is
# bound by provenance manifests (DOCUMENTATION_MANIFEST.csv and others).
# They are documented in AGENTS.md (par. 0.2) as a residual limit.
CASE_ONLY_EXCEPTIONS = {"docs_acquired/Agents.md"}

TEMPLATE = "docs/openclaw-templates/openclaw-workspace-AGENTS.template.md"
TEMPLATE_BLOB = "7b2aaa392b4b4214127d4002b34c43507713aa65"
TEMPLATE_SHA256 = "a314649e2c6efd4e72c1d7c2a478b6f8128caf62aede89fbdd4f736b7a6e280d"


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True,
                         capture_output=True).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p and not p.startswith("build/")]


def instruction_files(paths):
    found = []
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        nested = any(path.startswith(d) or "/" + d in path for d in INSTRUCTION_DIRS)
        if name.lower() in INSTRUCTION_NAMES or nested:
            found.append(path)
    return found


class TestAgentInstructionFiles(unittest.TestCase):
    def test_root_agents_md_is_the_only_instruction_file(self):
        found = set(instruction_files(tracked_files()))
        exact = {p for p in found if p not in CASE_ONLY_EXCEPTIONS}
        self.assertEqual(exact, {"AGENTS.md"})

    def test_case_only_exceptions_are_still_bound_by_provenance(self):
        # An exception is acceptable only while a manifest pins its path; a
        # stale allowlist entry would hide a new instruction file.
        with open(ROOT / "DOCUMENTATION_MANIFEST.csv", encoding="utf-8", newline="") as f:
            pinned = {row["verified_repo_path"] for row in csv.DictReader(f)}
        for path in CASE_ONLY_EXCEPTIONS:
            self.assertTrue((ROOT / path).is_file(), path)
            self.assertIn(path, pinned)
            self.assertNotEqual(path.rsplit("/", 1)[-1], "AGENTS.md")

    def test_detector_flags_nested_and_tool_specific_files(self):
        sample = ["AGENTS.md", "docs/AGENTS.md", "x/CLAUDE.md", "GEMINI.md",
                  ".github/copilot-instructions.md", ".cursor/rules/a.mdc",
                  ".github/instructions/a.instructions.md", "pkg/.cursor/rules/b.mdc",
                  "pkg/.claude/settings.json", "docs/readme.md", "x/my.cursor/rules.md",
                  TEMPLATE]
        self.assertEqual(instruction_files(sample), sample[:9])

    def test_openclaw_template_is_preserved_byte_for_byte(self):
        data = (ROOT / TEMPLATE).read_bytes()
        blob = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        self.assertEqual(blob, TEMPLATE_BLOB)
        self.assertEqual(hashlib.sha256(data).hexdigest(), TEMPLATE_SHA256)
        self.assertFalse((ROOT / "docs/AGENTS.md").exists())

    def test_atlas_manifest_still_records_the_historical_path(self):
        # The integrity record is historical: it keeps the Atlas-era path and
        # is verified by blob SHA, so the move must not touch it.
        rows = (ROOT / "ATLAS_TREE_INTEGRITY.csv").read_text(encoding="utf-8")
        self.assertIn(f"docs/AGENTS.md,7788,{TEMPLATE_BLOB},{TEMPLATE_SHA256}", rows)

    def test_root_agents_md_declares_the_template_non_binding(self):
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(TEMPLATE, text)
        self.assertRegex(text, re.compile(r"non (?:è|sono) (?:una fonte di governance|istruzioni)", re.I))


if __name__ == "__main__":
    unittest.main()
