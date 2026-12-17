"""Append-only evidence for a certification run (redacted, private files)."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path

from .catalog import BY_ID, GROUPS, RESULTS


def digest(value):
    """Stable digest of a state snapshot, so raw account data need not be kept."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


_STATE_VIEW = ("position", "other_side", "balance", "outside_sha256")


def state_view(state):
    """What a state snapshot may leave in the evidence: no trade rows, no account dump."""
    if state is None:
        return None
    if not isinstance(state, dict):
        return {"sha256": digest(state)}
    view = {k: state[k] for k in _STATE_VIEW if k in state}
    if "trades" in state:
        view["trade_count"] = len(state["trades"])
    return view


class EvidenceLog:
    def __init__(self, out_dir, *, redactor, meta):
        self.dir = Path(out_dir)
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.dir.is_symlink() or self.dir.stat().st_mode & 0o077:
            raise ValueError("Evidence directory must be private (0700)")
        self.redact = redactor
        self.meta = redactor(dict(meta))
        self.path = self.dir / "evidence.jsonl"
        self.results = {}

    def record(self, case_id, result, *, evidence=None, state_before=None, state_after=None,
               sim_trade_id=None, note=""):
        if case_id not in BY_ID or result not in RESULTS:
            raise ValueError("Unknown case or result")
        case = BY_ID[case_id]
        if result == "PASS" and case.mode == "NOT_VERIFIABLE":
            raise ValueError("A NOT_VERIFIABLE case can never be recorded as PASS")
        entry = {
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "case_id": case_id, "group": case.group, "mode": case.mode,
            "requirement": case.requirement, "interface": case.interface, "endpoint": case.endpoint,
            "result": result, "note": note,
            "state_before": state_view(state_before), "state_after": state_view(state_after),
            "state_before_sha256": digest(state_before) if state_before is not None else None,
            "state_after_sha256": digest(state_after) if state_after is not None else None,
            "evidence": evidence, "sim_trade_id": sim_trade_id,
        }
        line = json.dumps(self.redact(entry), sort_keys=True, default=str)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, (line + "\n").encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        self.results[case_id] = result
        return entry

    def summary(self, mode_cases):
        """Write summary.json and REPORT.md; cases not executed are NOT_RUN."""
        rows = [(c, self.results.get(c, "NOT_RUN")) for c in mode_cases]
        counts = {r: sum(1 for _, x in rows if x == r) for r in RESULTS}
        summary = {"meta": self.meta, "counts": counts, "results": dict(rows)}
        self._write("summary.json", json.dumps(summary, indent=2, sort_keys=True))
        lines = ["# Provider certification run", "",
                 "Meta: `" + json.dumps(self.meta, sort_keys=True) + "`", "",
                 "| Case | Group | Mode | Requirement | Result |", "| --- | --- | --- | --- | --- |"]
        for case_id, result in rows:
            case = BY_ID[case_id]
            lines.append(f"| {case_id} | {case.group}. {GROUPS[case.group]} | {case.mode} | "
                         f"{case.requirement} | {result} |")
        lines += ["", "Counts: " + ", ".join(f"{k}={v}" for k, v in counts.items()),
                  "", "A NOT_RUN or NOT_VERIFIABLE case is never a PASS."]
        self._write("REPORT.md", "\n".join(lines) + "\n")
        return summary

    def _write(self, name, text):
        path = self.dir / name
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, self.redact(text).encode())
        finally:
            os.close(fd)
