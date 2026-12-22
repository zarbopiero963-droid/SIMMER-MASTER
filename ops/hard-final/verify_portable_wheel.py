"""Verify application wheel modules against an exact source checkout."""
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile


def verify(root, commit, wheel):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args])
    if git("rev-parse", "HEAD").decode().strip() != commit:
        raise ValueError("Wrong source checkout")
    tracked = {name.decode().removeprefix("src/") for name in git(
        "ls-tree", "-r", "-z", "--name-only", commit, "--", "src/simmer_master").split(b"\0")
        if name.endswith(b".py")}
    with ZipFile(Path(wheel)) as archive:
        names = [name for name in archive.namelist()
                 if name.startswith("simmer_master/") and name.endswith(".py")]
        if not tracked or len(names) != len(tracked) or set(names) != tracked:
            raise ValueError("Wheel Python inventory differs from tracked source")
        for name in sorted(tracked):
            if archive.read(name) != git("show", f"{commit}:src/{name}"):
                raise ValueError(f"Wheel module differs from pinned source: {name}")
    print(f"{commit}: {len(tracked)} wheel modules match source byte for byte")


if __name__ == "__main__":
    verify(*sys.argv[1:])
