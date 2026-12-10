"""Reproduce the official SDK 0.27.3 version helper with zero network I/O."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import warnings

SDK_SHA256 = "28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0"
SDK_MEMBER = "simmer_sdk-0.27.3/simmer_sdk/version_check.py"
FIXTURE_ORIGIN = "https://fixture.invalid"


class FixtureSession:
    """No underlying requests client and no network fallback."""

    def __init__(self, mode: str):
        self.mode = mode
        self.calls = []
        self.observed_status = None

    def get(self, url, *, params, timeout):
        self.calls.append((url, params, timeout))
        if self.calls != [(FIXTURE_ORIGIN + "/api/sdk/version-check", {"sdk_version": "0.27.3"}, 5)]:
            raise ValueError("Unexpected SDK request shape")
        if self.mode == "timeout":
            raise TimeoutError("fixture")
        return self

    def raise_for_status(self):
        if self.mode == "http_error":
            raise OSError("fixture")

    def json(self):
        if self.mode == "invalid_json":
            raise ValueError("fixture")
        self.observed_status = self.mode
        return {"status": self.mode, "message": "fixture"}


def audit(sdist: Path) -> dict:
    raw = sdist.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SDK_SHA256:
        raise ValueError("SDK sdist does not match the reviewed pin")
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        source = archive.extractfile(SDK_MEMBER).read()
    namespace = {"__name__": "_simmer_version_fixture"}
    # Only this reviewed, pinned module is compiled; no SDK import or client construction.
    exec(compile(source, SDK_MEMBER, "exec"), namespace)
    helper = namespace["check_server_version_compatibility"]
    cases = {}
    for mode in ("ok", "deprecated", "blocked", "timeout", "http_error", "invalid_json"):
        session = FixtureSession(mode)
        accepted = mode in {"ok", "deprecated", "blocked"}
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            result = helper(FIXTURE_ORIGIN, "0.27.3", session)
        warned = [w.category for w in captured]
        expected = [DeprecationWarning] if mode in {"deprecated", "blocked"} else []
        if (result is not None or len(session.calls) != 1 or warned != expected
                or session.calls[0] != (FIXTURE_ORIGIN + "/api/sdk/version-check", {"sdk_version": "0.27.3"}, 5)
                or session.observed_status != (mode if accepted else None)):
            raise ValueError(f"Unexpected version-helper behavior in case {mode}")
        cases[mode] = {"fixture_check": "PASS", "payload_observed": accepted,
                       "deprecation_warning": bool(warned)}
    return {"sdk_sdist_sha256": SDK_SHA256, "cases": cases,
            "provider_calls": 0, "sdk_rest_mcp_parity": "NOT_RUN",
            "live_enabled": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdist", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.sdist), sort_keys=True, indent=2))
