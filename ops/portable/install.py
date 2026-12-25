"""R26: verified, offline, side-by-side installation of a sealed wheelhouse."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import venv

SHA = re.compile(r"[a-f0-9]{64}")
WHEEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.whl")
APP = "simmer_master-"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def regular(path: Path) -> bool:
    return path.exists() and stat.S_ISREG(path.lstat().st_mode)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate manifest key")
        obj[key] = value
    return obj


def read_bundle(root: Path, expected: str) -> tuple[str, dict[str, str]]:
    if not SHA.fullmatch(expected):
        raise ValueError("A trusted external manifest SHA-256 is required")
    manifest = root / "manifest.json"
    if not regular(manifest):
        raise ValueError("Missing or nonregular manifest")
    with manifest.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Manifest SHA-256 mismatch")
    if len(raw) > 1024 * 1024:
        raise ValueError("Manifest exceeds the size limit")
    data = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {"schema", "wheels"} or type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("Unknown manifest schema")
    wheels = data["wheels"]
    if not isinstance(wheels, dict) or not wheels or len(wheels) > 512:
        raise ValueError("Invalid wheel list")
    if len({x.lower() for x in wheels}) != len(wheels):
        raise ValueError("Case-insensitive duplicate wheel name")
    for name, sha in wheels.items():
        if not WHEEL.fullmatch(name) or not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("Invalid wheel entry")
    apps = [name for name in wheels if name.startswith(APP)]
    if len(apps) != 1:
        raise ValueError("Exactly one SIMMER MASTER wheel is required")
    folder = root / "wheels"
    if folder.is_symlink() or not folder.is_dir() or getattr(folder, "is_junction", lambda: False)():
        raise ValueError("Invalid wheelhouse directory")
    if {p.name for p in folder.iterdir()} != wheels.keys():
        raise ValueError("Missing or unlisted wheel")
    for name, sha in wheels.items():
        wheel = folder / name
        if not regular(wheel) or digest(wheel) != sha:
            raise ValueError("Wheel SHA-256 or file type mismatch")
    return apps[0], wheels


def require_release_parent(target: Path) -> None:
    """Reject unsuitable path boundaries before any install writes.

    POSIX checks assume trusted root/current UID and no hostile same-UID writer.
    Windows reparse points are refused; private ACL remains an external prerequisite.
    """
    if ".." in target.parts:
        raise ValueError("Unsafe release parent path")
    owner = os.geteuid() if os.name == "posix" else None
    for folder in reversed(target.parents):
        info = folder.lstat()
        reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if not stat.S_ISDIR(info.st_mode) or reparse:
            raise ValueError("Unsafe release parent path")
        if owner is None:
            continue
        mode = stat.S_IMODE(info.st_mode)
        if folder == target.parent:
            if info.st_uid != owner or mode & 0o077:
                raise ValueError("Release parent must be owned and private")
        elif info.st_uid not in (0, owner) or ((mode & 0o022) and not (mode & stat.S_ISVTX)):
            raise ValueError("Unsafe release parent ancestor")


def install(bundle: Path, expected: str, target: Path) -> None:
    target = target.absolute()
    require_release_parent(target)
    app, wheels = read_bundle(bundle, expected)
    # Reserve the final path before creating the venv. Relocating a venv can
    # invalidate entry points; no pointer is switched or older release edited.
    target.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        # Keep a private local copy and reverify it before pip reads any bytes.
        staged = target / ".verified_wheels"
        staged.mkdir(mode=0o700)
        for name, sha in wheels.items():
            copy = staged / name
            shutil.copyfile(bundle / "wheels" / name, copy)
            if digest(copy) != sha:
                raise ValueError("Wheel changed during staging")
        venv.EnvBuilder(with_pip=True).create(target / "venv")
        env_python = target / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        # No inherited PIP_* knobs, Python import paths, provider keys or indexes.
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA") if k in os.environ}
        env["PIP_CONFIG_FILE"] = os.devnull
        subprocess.run([str(env_python), "-I", "-m", "pip", "--disable-pip-version-check", "install",
                        "--no-index", "--no-deps", "--only-binary=:all:",
                        *(str(staged / name) for name in sorted(wheels))],
                       check=True, env=env)
        subprocess.run([str(env_python), "-I", "-m", "pip", "--disable-pip-version-check", "check"], check=True, env=env)
        shutil.rmtree(staged)
        # Private whatever the umask: the setup check rejects a group-writable receipt.
        receipt = os.open(target / "offline-install.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(receipt, "w", encoding="utf-8") as stream:
            stream.write(json.dumps({"manifest_sha256": expected,
                "application_wheel": app, "network": "NO_INDEX", "service_started": False}, sort_keys=True) + "\n")
    except BaseException:
        # Leave the failed directory untouched for inspection, never mark READY.
        # It is never selected automatically or reused as an existing release.
        raise


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("manifest_sha256")
    p.add_argument("new_release", type=Path, nargs="?")
    opt = p.parse_args()
    if opt.new_release is None:
        app, wheels = read_bundle(opt.bundle.resolve(strict=True), opt.manifest_sha256)
        print(json.dumps({"application_wheel": app, "verified_wheels": len(wheels), "installed": False}))
    else:
        install(opt.bundle.resolve(strict=True), opt.manifest_sha256, opt.new_release.absolute())


if __name__ == "__main__":
    main()
