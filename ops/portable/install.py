"""R26: verified, offline, side-by-side installation of a sealed wheelhouse."""
from __future__ import annotations

import argparse
import contextlib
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


_INVENTORY = "release-inventory.json"
_RECEIPT = "offline-install.json"
_INVENTORY_LIMIT = 16 * 1024 * 1024
_INVENTORY_ENTRIES = 20000
_INVENTORY_FILE = 256 * 1024 * 1024
_INVENTORY_TOTAL = 2 * 1024 * 1024 * 1024
_INVENTORY_DEPTH = 64


def _inventory_linux():
    if sys.platform != "linux" or not all(hasattr(os, name) for name in
            ("O_PATH", "O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK", "O_CLOEXEC")):
        raise ValueError("Release inventory requires Linux descriptor guards")


def _mount(fd):
    # st_dev alone does not distinguish same-device bind mounts.
    with open(f"/proc/self/fdinfo/{fd}", "rb") as stream:
        raw = stream.read(4097)
    matches = re.findall(rb"^mnt_id:[ \t]*([0-9]+)$", raw, re.MULTILINE)
    if len(raw) > 4096 or len(matches) != 1 or int(matches[0]) <= 0:
        raise ValueError("Release mount identity unavailable")
    return int(matches[0])


def _fingerprint(info):
    return [info.st_dev, info.st_ino, info.st_uid, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")


def _opened(parent, name, flags, info, mount):
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
    try:
        if _fingerprint(os.fstat(fd)) != _fingerprint(info) or _mount(fd) != mount:
            raise ValueError("Release entry identity or mount changed")
    except BaseException:
        os.close(fd)
        raise
    return fd


@contextlib.contextmanager
def _release_root(target):
    _inventory_linux()
    target = target.absolute()
    require_release_parent(target)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    parent = os.open(target.parent, flags)
    try:
        mount = _mount(parent)
        info = os.stat(target.name, dir_fd=parent, follow_symlinks=False)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o700 or info.st_dev != os.fstat(parent).st_dev):
            raise ValueError("Release root is not private")
        fd = _opened(parent, target.name, flags, info, mount)
        try:
            yield fd, mount
        finally:
            os.close(fd)
    finally:
        os.close(parent)


def _names(fd, cap):
    names = []
    with os.scandir(fd) as entries:
        for entry in entries:
            if len(names) >= cap:
                raise ValueError("Release inventory entry limit")
            name = entry.name
            if (name in ("", ".", "..") or "/" in name or len(name.encode("utf-8")) > 255
                    or any(ord(char) < 32 or ord(char) == 127 for char in name)):
                raise ValueError("Release inventory unsafe name")
            names.append(name)
    return sorted(names)


def _hash_regular(parent, name, info, mount):
    fd = _opened(parent, name, os.O_RDONLY | os.O_NONBLOCK, info, mount)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Release inventory nonregular file")
        hasher = hashlib.sha256()
        remaining = info.st_size
        while remaining:
            block = os.read(fd, min(remaining, 1024 * 1024))
            if not block:
                raise ValueError("Release inventory file changed")
            hasher.update(block)
            remaining -= len(block)
        if os.read(fd, 1) or _fingerprint(os.fstat(fd)) != _fingerprint(info):
            raise ValueError("Release inventory file changed")
        return hasher.hexdigest()
    finally:
        os.close(fd)


def _scan_inventory(root, mount, *, with_hash, expected=None):
    records, total = [], 0
    device = os.fstat(root).st_dev

    def visit(parent, name, path, depth):
        nonlocal total
        if len(records) >= _INVENTORY_ENTRIES or depth > _INVENTORY_DEPTH or len(path.encode("utf-8")) > 4096:
            raise ValueError("Release inventory bound")
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
        mode = info.st_mode
        kind = ("dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode)
                else "link" if stat.S_ISLNK(mode) else None)
        if (kind is None or info.st_uid != os.geteuid() or info.st_dev != device
                or (kind != "link" and stat.S_IMODE(mode) & 0o022)
                or (kind != "dir" and info.st_nlink != 1)):
            raise ValueError("Release inventory unsafe entry")
        if kind == "file":
            total += info.st_size
            if not 0 <= info.st_size <= _INVENTORY_FILE or total > _INVENTORY_TOTAL:
                raise ValueError("Release inventory byte limit")
        if kind == "link" and not 0 <= info.st_size <= 4096:
            raise ValueError("Release inventory link limit")
        record = {"path": path, "kind": kind, "metadata": _fingerprint(info)}
        if expected is not None and _canonical(record) != _canonical(expected.get(path)):
            raise ValueError("Release inventory metadata mismatch")
        records.append(record)
        # Inspect the link object itself; never open a symlink target.
        checked = _opened(parent, name, os.O_PATH, info, mount)
        os.close(checked)
        if kind == "dir":
            fd = _opened(parent, name, os.O_DIRECTORY, info, mount)
            try:
                for child in _names(fd, _INVENTORY_ENTRIES - len(records)):
                    visit(fd, child, path + "/" + child, depth + 1)
                if _fingerprint(os.fstat(fd)) != _fingerprint(info):
                    raise ValueError("Release inventory directory changed")
            finally:
                os.close(fd)
        elif with_hash and kind == "file":
            record["sha256"] = _hash_regular(parent, name, info, mount)
        elif with_hash and kind == "link":
            value = os.fsencode(os.readlink(name, dir_fd=parent))
            if len(value) != info.st_size or len(value) > 4096 or _fingerprint(
                    os.stat(name, dir_fd=parent, follow_symlinks=False)) != _fingerprint(info):
                raise ValueError("Release inventory link changed")
            record["sha256"] = hashlib.sha256(value).hexdigest()

    visit(root, "venv", "venv", 1)
    if records[0]["kind"] != "dir":
        raise ValueError("Release inventory venv is not a directory")
    return records


def _read_known(root, name, limit, mount):
    info = os.stat(name, dir_fd=root, follow_symlinks=False)
    if (not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != os.geteuid() or info.st_nlink != 1
            or info.st_dev != os.fstat(root).st_dev or not 0 < info.st_size <= limit):
        raise ValueError("Release inventory metadata file not private")
    fd = _opened(root, name, os.O_RDONLY | os.O_NONBLOCK, info, mount)
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(limit + 1)
        if len(raw) != info.st_size or _fingerprint(os.fstat(stream.fileno())) != _fingerprint(info):
            raise ValueError("Release inventory metadata file changed")
    return raw


def _mint_inventory(target, receipt_bytes):
    # Called only by the opt-in fresh installer before it publishes its receipt.
    with _release_root(target) as (root, mount):
        if _names(root, 3) != ["venv"]:
            raise ValueError("Release inventory unexpected layout")
        identity = os.fstat(root)
        before = _scan_inventory(root, mount, with_hash=False)
        metadata = {entry["path"]: entry for entry in before}
        records = _scan_inventory(root, mount, with_hash=True, expected=metadata)
        if [dict((k, v) for k, v in entry.items() if k != "sha256") for entry in records] != before:
            raise ValueError("Release inventory tree changed")
        if _names(root, 3) != ["venv"]:
            raise ValueError("Release inventory layout changed")
        raw = _canonical({"schema": 1, "kind": "PRIVATE_R26_RELEASE_INVENTORY",
                          "root": [identity.st_dev, identity.st_ino],
                          "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(), "entries": records})
        if len(raw) > _INVENTORY_LIMIT:
            raise ValueError("Release inventory sidecar limit")
        fd = os.open(_INVENTORY, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=root)
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        return hashlib.sha256(raw).hexdigest()


def verify_inventory(target: Path, expected_sha256: str):
    """Verify a host-local pin; does NOT establish inactivity or authorize deletion."""
    if type(expected_sha256) is not str or not SHA.fullmatch(expected_sha256):
        raise ValueError("An independently retained inventory SHA-256 is required")
    with _release_root(target) as (root, mount):
        layout = sorted(["venv", _RECEIPT, _INVENTORY])
        if _names(root, 3) != layout:
            raise ValueError("Release inventory unexpected layout")
        raw = _read_known(root, _INVENTORY, _INVENTORY_LIMIT, mount)
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("Release inventory pin mismatch")
        data = json.loads(raw, object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid inventory JSON")))
        root_info = os.fstat(root)
        if (type(data) is not dict or set(data) != {"schema", "kind", "root", "receipt_sha256", "entries"}
                or type(data["schema"]) is not int or data["schema"] != 1
                or data["kind"] != "PRIVATE_R26_RELEASE_INVENTORY"
                or _canonical(data) != raw or _canonical(data["root"]) != _canonical([root_info.st_dev, root_info.st_ino])
                or type(data["receipt_sha256"]) is not str or not SHA.fullmatch(data["receipt_sha256"])
                or type(data["entries"]) is not list or not 1 <= len(data["entries"]) <= _INVENTORY_ENTRIES):
            raise ValueError("Invalid release inventory schema or root")
        receipt = _read_known(root, _RECEIPT, 16384, mount)
        if hashlib.sha256(receipt).hexdigest() != data["receipt_sha256"]:
            raise ValueError("Release inventory receipt mismatch")
        metadata = {}
        for record in data["entries"]:
            if type(record) is not dict or type(record.get("path")) is not str or record["path"] in metadata:
                raise ValueError("Invalid release inventory entry")
            kind = record.get("kind")
            fields = {"path", "kind", "metadata"} | ({"sha256"} if kind in ("file", "link") else set())
            if (kind not in ("dir", "file", "link") or set(record) != fields
                    or (kind in ("file", "link") and (type(record["sha256"]) is not str or not SHA.fullmatch(record["sha256"])))):
                raise ValueError("Invalid release inventory entry")
            metadata[record["path"]] = {k: v for k, v in record.items() if k != "sha256"}
        before = _scan_inventory(root, mount, with_hash=False, expected=metadata)
        if _canonical(before) != _canonical(list(metadata.values())):
            raise ValueError("Release inventory entry set mismatch")
        actual = _scan_inventory(root, mount, with_hash=True, expected=metadata)
        if (_canonical(actual) != _canonical(data["entries"]) or _names(root, 3) != layout
                or _read_known(root, _INVENTORY, _INVENTORY_LIMIT, mount) != raw
                or _read_known(root, _RECEIPT, 16384, mount) != receipt):
            raise ValueError("Release inventory content or layout mismatch")
        return {"result": "INTEGRITY_MATCH_ONLY", "entries": len(actual),
                "service_status": "NOT_VERIFIED", "uninstall_authorized": False,
                "service_started": False, "state_deleted": False}


def install(bundle: Path, expected: str, target: Path, *, record_inventory=False) -> str | None:
    if record_inventory:
        _inventory_linux()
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
        # Keep the existing receipt schema and default wire bytes unchanged.
        receipt_text = json.dumps({"manifest_sha256": expected,
            "application_wheel": app, "network": "NO_INDEX", "service_started": False}, sort_keys=True) + "\n"
        pin = _mint_inventory(target, receipt_text.encode("utf-8")) if record_inventory else None
        # Publish the receipt last. An incomplete inventory never reports a pin.
        receipt = os.open(target / _RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(receipt, "w", encoding="utf-8") as stream:
            if record_inventory:
                os.fchmod(stream.fileno(), 0o600)
            stream.write(receipt_text)
            if record_inventory:
                stream.flush()
                os.fsync(stream.fileno())
        return pin
    except BaseException:
        # Leave the failed directory untouched for inspection, never mark READY.
        # It is never selected automatically or reused as an existing release.
        raise


def main() -> None:
    if sys.argv[1:2] == ["--verify-inventory"]:
        parser = argparse.ArgumentParser(description="Verify a fresh release inventory; no removal or service control")
        parser.add_argument("release", type=Path)
        parser.add_argument("expected_inventory_sha256")
        args = parser.parse_args(sys.argv[2:])
        try:
            report = verify_inventory(args.release, args.expected_inventory_sha256)
        except (ValueError, OSError, RecursionError):
            # Never include paths, raw inventory content or user values in CLI errors.
            print(json.dumps({"result": "INVENTORY_BLOCKED", "uninstall_authorized": False,
                              "service_started": False, "state_deleted": False}, sort_keys=True))
            raise SystemExit(2) from None
        print(json.dumps(report, sort_keys=True))
        return
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("manifest_sha256")
    p.add_argument("new_release", type=Path, nargs="?")
    p.add_argument("--record-inventory", action="store_true", help="Linux only: record fresh release integrity; no removal")
    opt = p.parse_args()
    if opt.new_release is None:
        if opt.record_inventory:
            p.error("--record-inventory requires a new release path")
        app, wheels = read_bundle(opt.bundle.resolve(strict=True), opt.manifest_sha256)
        print(json.dumps({"application_wheel": app, "verified_wheels": len(wheels), "installed": False}))
    else:
        pin = install(opt.bundle.resolve(strict=True), opt.manifest_sha256, opt.new_release.absolute(),
                      record_inventory=opt.record_inventory)
        if pin is not None:
            print(json.dumps({"inventory_sha256": pin, "service_started": False, "uninstall_authorized": False}))


if __name__ == "__main__":
    main()
