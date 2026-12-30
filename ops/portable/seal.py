"""Seal an already built wheelhouse; not a signature or source provenance."""
import argparse
import hashlib
from itertools import islice
import json
from pathlib import Path

from install import (MAX_MANIFEST_BYTES, MAX_WHEELS, WHEEL, digest, plain_directory,
                     read_bundle, regular, validate_wheel_declarations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    opt = parser.parse_args()
    wheels = opt.bundle / "wheels"
    if not plain_directory(wheels):
        parser.error("Supply a regular wheelhouse directory")
    paths = sorted(islice(wheels.iterdir(), MAX_WHEELS + 1))
    if len(paths) > MAX_WHEELS:
        parser.error("Invalid wheel list")
    if not paths or any(not WHEEL.fullmatch(p.name) or not regular(p) for p in paths):
        parser.error("Supply only regular wheel files")
    declarations = {p.name: digest(p) for p in paths}
    try:
        validate_wheel_declarations(declarations)
    except ValueError:
        parser.error("Invalid wheelhouse declarations")
    raw = (json.dumps({"schema": 1, "wheels": declarations},
                      sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(raw) > MAX_MANIFEST_BYTES:
        parser.error("Manifest exceeds the size limit")
    sha = hashlib.sha256(raw).hexdigest()
    with (opt.bundle / "manifest.json").open("xb") as f:
        f.write(raw)
    read_bundle(opt.bundle, sha)
    print(sha)


if __name__ == "__main__":
    main()
