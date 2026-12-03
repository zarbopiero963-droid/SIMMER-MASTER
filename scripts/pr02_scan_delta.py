"""Conservative credential-pattern check of the PR02 changed files; names only."""
import re
import subprocess

BASE = "8e0078ab90310c6bcb4ac3f9d722b2bad818f95b"
RULE = re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA )?PRIVATE KEY-----|"
                  rb"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|"
                  rb"sk_live_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16})")
paths = subprocess.check_output(
    ["git", "diff", "--name-only", "--no-renames", "--diff-filter=AM", "-z", BASE, "HEAD"]
).split(b"\0")
if not any(paths):
    raise SystemExit("PR02 diff was not available")
bad = []
for raw in filter(None, paths):
    path = raw.decode("utf-8")
    contents = subprocess.check_output(["git", "show", "HEAD:" + path])
    if RULE.search(contents):
        bad.append(path)
if bad:
    raise SystemExit("Credential-like literal detected in: " + ", ".join(sorted(bad)))
print("No matched credential pattern in the PR02 changed files (not a full history audit).")
