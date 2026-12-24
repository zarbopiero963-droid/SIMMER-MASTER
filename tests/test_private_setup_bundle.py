"""The bundle workflow stays manual, main-only and without secrets; the script refuses a dirty tree."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/private-setup-bundle.yml"
SCRIPT = ROOT / "ops/portable/build-setup-bundle.sh"

# "shell: bash" matters: it is what turns on pipefail for the tee.
JOB = r"""jobs:
  bundle:
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-24.04
    timeout-minutes: 12
    steps:
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803
        with:
          ref: ${{ github.sha }}
          persist-credentials: false
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065
        with:
          python-version: '3.12'
      - name: Build, seal and prove an offline install
        shell: bash
        run: bash ops/portable/build-setup-bundle.sh "$RUNNER_TEMP/setup-bundle" | tee -a "$GITHUB_STEP_SUMMARY"
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02
        with:
          name: private-setup-bundle-${{ github.sha }}
          path: ${{ runner.temp }}/setup-bundle/bundle
          retention-days: 7
          if-no-files-found: error
"""

FAKE = r"""#!/usr/bin/env bash
. "$CONFIG"
case "$*" in
  *"pip wheel"*) step=wheel;;
  *seal.py*) step=seal;;
  *install.py*) step=install;;
  *) step=verify;;
esac
echo $step >> "$LOG"
[ $step != "$FAIL" ] || exit 3
[ $step != seal ] || echo digest
if [ $step = install ]; then
  bin="${@: -1}/venv/bin"
  mkdir -p "$bin"
  printf '#!/bin/bash\necho setup >> "%s"\necho FIXED_CODE\n[ "%s" != setup ]\n' "$LOG" "$FAIL" > "$bin/simmer-master-setup"
  chmod +x "$bin/simmer-master-setup"
fi
"""


class PrivateSetupBundleTests(unittest.TestCase):
    def test_workflow_is_manual_main_only_and_read_only(self):
        text = "\n".join(line for line in WORKFLOW.read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith("#"))
        self.assertIn("\non:\n  workflow_dispatch:\npermissions:\n  contents: read\nconcurrency:", text)
        self.assertEqual(text.count("permissions:"), 1)
        self.assertIn("    if: github.ref == 'refs/heads/main'\n", text)
        self.assertIn("          persist-credentials: false\n", text)
        self.assertNotRegex(text, r"secrets|inputs|write|environment:|github\.token|GITHUB_TOKEN|gh release|docker")
        # The whole job: any added step, condition or tolerated failure must be a deliberate change here.
        self.assertEqual(text[text.index("jobs:\n"):].rstrip(), JOB.rstrip())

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

    def script(self, folder, *args, tools="", **env):
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=folder, capture_output=True, text=True, timeout=60,
                              env={"PATH": tools + os.environ["PATH"], "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1", **env})

    @unittest.skipUnless(os.name == "posix" and shutil.which("git") and shutil.which("bash"), "needs git and bash")
    def test_script_stops_on_relative_path_failing_git_and_every_failing_step(self):
        with tempfile.TemporaryDirectory() as folder:
            repo, tools = Path(folder, "repo"), Path(folder, "tools")
            repo.mkdir()
            tools.mkdir()
            run = self.script(repo, "relative")
            self.assertEqual((run.returncode, run.stdout, run.stderr.strip()), (1, "", "ABSOLUTE_PATH_REQUIRED"))
            run = self.script(repo, folder + "/no-git", GIT_CEILING_DIRECTORIES=folder)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(Path(folder, "no-git").exists())
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(repo)]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
            # A stand-in python: records each step, creates the setup command, fails where asked.
            fake = tools / "python"
            fake.write_text(FAKE)
            fake.chmod(0o755)
            steps = ["wheel", "seal", "install", "setup", "verify"]
            for index, step in enumerate([*steps, "none"]):
                with self.subTest(step=step):
                    out = Path(folder, "out-" + step)
                    log = Path(folder, "log-" + step)
                    (tools / "config").write_text(f"FAIL={step}\nLOG={log}\n")
                    run = self.script(repo, str(out), tools=str(tools) + ":", CONFIG=str(tools / "config"))
                    self.assertEqual(log.read_text().split(), steps[:index + 1])
                    self.assertEqual(run.returncode == 0, step == "none", run.stderr)
                    self.assertEqual("manifest_sha256=" in run.stdout, step == "none")
                    self.assertEqual("FIXED_CODE" in run.stderr, step == "setup")
            before = log.read_text()
            self.assertNotEqual(self.script(repo, str(out), tools=str(tools) + ":", CONFIG=str(tools / "config")).returncode, 0)
            self.assertEqual(log.read_text(), before)  # an existing destination is never reused


if __name__ == "__main__":
    unittest.main()
