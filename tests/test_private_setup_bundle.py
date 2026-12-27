"""The bundle workflow stays manual, main-only and without secrets; the script refuses a dirty tree."""
from pathlib import Path
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/private-setup-bundle.yml"
SCRIPT = ROOT / "ops/portable/build-setup-bundle.sh"

# The whole file. "shell: bash" matters: it is what turns on pipefail for the tee.
EXPECTED = r"""name: Private setup bundle (manual)
# Builds the sealed wheelhouse that `simmer-master-setup` needs before any local
# check. Manual, main only, no secret, no release, no tag, no deployment.
on:
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: private-setup-bundle
  cancel-in-progress: false
jobs:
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
          python-version: '3.11'  # the owner's host; compiled wheels fit one minor version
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
. "${0%/*}/config"
for key in CONFIG LEAK PIP_INDEX_URL PIP_EXTRA_INDEX_URL PIP_FIND_LINKS PIP_TRUSTED_HOST PIP_CERT PYTHONPATH PYTHONHOME HTTPS_PROXY ALL_PROXY SYNTHETIC_CREDENTIAL XDG_CONFIG_HOME; do
  if [[ -v "$key" ]]; then echo INHERITED_BUILD_VARIABLE >&2; exit 7; fi
done
if [[ "${PIP_CONFIG_FILE:-}" != /dev/null ]]; then echo BUILD_CONFIG_NOT_DISABLED >&2; exit 7; fi
echo "$HOME|$PIP_CONFIG_FILE" >> "$LOG.env"
case "$*" in
  *"pip wheel"*) step=wheel;;
  *seal.py*) step=seal;;
  *install.py*) step=install;;
  *) step=verify;;
esac
echo $step >> "$LOG"
echo "$*" >> "$LOG.args"
[ $step != verify ] || exec "$PYTHON" "$@"
[ $step != "$FAIL" ] || exit 3
[ $step != wheel ] || touch "${@: -1}/fake.whl"
[ $step != seal ] || echo digest
if [ $step = install ]; then
  bin="${@: -1}/venv/bin"
  mkdir -p "$bin"
  cp "$SETUP" "$bin/simmer-master-setup"
  chmod +x "$bin/simmer-master-setup"
fi
"""
REPORT = {"artifact": "MATCHED_LOCAL_INSTALL_RECEIPT", "descriptor_check": "PASS", "provider_calls": 0,
          "local_launch_ready": False}


def git_env(home, **extra):
    """No inherited GIT_DIR, hooks, signing or user configuration: git stays inside the temporary folder."""
    return {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", **extra}


class PrivateSetupBundleTests(unittest.TestCase):
    def test_workflow_is_manual_main_only_and_read_only(self):
        # Any added trigger, permission, step, condition or tolerated failure must be a deliberate change here.
        self.assertEqual(WORKFLOW.read_text(encoding="utf-8"), EXPECTED)
        self.assertNotRegex(EXPECTED, r"secrets\.|inputs|: write|environment:|github\.token|GITHUB_TOKEN|gh release|docker")

    @unittest.skipUnless(os.name == "posix" and shutil.which("git") and shutil.which("bash"), "needs git and bash")
    def test_script_refuses_changed_checkout_before_any_download(self):
        with tempfile.TemporaryDirectory() as folder:
            repo, out = Path(folder, "repo"), Path(folder, "out")
            env = git_env(folder)
            subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
            (repo / "extra.txt").write_text("not committed")
            run = subprocess.run(["bash", str(SCRIPT), str(out)], cwd=repo, env=env, capture_output=True, text=True, timeout=30)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual((run.stdout, run.stderr.strip(), out.exists()), ("", "CHECKOUT_NOT_CLEAN", False))

    def configure(self, tools, log, fail, report):
        q = shlex.quote
        (tools / "config").write_text(f"FAIL={fail}\nLOG={q(str(log))}\nPYTHON={q(sys.executable)}\nSETUP={q(str(tools / 'setup'))}\n")
        if fail == "verify":
            report = report | {"provider_calls": 1}
        (tools / "setup").write_text(
            f"#!/bin/bash\necho setup >> {q(str(log))}\necho \"setup $*\" >> {q(str(log) + '.args')}\n"
            "env | grep ^LEAK= >&2 && exit 9\n"
            + ("echo FIXED_CODE >&2\nexit 2\n" if fail == "setup" else f"echo {q(json.dumps(report))}\n"))

    def script(self, folder, *args, tools="", **env):
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=folder, capture_output=True, text=True, timeout=60,
                              env=git_env(folder, PATH=tools + os.environ["PATH"], **env))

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
            subprocess.run([*git, "init", "-q"], check=True, env=git_env(folder))
            (repo / "marker.txt").write_text("committed")
            (repo / ".gitignore").write_text("ignored.txt\n")
            (repo / "ignored.txt").write_text("only in the checkout")
            subprocess.run([*git, "add", "marker.txt", ".gitignore"], check=True, env=git_env(folder))
            subprocess.run([*git, "commit", "-q", "-m", "x"], check=True, env=git_env(folder))
            index = repo / ".git/index"
            good = index.read_bytes()
            index.write_bytes(b"broken")
            run = self.script(repo, folder + "/broken-index")
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(Path(folder, "broken-index").exists())
            index.write_bytes(good)
            commit = subprocess.run([*git, "rev-parse", "HEAD"], check=True, env=git_env(folder), capture_output=True, text=True).stdout.strip()
            # A stand-in python: records each step, creates the setup command, fails where asked.
            fake = tools / "python"
            fake.write_text(FAKE)
            fake.chmod(0o755)
            steps = ["wheel", "seal", "install", "setup", "verify"]
            for index, step in enumerate([*steps, "none"]):
                with self.subTest(step=step):
                    out = Path(folder, "out-" + step)
                    log = Path(folder, "log-" + step)
                    self.configure(tools, log, step, REPORT)
                    run = self.script(repo, str(out), tools=str(tools) + ":", CONFIG=str(tools / "config"), LEAK="1",
                                      PIP_INDEX_URL="https://synthetic.invalid/simple",
                                      PIP_EXTRA_INDEX_URL="https://synthetic.invalid/extra",
                                      PIP_FIND_LINKS="/synthetic-links", PIP_TRUSTED_HOST="synthetic.invalid",
                                      PIP_CERT="/synthetic-cert", PYTHONPATH="/synthetic-python",
                                      PYTHONHOME="/synthetic-home", HTTPS_PROXY="http://synthetic.invalid",
                                      ALL_PROXY="http://synthetic.invalid", SYNTHETIC_CREDENTIAL="fixture-only",
                                      XDG_CONFIG_HOME="/synthetic-config")
                    self.assertTrue(log.exists(), run.stderr)
                    self.assertEqual(log.read_text().split(), steps[:index + 1])
                    self.assertEqual(run.returncode == 0, step == "none", run.stderr)
                    self.assertEqual(run.stdout, f"commit={commit}\nmanifest_sha256=digest\nwheels=1\n" if step == "none" else "")
                    self.assertEqual("FIXED_CODE" in run.stderr, step == "setup")
            # Built from the commit, not the checkout.
            self.assertEqual(sorted(p.name for p in (out / "source").iterdir()), [".gitignore", "marker.txt"])
            self.assertEqual(out.stat().st_mode & 0o777, 0o700)
            args = Path(str(log) + ".args").read_text()
            self.assertIn(f"-I -m pip wheel --isolated --no-input --keyring-provider disabled --no-cache-dir --quiet --disable-pip-version-check --index-url https://pypi.org/simple {out}/source --wheel-dir {out}/bundle/wheels\n", args)
            self.assertIn(f"-E -s -B {out}/source/ops/portable/seal.py {out}/bundle\n", args)
            self.assertIn(f"-I - {out}/check.json\n", args)
            self.assertEqual(Path(str(log) + ".env").read_text().splitlines(), [f"{out}|/dev/null"] * 4)
            self.assertIn(f"-E -s -B {out}/source/ops/portable/install.py {out}/bundle digest {out}/release\n", args)
            self.assertIn(f"setup --check-public-profile SX_MAINNET_PUBLIC --release-dir {out}/release --artifact-sha256 digest\n", args)
            for wrong in ({"artifact": "RECEIPT_MISMATCH"}, {"descriptor_check": "FAIL"}, {"local_launch_ready": True}):
                self.configure(tools, Path(folder, "log-wrong"), "none", REPORT | wrong)
                run = self.script(repo, str(Path(folder, "wrong-" + next(iter(wrong)))), tools=str(tools) + ":", CONFIG=str(tools / "config"))
                self.assertNotEqual(run.returncode, 0, wrong)
                self.assertEqual(run.stdout, "")
            self.configure(tools, log, "none", REPORT)
            before = log.read_text()
            self.assertNotEqual(self.script(repo, str(out), tools=str(tools) + ":", CONFIG=str(tools / "config")).returncode, 0)
            self.assertEqual(log.read_text(), before)  # an existing destination is never reused

    @unittest.skipUnless(os.name == "posix" and shutil.which("git") and shutil.which("bash"), "needs git and bash")
    def test_these_tests_never_touch_a_repository_named_by_the_environment(self):
        with tempfile.TemporaryDirectory(prefix="with space ") as folder:
            other = Path(folder, "other")
            # Spelled out: a broken git_env must not let this preparation write elsewhere.
            safe = {"PATH": os.environ["PATH"], "HOME": folder, "GIT_CONFIG_NOSYSTEM": "1"}
            subprocess.run(["git", "init", "-q", str(other)], check=True, env=safe)
            (other / "staged.txt").write_text("someone's work")
            subprocess.run(["git", "-C", str(other), "add", "staged.txt"], check=True, env=safe)
            Path(folder, "config").write_text("[commit]\n gpgsign = true\n[core]\n hooksPath = /nonexistent\n")

            def state():
                return {str(p.relative_to(other)): p.read_bytes() for p in other.rglob("*") if p.is_file()}

            before = state()
            hostile = {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other), "GIT_INDEX_FILE": str(other / ".git/index"),
                       "GIT_CONFIG_GLOBAL": str(Path(folder, "config")), "TMPDIR": folder}
            names = ["test_script_refuses_changed_checkout_before_any_download",
                     "test_script_stops_on_relative_path_failing_git_and_every_failing_step"]
            run = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), *("PrivateSetupBundleTests." + n for n in names)],
                                 env=os.environ | hostile, capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr[-2000:])
            self.assertIn("Ran 2 tests", run.stderr)
            self.assertEqual(state(), before)


if __name__ == "__main__":
    unittest.main()
