"""Install and exercise an offline wheelhouse in a fresh private directory."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from install import install

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("manifest_sha256")
    opt = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="simmer-r26-") as work:
        root = Path(work)
        target = root / "release"
        install(opt.bundle.resolve(strict=True), opt.manifest_sha256, target)
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA") if k in os.environ}
        env["SIMMER_MCP_ALLOW_LIVE"] = "false"
        python = target / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        state, backup, restored = (root / name for name in ("state", "backup", "restored"))
        for directory in (state, backup, restored):
            directory.mkdir(mode=0o700)

        def cli(*args, state_dir=state):
            return subprocess.check_output([str(python), "-I", "-m", "simmer_master.ops.cli",
                                            "--state-dir", str(state_dir), *map(str, args)],
                                           env=env, text=True, cwd=root)

        cli("init")
        def readiness_code(state_dir):
            return subprocess.run([str(python), "-I", str(HERE / "health.py"), str(state_dir)],
                                  env=env, cwd=root, check=False).returncode
        if readiness_code(state) != 1:
            raise RuntimeError("New journal must not be ready")
        manifest = HERE.parent / "replay.example.json"
        opts = ("--manifest", manifest, "--artifact-sha256", opt.manifest_sha256)
        cli("resume", *opts)
        cli("run", *opts, "--once")
        if readiness_code(state) != 0:
            raise RuntimeError("Healthy bounded worker must be ready")
        cli("pause")
        snapshot = json.loads(cli("snapshot", "--destination", backup))
        cli("restore", "--source", backup / snapshot["filename"], "--source-sha", snapshot["sha256"],
            "--destination", restored, "--artifact-sha256", opt.manifest_sha256)
        before, after = (json.loads(cli("status", state_dir=d)) for d in (state, restored))
        if not before["paused"] or not after["paused"] or readiness_code(restored) != 1:
            raise RuntimeError("Restore must start paused")
        print(json.dumps({"platform": sys.platform, "wheelhouse_sha": opt.manifest_sha256,
                          "scope": "offline_fixture", "install": "PASS", "readiness": "PASS",
                          "snapshot_and_restore": "PASS", "provider_calls": 0}))


if __name__ == "__main__":
    main()
