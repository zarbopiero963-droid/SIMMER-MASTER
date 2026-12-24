"""The bundle workflow stays manual, main-only and without secrets; the script refuses a dirty tree."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/private-setup-bundle.yml"
SCRIPT = ROOT / "ops/portable/build-setup-bundle.sh"


class PrivateSetupBundleTests(unittest.TestCase):
    def test_workflow_is_manual_main_only_and_read_only(self):
        text = "\n".join(line for line in WORKFLOW.read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith("#"))
        self.assertIn("\non:\n  workflow_dispatch:\npermissions:\n  contents: read\nconcurrency:", text)
        self.assertEqual(text.count("permissions:"), 1)
        self.assertIn("    if: github.ref == 'refs/heads/main'\n", text)
        self.assertIn("          persist-credentials: false\n", text)
        self.assertNotRegex(text, r"secrets|inputs|write|environment:|github\.token|GITHUB_TOKEN|gh release|docker")
        uses = re.findall(r"uses: (\S+)", text)
        self.assertEqual(len(uses), 3)
        for action in uses:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40}$")

    @unittest.skipUnless(os.name == "posix" and shutil.which("git") and shutil.which("bash"), "needs git and bash")
    def test_script_refuses_changed_checkout_before_any_download(self):
        with tempfile.TemporaryDirectory() as folder:
            repo, out = Path(folder, "repo"), Path(folder, "out")
            env = {"PATH": os.environ["PATH"], "HOME": folder, "GIT_CONFIG_NOSYSTEM": "1"}
            subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
            (repo / "extra.txt").write_text("not committed")
            run = subprocess.run(["bash", str(SCRIPT), str(out)], cwd=repo, env=env, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual((run.stdout, run.stderr.strip(), out.exists()), ("", "CHECKOUT_NOT_CLEAN", False))


if __name__ == "__main__":
    unittest.main()
