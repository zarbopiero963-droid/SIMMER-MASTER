"""R26: verified, offline, side-by-side installation of a sealed wheelhouse."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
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
MAX_WHEELS = 512
MAX_MANIFEST_BYTES = 1024 * 1024


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _plain_type(path: Path, check) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return check(info.st_mode) and not reparse


def regular(path: Path) -> bool:
    return _plain_type(path, stat.S_ISREG)


def plain_directory(path: Path) -> bool:
    return _plain_type(path, stat.S_ISDIR)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate manifest key")
        obj[key] = value
    return obj


def validate_wheel_declarations(wheels):
    """Validate manifest entries before a manifest is published or accepted."""
    if not isinstance(wheels, dict) or not wheels or len(wheels) > MAX_WHEELS:
        raise ValueError("Invalid wheel list")
    if any(type(name) is not str for name in wheels):
        raise ValueError("Invalid wheel entry")
    if len({x.lower() for x in wheels}) != len(wheels):
        raise ValueError("Case-insensitive duplicate wheel name")
    for name, sha in wheels.items():
        if not WHEEL.fullmatch(name) or not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("Invalid wheel entry")
    apps = [name for name in wheels if name.startswith(APP)]
    if len(apps) != 1:
        raise ValueError("Exactly one SIMMER MASTER wheel is required")
    return apps[0]


def read_bundle(root: Path, expected: str) -> tuple[str, dict[str, str]]:
    if not SHA.fullmatch(expected):
        raise ValueError("A trusted external manifest SHA-256 is required")
    manifest = root / "manifest.json"
    if not regular(manifest):
        raise ValueError("Missing or nonregular manifest")
    with manifest.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Manifest SHA-256 mismatch")
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Manifest exceeds the size limit")
    data = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict) or set(data) != {"schema", "wheels"} or type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("Unknown manifest schema")
    wheels = data["wheels"]
    app = validate_wheel_declarations(wheels)
    folder = root / "wheels"
    if not plain_directory(folder):
        raise ValueError("Invalid wheelhouse directory")
    if {p.name for p in folder.iterdir()} != wheels.keys():
        raise ValueError("Missing or unlisted wheel")
    for name, sha in wheels.items():
        wheel = folder / name
        if not regular(wheel) or digest(wheel) != sha:
            raise ValueError("Wheel SHA-256 or file type mismatch")
    return app, wheels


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


def _tighten_fresh_managed_venv(target, identity):
    # Only new owned artifact files; never follow links or touch recorded releases.
    with _release_root(target) as (root, mount):
        root_info = os.fstat(root)
        if (root_info.st_dev, root_info.st_ino) != identity or _names(root, 3) != ["venv"]:
            raise ValueError("Managed fresh release identity or layout changed")
        device = root_info.st_dev

        def scan(expected=None):
            seen, total = {}, 0

            def visit(parent, name, path, depth):
                nonlocal total
                if len(seen) >= _INVENTORY_ENTRIES or depth > _INVENTORY_DEPTH or len(path.encode("utf-8")) > 4096:
                    raise ValueError("Release inventory bound")
                info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                mode = info.st_mode
                regular, directory, link = stat.S_ISREG(mode), stat.S_ISDIR(mode), stat.S_ISLNK(mode)
                if (not (regular or directory or link) or info.st_uid != os.geteuid()
                        or info.st_dev != device or (not directory and info.st_nlink != 1)
                        or (directory and stat.S_IMODE(mode) & 0o022)
                        or (path == "venv" and not directory)):
                    raise ValueError("Managed fresh release unsafe entry")
                if regular:
                    total += info.st_size
                    if not 0 <= info.st_size <= _INVENTORY_FILE or total > _INVENTORY_TOTAL:
                        raise ValueError("Release inventory byte limit")
                if link and not 0 <= info.st_size <= 4096:
                    raise ValueError("Release inventory link limit")
                fingerprint = _fingerprint(info)
                if expected is not None and expected.get(path) != fingerprint:
                    raise ValueError("Managed fresh release changed")
                seen[path] = fingerprint
                checked = _opened(parent, name, os.O_PATH, info, mount)
                os.close(checked)
                if directory:
                    fd = _opened(parent, name, os.O_DIRECTORY, info, mount)
                    try:
                        for child in _names(fd, _INVENTORY_ENTRIES - len(seen)):
                            visit(fd, child, path + "/" + child, depth + 1)
                        if _fingerprint(os.fstat(fd)) != fingerprint:
                            raise ValueError("Managed fresh release directory changed")
                    finally:
                        os.close(fd)
                elif regular and expected is not None and stat.S_IMODE(mode) & 0o022:
                    fd = _opened(parent, name, os.O_RDONLY | os.O_NONBLOCK, info, mount)
                    try:
                        os.fchmod(fd, stat.S_IMODE(mode) & ~0o022)
                        wanted = fingerprint.copy()
                        wanted[3] = mode & ~0o022
                        after = _fingerprint(os.fstat(fd))
                        # ctime necessarily changes; preserve other metadata and exact inode.
                        if (after[:-1] != wanted[:-1] or _mount(fd) != mount
                                or _fingerprint(os.stat(name, dir_fd=parent, follow_symlinks=False)) != after):
                            raise ValueError("Managed fresh release chmod identity changed")
                    finally:
                        os.close(fd)

            visit(root, "venv", "venv", 1)
            if expected is not None and seen != expected:
                raise ValueError("Managed fresh release entry set changed")
            return seen

        scan(scan())
        if _names(root, 3) != ["venv"]:
            raise ValueError("Managed fresh release layout changed")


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


def _deny_managed_ancestry(target):
    # The legacy entrypoint may not bypass a dedicated managed store's lease.
    for directory in target.parents:
        try:
            (directory / _MANAGED_MARKER).lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise ValueError("Managed store ancestry cannot be verified") from None
        raise ValueError("Use the managed store entrypoint")


class _BootstrapUnavailable(ValueError):
    """The selected interpreter has no discoverable ensurepip module."""


def _require_bootstrap() -> None:
    # Detect a known missing prerequisite before reserving a release or
    # persisting a pending install. Discovery is not proof pip will work.
    try:
        available = importlib.util.find_spec("ensurepip") is not None
    except (ImportError, ValueError):
        available = False
    if not available:
        raise _BootstrapUnavailable("PYTHON_ENSUREPIP_UNAVAILABLE")


def install(bundle: Path, expected: str, target: Path, *, record_inventory=False) -> str | None:
    target = target.absolute()
    require_release_parent(target)
    _deny_managed_ancestry(target)
    return _install(bundle, expected, target, record_inventory=record_inventory)


def _install(bundle: Path, expected: str, target: Path, *, record_inventory=False, managed_fresh_permissions=False) -> str | None:
    if managed_fresh_permissions and not record_inventory:
        raise ValueError("Managed fresh permissions require an inventory")
    if record_inventory:
        _inventory_linux()
    target = target.absolute()
    require_release_parent(target)
    app, wheels = read_bundle(bundle, expected)
    _require_bootstrap()
    # Reserve the final path before creating the venv. Relocating a venv can
    # invalidate entry points; no pointer is switched or older release edited.
    target.mkdir(mode=0o700, parents=False, exist_ok=False)
    if managed_fresh_permissions:
        info = target.lstat()
        fresh_identity = (info.st_dev, info.st_ino)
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
        if managed_fresh_permissions:
            _tighten_fresh_managed_venv(target, fresh_identity)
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


# C13: private artifact-only local store. Not a runtime or host-service manager.
_MANAGED_MARKER = ".managed-store-v1"
_MANAGED_REGISTRY = "registry.json"
_MANAGED_LOCK = ".lifecycle.lock"
_MANAGED_TEMP = ".registry-next"
_MANAGED_KIND = "ARTIFACT_ONLY_LOCAL_STORE_V1"
_MANAGED_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
_MANAGED_LIMIT = 1024 * 1024
_MANAGED_RELEASES = 128
_MANAGED_PROTECTED = ("backup", "config", "state")


def _managed_identity(info):
    return [info.st_dev, info.st_ino]


def _managed_id(value):
    if type(value) is not str or not _MANAGED_ID.fullmatch(value) or value == "none":
        raise ValueError("MANAGED_ID")
    return value


def _managed_pin(value):
    if type(value) is not str or not SHA.fullmatch(value):
        raise ValueError("MANAGED_PIN")
    return value


def _managed_private_dir(parent, name, mount):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700 or info.st_dev != os.fstat(parent).st_dev):
        raise ValueError("MANAGED_DIRECTORY")
    return _opened(parent, name, os.O_DIRECTORY, info, mount)


def _managed_create_file(parent, name, raw):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o600, dir_fd=parent)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _managed_write_registry(root, mount, previous, state):
    raw = _canonical(state)
    if len(raw) > _MANAGED_LIMIT:
        raise ValueError("MANAGED_REGISTRY_LIMIT")
    if _read_known(root, _MANAGED_REGISTRY, _MANAGED_LIMIT, mount) != previous:
        raise ValueError("MANAGED_REGISTRY_CHANGED")
    _managed_create_file(root, _MANAGED_TEMP, raw)
    if _read_known(root, _MANAGED_REGISTRY, _MANAGED_LIMIT, mount) != previous:
        raise ValueError("MANAGED_REGISTRY_CHANGED")
    os.replace(_MANAGED_TEMP, _MANAGED_REGISTRY, src_dir_fd=root, dst_dir_fd=root)
    os.fsync(root)
    return raw


def _managed_dirs(root, mount, stack):
    dirs = {}
    for name in ("releases", "quarantine", "protected"):
        fd = _managed_private_dir(root, name, mount)
        stack.callback(os.close, fd)
        dirs[name] = fd
    if _names(dirs["protected"], 3) != list(_MANAGED_PROTECTED):
        raise ValueError("MANAGED_PROTECTED_LAYOUT")
    for name in _MANAGED_PROTECTED:
        fd = _managed_private_dir(dirs["protected"], name, mount)
        stack.callback(os.close, fd)
        dirs["protected/" + name] = fd
    identities = {name: _managed_identity(os.fstat(fd)) for name, fd in dirs.items()}
    if len({tuple(v) for v in identities.values()} | {tuple(_managed_identity(os.fstat(root)))}) != 7:
        raise ValueError("MANAGED_DIRECTORY_ALIAS")
    return dirs, identities


def managed_init(root):
    """Explicitly create a new private, artifact-only store. No import of existing paths."""
    _inventory_linux()
    root = Path(root).absolute()
    require_release_parent(root)
    _deny_managed_ancestry(root)
    root.mkdir(mode=0o700, parents=False, exist_ok=False)
    with _release_root(root) as (fd, mount), contextlib.ExitStack() as stack:
        marker = _canonical({"kind": _MANAGED_KIND, "root": _managed_identity(os.fstat(fd))})
        _managed_create_file(fd, _MANAGED_MARKER, marker)
        _managed_create_file(fd, _MANAGED_LOCK, b"PRIVATE LOCAL LIFECYCLE\n")
        for name in ("releases", "quarantine", "protected"):
            os.mkdir(name, 0o700, dir_fd=fd)
        protected = _managed_private_dir(fd, "protected", mount)
        try:
            for name in _MANAGED_PROTECTED:
                os.mkdir(name, 0o700, dir_fd=protected)
            os.fsync(protected)
        finally:
            os.close(protected)
        dirs, identities = _managed_dirs(fd, mount, stack)
        for child in dirs.values():
            os.fsync(child)
        state = {"schema": 1, "kind": _MANAGED_KIND, "root": _managed_identity(os.fstat(fd)),
                 "mount": mount, "dirs": identities, "selected": {"active": None, "rollback": None},
                 "releases": {}, "pending": None}
        _managed_create_file(fd, _MANAGED_REGISTRY, _canonical(state))
        os.fsync(fd)
    return {"result": "MANAGED_STORE_CREATED", "service_started": False, "state_deleted": False}


def _managed_root_check(path, root, mount):
    with _release_root(path) as (other, other_mount):
        if _managed_identity(os.fstat(other)) != _managed_identity(os.fstat(root)) or other_mount != mount:
            raise ValueError("MANAGED_ROOT_CHANGED")


def _managed_current(path, root, mount, dirs):
    _managed_root_check(path, root, mount)
    with contextlib.ExitStack() as stack:
        _, current = _managed_dirs(root, mount, stack)
        expected = {name: _managed_identity(os.fstat(fd)) for name, fd in dirs.items()}
        if current != expected:
            raise ValueError("MANAGED_DIRECTORY_CHANGED")


def _managed_validate(state, root, mount, identities):
    keys = {"schema", "kind", "root", "mount", "dirs", "selected", "releases", "pending"}
    if (type(state) is not dict or set(state) != keys or type(state["schema"]) is not int
            or state["schema"] != 1 or state["kind"] != _MANAGED_KIND
            or _canonical(state["root"]) != _canonical(_managed_identity(os.fstat(root)))
            or type(state["mount"]) is not int or state["mount"] != mount
            or _canonical(state["dirs"]) != _canonical(identities)
            or type(state["selected"]) is not dict or set(state["selected"]) != {"active", "rollback"}
            or type(state["releases"]) is not dict or len(state["releases"]) > _MANAGED_RELEASES
            or state["pending"] is not None):
        raise ValueError("MANAGED_REGISTRY_OR_PENDING")
    seen = {tuple(x) for x in identities.values()} | {tuple(state["root"])}
    for name, release in state["releases"].items():
        _managed_id(name)
        if (type(release) is not dict or set(release) != {"pin", "root"}
                or type(release["root"]) is not list or len(release["root"]) != 2
                or any(type(x) is not int or x <= 0 for x in release["root"])
                or tuple(release["root"]) in seen):
            raise ValueError("MANAGED_REGISTRY_RELEASE")
        seen.add(tuple(release["root"]))
        _managed_pin(release["pin"])
    for value in state["selected"].values():
        if value is not None and _managed_id(value) not in state["releases"]:
            raise ValueError("MANAGED_SELECTOR")


@contextlib.contextmanager
def _managed_lease(path):
    _inventory_linux()
    import fcntl
    root_path = Path(path).absolute()
    with _release_root(root_path) as (root, mount), contextlib.ExitStack() as stack:
        lock_info = os.stat(_MANAGED_LOCK, dir_fd=root, follow_symlinks=False)
        if (not stat.S_ISREG(lock_info.st_mode) or lock_info.st_uid != os.geteuid()
                or stat.S_IMODE(lock_info.st_mode) != 0o600 or lock_info.st_nlink != 1):
            raise ValueError("MANAGED_LOCK")
        lock = _opened(root, _MANAGED_LOCK, os.O_RDONLY | os.O_NONBLOCK, lock_info, mount)
        stack.callback(os.close, lock)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("MANAGED_BUSY") from None
        if _fingerprint(os.stat(_MANAGED_LOCK, dir_fd=root, follow_symlinks=False)) != _fingerprint(os.fstat(lock)):
            raise ValueError("MANAGED_LOCK_CHANGED")
        _managed_root_check(root_path, root, mount)
        layout = sorted([_MANAGED_MARKER, _MANAGED_LOCK, _MANAGED_REGISTRY, "releases", "quarantine", "protected"])
        if _names(root, len(layout)) != layout:
            raise ValueError("MANAGED_LAYOUT")
        marker = _read_known(root, _MANAGED_MARKER, 256, mount)
        if marker != _canonical({"kind": _MANAGED_KIND, "root": _managed_identity(os.fstat(root))}):
            raise ValueError("MANAGED_MARKER")
        dirs, identities = _managed_dirs(root, mount, stack)
        raw = _read_known(root, _MANAGED_REGISTRY, _MANAGED_LIMIT, mount)
        state = json.loads(raw, object_pairs_hook=unique)
        if _canonical(state) != raw:
            raise ValueError("MANAGED_REGISTRY_CANONICAL")
        _managed_validate(state, root, mount, identities)
        if _names(dirs["quarantine"], 0) or _names(dirs["releases"], _MANAGED_RELEASES) != sorted(state["releases"]):
            raise ValueError("MANAGED_RELEASE_LAYOUT")
        for name, release in state["releases"].items():
            fd = _managed_private_dir(dirs["releases"], name, mount)
            try:
                if _managed_identity(os.fstat(fd)) != release["root"]:
                    raise ValueError("MANAGED_RELEASE_IDENTITY")
            finally:
                os.close(fd)
        yield root_path, root, mount, dirs, state, raw


def _managed_preserved(dirs, mount):
    # Only metadata of protected files; no reading or hashing of user contents.
    # Refuse symlinks, hardlinks, other mounts, unsupported types, and excessive trees.
    records = []
    def visit(fd, prefix, depth):
        if depth > _INVENTORY_DEPTH:
            raise ValueError("MANAGED_PROTECTED_BOUND")
        for name in _names(fd, _INVENTORY_ENTRIES - len(records)):
            if len(records) >= _INVENTORY_ENTRIES:
                raise ValueError("MANAGED_PROTECTED_BOUND")
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (info.st_uid != os.geteuid() or info.st_dev != os.fstat(fd).st_dev
                    or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
                    or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
                raise ValueError("MANAGED_PROTECTED_ENTRY")
            child = _opened(fd, name, os.O_DIRECTORY if stat.S_ISDIR(info.st_mode) else os.O_PATH, info, mount)
            try:
                records.append((prefix + "/" + name, _fingerprint(info)))
                if stat.S_ISDIR(info.st_mode):
                    visit(child, prefix + "/" + name, depth + 1)
            finally:
                os.close(child)
    for name in _MANAGED_PROTECTED:
        fd = dirs["protected/" + name]
        records.append((name, _fingerprint(os.fstat(fd))))
        visit(fd, name, 1)
    return records


def managed_install(root, release_id, bundle, manifest_pin):
    name = _managed_id(release_id)
    _managed_pin(manifest_pin)
    with _managed_lease(root) as (path, fd, mount, dirs, state, raw):
        if name in state["releases"] or len(state["releases"]) >= _MANAGED_RELEASES:
            raise ValueError("MANAGED_RELEASE_EXISTS_OR_LIMIT")
        before = _managed_preserved(dirs, mount)
        # Validate before leaving persistent pending; actual install revalidates the wheelhouse.
        read_bundle(Path(bundle), manifest_pin)
        _require_bootstrap()
        _managed_current(path, fd, mount, dirs)
        state["pending"] = {"action": "INSTALL", "release": name}
        raw = _managed_write_registry(fd, mount, raw, state)
        _managed_current(path, fd, mount, dirs)
        target = path / "releases" / name
        pin = _install(Path(bundle), manifest_pin, target, record_inventory=True, managed_fresh_permissions=True)
        verify_inventory(target, pin)
        child = _managed_private_dir(dirs["releases"], name, mount)
        try:
            identity = _managed_identity(os.fstat(child))
        finally:
            os.close(child)
        if before != _managed_preserved(dirs, mount):
            raise ValueError("MANAGED_PROTECTED_CHANGED")
        _managed_current(path, fd, mount, dirs)
        state["releases"][name] = {"pin": pin, "root": identity}
        state["pending"] = None
        os.fsync(dirs["releases"])
        _managed_write_registry(fd, mount, raw, state)
    return {"result": "MANAGED_ARTIFACT_INSTALLED", "inventory_sha256": pin,
            "service_started": False, "state_deleted": False}


def managed_select(root, slot, release_id):
    if slot not in ("active", "rollback"):
        raise ValueError("MANAGED_SELECTOR")
    name = None if release_id == "none" else _managed_id(release_id)
    with _managed_lease(root) as (path, fd, mount, dirs, state, raw):
        if name is not None:
            if name not in state["releases"]:
                raise ValueError("MANAGED_SELECTOR")
            verify_inventory(path / "releases" / name, state["releases"][name]["pin"])
        _managed_current(path, fd, mount, dirs)
        state["selected"][slot] = name
        _managed_write_registry(fd, mount, raw, state)
    return {"result": "MANAGED_SELECTION_METADATA_ONLY", "service_started": False, "state_deleted": False}


def _managed_rename_noreplace(source, name, dest):
    # Linux atomic no-overwrite rename. Unsupported libc/kernel fails closed.
    import ctypes
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise ValueError("MANAGED_RENAME_UNSUPPORTED") from None
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(source, os.fsencode(name), dest, os.fsencode(name), 1) != 0:
        raise OSError(ctypes.get_errno(), "MANAGED_RENAME_FAILED")


def _managed_remove_verified(target, pin, expected_root):
    # Called only in the dedicated quarantine with the caller holding the lifecycle lease.
    verify_inventory(target, pin)
    with _release_root(target) as (root, mount):
        raw = _read_known(root, _INVENTORY, _INVENTORY_LIMIT, mount)
        if hashlib.sha256(raw).hexdigest() != pin or _managed_identity(os.fstat(root)) != expected_root:
            raise ValueError("MANAGED_PIN_CHANGED")
        data = json.loads(raw, object_pairs_hook=unique)
        if data["root"] != expected_root or _names(root, 3) != sorted(["venv", _RECEIPT, _INVENTORY]):
            raise ValueError("MANAGED_RELEASE_LAYOUT")
        records = {record["path"]: record for record in data["entries"]}
        children = {name: [] for name, record in records.items() if record["kind"] == "dir"}
        for name in records:
            if name != "venv":
                children[name.rpartition("/")[0]].append(name)
        def visit(parent, name, path):
            record = records[path]
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if _fingerprint(info) != record["metadata"]:
                raise ValueError("MANAGED_ENTRY_CHANGED")
            checked = _opened(parent, name, os.O_DIRECTORY if record["kind"] == "dir" else os.O_PATH, info, mount)
            try:
                if record["kind"] == "dir":
                    expected_names = sorted(p.rpartition("/")[2] for p in children[path])
                    if _names(checked, len(expected_names)) != expected_names:
                        raise ValueError("MANAGED_UNKNOWN_ENTRY")
                    for entry in sorted(children[path]):
                        visit(checked, entry.rpartition("/")[2], entry)
                    named = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    if (_names(checked, 0) or _managed_identity(named) != _managed_identity(os.fstat(checked))
                            or not stat.S_ISDIR(named.st_mode) or _mount(checked) != mount):
                        raise ValueError("MANAGED_DIRECTORY_CHANGED")
                    os.fsync(checked)
                    os.rmdir(name, dir_fd=parent)
                else:
                    if _fingerprint(os.stat(name, dir_fd=parent, follow_symlinks=False)) != record["metadata"]:
                        raise ValueError("MANAGED_ENTRY_CHANGED")
                    os.unlink(name, dir_fd=parent)
                os.fsync(parent)
            finally:
                os.close(checked)
        receipt = _read_known(root, _RECEIPT, 16384, mount)
        if hashlib.sha256(receipt).hexdigest() != data["receipt_sha256"]:
            raise ValueError("MANAGED_RECEIPT_CHANGED")
        known = {name: _fingerprint(os.stat(name, dir_fd=root, follow_symlinks=False)) for name in (_INVENTORY, _RECEIPT)}
        visit(root, "venv", "venv")
        if _names(root, 2) != sorted(known):
            raise ValueError("MANAGED_UNKNOWN_ENTRY")
        for name, fingerprint in known.items():
            if _fingerprint(os.stat(name, dir_fd=root, follow_symlinks=False)) != fingerprint:
                raise ValueError("MANAGED_METADATA_CHANGED")
            os.unlink(name, dir_fd=root)
        if _names(root, 0):
            raise ValueError("MANAGED_ROOT_NOT_EMPTY")
        os.fsync(root)
        return _managed_identity(os.fstat(root))


def managed_remove(root, release_id, pin, confirmation):
    name = _managed_id(release_id)
    _managed_pin(pin)
    if type(confirmation) is not str or confirmation != name:
        raise ValueError("MANAGED_CONFIRMATION")
    with _managed_lease(root) as (path, fd, mount, dirs, state, raw):
        release = state["releases"].get(name)
        if release is None or name in state["selected"].values() or release["pin"] != pin:
            raise ValueError("MANAGED_SELECTED_OR_PIN")
        before = _managed_preserved(dirs, mount)
        verify_inventory(path / "releases" / name, pin)
        _managed_current(path, fd, mount, dirs)
        # The registry is explicitly left pending if anything after this point fails.
        state["pending"] = {"action": "REMOVE", "release": name}
        raw = _managed_write_registry(fd, mount, raw, state)
        _managed_current(path, fd, mount, dirs)
        _managed_rename_noreplace(dirs["releases"], name, dirs["quarantine"])
        os.fsync(dirs["releases"])
        os.fsync(dirs["quarantine"])
        identity = _managed_remove_verified(path / "quarantine" / name, pin, release["root"])
        _managed_current(path, fd, mount, dirs)
        named = os.stat(name, dir_fd=dirs["quarantine"], follow_symlinks=False)
        if identity != _managed_identity(named) or identity != release["root"] or not stat.S_ISDIR(named.st_mode):
            raise ValueError("MANAGED_QUARANTINE_CHANGED")
        os.rmdir(name, dir_fd=dirs["quarantine"])
        os.fsync(dirs["quarantine"])
        if _names(dirs["quarantine"], 0) or before != _managed_preserved(dirs, mount):
            raise ValueError("MANAGED_PROTECTED_CHANGED")
        _managed_current(path, fd, mount, dirs)
        del state["releases"][name]
        state["pending"] = None
        _managed_write_registry(fd, mount, raw, state)
    return {"result": "MANAGED_ARTIFACT_REMOVED", "host_service_status": "NOT_VERIFIED",
            "service_started": False, "state_deleted": False}


def _managed_main(argv):
    parser = argparse.ArgumentParser(description="Explicit local artifact-only store administration; no host service authority")
    action = argv[0]
    parser.add_argument("root", type=Path)
    if action == "--managed-install":
        parser.add_argument("release_id")
        parser.add_argument("bundle", type=Path)
        parser.add_argument("manifest_pin")
    elif action == "--managed-select":
        parser.add_argument("slot", choices=("active", "rollback"))
        parser.add_argument("release_id")
    elif action == "--managed-remove":
        parser.add_argument("release_id")
        parser.add_argument("inventory_pin")
        parser.add_argument("--confirm-remove", required=True)
    elif action != "--managed-init":
        parser.error("Unsupported managed operation")
    args = parser.parse_args(argv[1:])
    try:
        if action == "--managed-init":
            result = managed_init(args.root)
        elif action == "--managed-install":
            result = managed_install(args.root, args.release_id, args.bundle, args.manifest_pin)
        elif action == "--managed-select":
            result = managed_select(args.root, args.slot, args.release_id)
        else:
            result = managed_remove(args.root, args.release_id, args.inventory_pin, args.confirm_remove)
    except (ValueError, OSError, RecursionError, subprocess.SubprocessError) as exc:
        if isinstance(exc, _BootstrapUnavailable):
            print("PYTHON_ENSUREPIP_UNAVAILABLE", file=sys.stderr)
        print(json.dumps({"result": "MANAGED_BLOCKED_OR_INCOMPLETE", "host_service_status": "NOT_VERIFIED",
                          "service_started": False, "state_deleted": False}, sort_keys=True))
        raise SystemExit(2) from None
    print(json.dumps(result, sort_keys=True))


def main() -> None:
    if sys.argv[1:2] and sys.argv[1].startswith("--managed-"):
        _managed_main(sys.argv[1:])
        return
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
        try:
            try:
                bundle = opt.bundle.resolve(strict=True)
            except RuntimeError:
                # Older pathlib versions raise RuntimeError for a symlink loop.
                raise ValueError("Invalid bundle path") from None
            app, wheels = read_bundle(bundle, opt.manifest_sha256)
        except (ValueError, OSError, RecursionError) as exc:
            # Preserve both fixed diagnostics required by the legacy verifier tests.
            # No exception text or user-controlled values are printed.
            reason = ""
            if type(exc) is ValueError:
                if exc.args == ("Invalid wheelhouse directory",):
                    reason = ": Invalid wheelhouse directory"
                elif exc.args == ("Manifest SHA-256 mismatch",):
                    reason = ": Manifest SHA-256 mismatch"
            print("WHEELHOUSE_VERIFICATION_FAILED" + reason, file=sys.stderr)
            raise SystemExit(2) from None
        print(json.dumps({"application_wheel": app, "verified_wheels": len(wheels), "installed": False}))
    else:
        try:
            pin = install(opt.bundle.resolve(strict=True), opt.manifest_sha256, opt.new_release.absolute(),
                          record_inventory=opt.record_inventory)
        except _BootstrapUnavailable:
            print("PYTHON_ENSUREPIP_UNAVAILABLE", file=sys.stderr)
            raise SystemExit(2) from None
        if pin is not None:
            print(json.dumps({"inventory_sha256": pin, "service_started": False, "uninstall_authorized": False}))


if __name__ == "__main__":
    # This standalone Linux managed CLI owns its process. Make venv/ensurepip
    # and pip's inherited creation permissions private before any artifact
    # operation, rather than weakening the inventory checks. Leave the legacy
    # CLI and imported library callers' process-global umask unchanged.
    if sys.platform == "linux" and sys.argv[1:2] and sys.argv[1].startswith("--managed-"):
        os.umask(0o077)
    main()
