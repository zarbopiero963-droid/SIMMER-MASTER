"""Seal an already built wheelhouse; not a signature or source provenance."""
import argparse
import hashlib
import json
from pathlib import Path

from install import WHEEL, digest, plain_directory, read_bundle, regular


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    opt = parser.parse_args()
    wheels = opt.bundle / "wheels"
    if not plain_directory(wheels):
        parser.error("Supply a regular wheelhouse directory")
    paths = sorted(wheels.iterdir())
    if not paths or any(not WHEEL.fullmatch(p.name) or not regular(p) for p in paths):
        parser.error("Supply only regular wheel files")
    raw = (json.dumps({"schema": 1, "wheels": {p.name: digest(p) for p in paths}},
                      sort_keys=True, separators=(",", ":")) + "\n").encode()
    sha = hashlib.sha256(raw).hexdigest()
    with (opt.bundle / "manifest.json").open("xb") as f:
        f.write(raw)
    read_bundle(opt.bundle, sha)
    print(sha)


if __name__ == "__main__":
    main()
