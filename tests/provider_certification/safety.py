"""Non-negotiable guards for the authentic certification modes.

Every authentic run (READ_ONLY, SIM_WRITE) goes through these checks. A guard
that cannot be satisfied stops the run before any provider write.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import re
import time

from .catalog import SIM_WRITE_IDS

# Environment markers of automated runners: authentic modes never run there.
CI_MARKERS = ("CI", "GITHUB_ACTIONS", "BUILDKITE", "GITLAB_CI", "JENKINS_URL", "TF_BUILD")
# Hard ceilings of the suite itself, below any owner authorization.
MAX_BUYS_PER_RUN = 3
MAX_BUY_AMOUNT_SIM = Decimal("10")
MIN_WRITE_INTERVAL_S = 125  # Free plan SIM cooldown is 120 s (Support, #88); 5 s margin.
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
AGENT = re.compile(r"[A-Za-z0-9_.-]{1,128}")
RUN_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


class CertificationRefused(Exception):
    """A guard refused the run. ``code`` is fixed; no provider text is relayed."""

    def __init__(self, code, detail=""):
        super().__init__(code + (": " + detail if detail else ""))
        self.code = code
        self.detail = detail


def refuse_in_ci(env):
    present = [name for name in CI_MARKERS if env.get(name)]
    if present:
        raise CertificationRefused("AUTHENTIC_MODE_IN_AUTOMATION", ",".join(present))


def require_live_off(settings):
    """``GET /api/sdk/settings``: the real-money flag must be the boolean False."""
    if type(settings) is not dict or "sdk_real_trading_enabled" not in settings:
        raise CertificationRefused("LIVE_NOT_PROVABLY_OFF", "flag missing")
    if settings["sdk_real_trading_enabled"] is not False:
        raise CertificationRefused("LIVE_NOT_PROVABLY_OFF", "flag is not the boolean false")


def require_no_live_conflict(user_settings):
    """``GET /api/sdk/user/settings`` may echo the flag; any value but False conflicts."""
    if type(user_settings) is not dict:
        raise CertificationRefused("LIVE_NOT_PROVABLY_OFF", "account settings unreadable")
    if "sdk_real_trading_enabled" in user_settings and user_settings["sdk_real_trading_enabled"] is not False:
        raise CertificationRefused("LIVE_NOT_PROVABLY_OFF", "account settings conflict")


def require_pinned_agent(identity, pin):
    """The key's agent must be the pinned one, claimed (bool) and not suspended."""
    if type(identity) is not dict or identity.get("agent_id") != pin:
        raise CertificationRefused("AGENT_MISMATCH")
    if type(identity.get("real_trading_enabled")) is not bool:
        raise CertificationRefused("AGENT_CONTRACT", "claimed flag is not boolean")
    status = identity.get("status")
    if type(status) is str and status.lower() in ("suspended", "disabled", "banned", "inactive"):
        raise CertificationRefused("AGENT_SUSPENDED")


_SECRET_KEYS = re.compile(r"(key|secret|token|private|signature|seed|mnemonic|password|authorization|wallet|address)",
                          re.IGNORECASE)
_BEARER = re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]+")
_HEX_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40,}")


class Redactor:
    """Removes secrets from anything that is logged or written as evidence."""

    def __init__(self, secrets=()):
        self.secrets = tuple(s for s in secrets if type(s) is str and len(s) >= 4)

    def text(self, value):
        for secret in self.secrets:
            value = value.replace(secret, "[REDACTED]")
        value = _BEARER.sub("Bearer [REDACTED]", value)
        return _HEX_ADDRESS.sub("0x[REDACTED]", value)

    def __call__(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {k: ("[REDACTED]" if isinstance(k, str) and _SECRET_KEYS.search(k) and v is not None
                        else self(v)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self(v) for v in value]
        return value


def _utc(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        raise CertificationRefused("AUTHORIZATION_INVALID", "expires_at must be UTC 'YYYY-MM-DDTHH:MM:SSZ'")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class SimWriteAuthorization:
    """Owner-written, single-run authorization for virtual $SIM writes.

    File (never an MCP or CLI value except its path)::

        {"schema_version": "1", "run_id": "...", "agent_id": "...",
         "market_id": "<uuid>", "side": "yes"|"no", "buy_amount_sim": "1",
         "max_buys": 1, "expires_at": "2026-12-20T00:00:00Z",
         "cases": ["SW-KILL-01", "SW-LIFE-01", ...]}
    """
    run_id: str
    agent_id: str
    market_id: str
    side: str
    buy_amount_sim: str
    max_buys: int
    expires_at: datetime
    cases: tuple

    FIELDS = frozenset({"schema_version", "run_id", "agent_id", "market_id", "side", "buy_amount_sim",
                        "max_buys", "expires_at", "cases"})

    @classmethod
    def parse(cls, raw, *, now=None):
        now = now or datetime.now(timezone.utc)
        try:
            data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        except (ValueError, UnicodeDecodeError):
            raise CertificationRefused("AUTHORIZATION_INVALID", "not JSON") from None
        if type(data) is not dict or set(data) != cls.FIELDS or data["schema_version"] != "1":
            raise CertificationRefused("AUTHORIZATION_INVALID", "fields")
        run_id, agent, market, side = data["run_id"], data["agent_id"], data["market_id"], data["side"]
        if not (type(run_id) is str and RUN_ID.fullmatch(run_id)):
            raise CertificationRefused("AUTHORIZATION_INVALID", "run_id")
        if not (type(agent) is str and AGENT.fullmatch(agent)):
            raise CertificationRefused("AUTHORIZATION_INVALID", "agent_id")
        if not (type(market) is str and UUID.fullmatch(market)):
            raise CertificationRefused("AUTHORIZATION_INVALID", "market_id")
        if side not in ("yes", "no"):
            raise CertificationRefused("AUTHORIZATION_INVALID", "side")
        amount = data["buy_amount_sim"]
        try:
            value = Decimal(amount) if type(amount) is str and re.fullmatch(r"\d+(\.\d{1,6})?", amount) else None
        except InvalidOperation:
            value = None
        if value is None or not 0 < value <= MAX_BUY_AMOUNT_SIM:
            raise CertificationRefused("AUTHORIZATION_INVALID", "buy_amount_sim")
        buys = data["max_buys"]
        if type(buys) is not int or not 0 <= buys <= MAX_BUYS_PER_RUN:
            raise CertificationRefused("AUTHORIZATION_INVALID", "max_buys")
        expires = _utc(data["expires_at"])
        if expires <= now:
            raise CertificationRefused("AUTHORIZATION_EXPIRED")
        cases = data["cases"]
        if (type(cases) is not list or not cases or len(set(cases)) != len(cases)
                or any(c not in SIM_WRITE_IDS for c in cases)):
            raise CertificationRefused("AUTHORIZATION_INVALID", "cases")
        return cls(run_id, agent, market, side, amount, buys, expires, tuple(cases))

    def require_valid(self, *, pin, now=None):
        if self.agent_id != pin:
            raise CertificationRefused("AUTHORIZATION_AGENT_MISMATCH")
        if self.expires_at <= (now or datetime.now(timezone.utc)):
            raise CertificationRefused("AUTHORIZATION_EXPIRED")


class BuyBudget:
    def __init__(self, maximum):
        if type(maximum) is not int or not 0 <= maximum <= MAX_BUYS_PER_RUN:
            raise ValueError("Invalid BUY budget")
        self.maximum, self.used = maximum, 0

    def consume(self):
        if self.used >= self.maximum:
            raise CertificationRefused("BUY_BUDGET_EXHAUSTED")
        self.used += 1


class Pacer:
    """Keeps every provider write at least MIN_WRITE_INTERVAL_S apart."""

    def __init__(self, *, interval=MIN_WRITE_INTERVAL_S, clock=time.monotonic, sleep=time.sleep):
        if interval < 120:
            raise ValueError("The SIM cooldown is 120 s")
        self.interval, self.clock, self.sleep, self.last = interval, clock, sleep, None
        self.history = []  # monotonic time of every paced attempt
        self.gaps = []  # from the end of an attempt to the start of the next (evidence for SW-FREE-01)

    def wait(self):
        if self.last is not None:
            remaining = self.interval - (self.clock() - self.last)
            if remaining > 0:
                self.sleep(remaining)
            self.gaps.append(self.clock() - self.last)
        self.last = self.clock()
        self.history.append(self.last)

    def done(self):
        """The provider may have executed the order as late as its answer: the cooldown starts here."""
        self.last = self.clock()
