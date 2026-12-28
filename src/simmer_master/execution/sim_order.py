"""SIM order contract and isolated fixture/provider dispatch lanes."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import json
import re
from time import monotonic

import anyio
import httpx

from ..operating_mode import OperatingMode, select_profile
from ..policy import PROVIDER_ORIGIN
from ..provider_http import HttpResponse, ProviderError, _MAX_BODY, _json_object, _status_error
from ..storage.journal import (
    GRANT, SCOPE, Journal, JournalDenied, StrategyAuthorizationDenied, journal_scope, match,
)
from .sim_kill_switch import AutomationKillSwitch
from ..quantities import MAX_QUANTITY_CHARS, _positive_quantity

_ROUTE = PROVIDER_ORIGIN + "/api/sdk/trade"
_BASE = {"market_id", "action", "side", "venue", "dry_run", "idempotency_key"}


def deny(code):
    raise ProviderError(code, "SIM order was not authorized or verified.")


class AmbiguousOrder(ProviderError):
    """``cause`` says why the outcome is unknown, for the operator: a fixed code, and for an answer
    that was not understood the name of the field. It never says that the order was refused."""
    def __init__(self, operation_id, *, http_status=None, cause=None):
        super().__init__("AMBIGUOUS_COMMIT", "No repeat SIM write; use the local operation status.",
                         status=http_status, phase="provider_response" if http_status is not None else None)
        self.operation_id, self.cause = operation_id, cause


def ref(value):
    return "sha256:" + hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class Order:
    market: str
    side: str
    action: str
    quantity: str
    key: str
    dry_run: bool

    @classmethod
    def parse(cls, args):
        if type(args) is not dict or not _BASE <= args.keys():
            deny("VALIDATION_ERROR")
        if args["venue"] != "sim" or type(args["dry_run"]) is not bool:
            deny("POLICY_DENIED")
        action, side = args["action"], args["side"]
        if action not in ("buy", "sell") or side not in ("yes", "no"):
            deny("VALIDATION_ERROR")
        quantity_field = "amount" if action == "buy" else "shares"
        if set(args) != _BASE | {quantity_field}:
            deny("VALIDATION_ERROR")
        market, key = args["market_id"], args["idempotency_key"]
        if (type(market) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", market)
                or type(key) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key)):
            deny("VALIDATION_ERROR")
        try:
            qty = _positive_quantity(args[quantity_field])
        except ValueError:
            deny("VALIDATION_ERROR")
        return cls(market, side, action, qty, key, args["dry_run"])

    def wire_key(self):
        # Separate preview deduplication from an actual execution.
        prefix = "sm-preview-" if self.dry_run else "sm-order-"
        return prefix + hashlib.sha256(self.key.encode("ascii")).hexdigest()

    def _render_wire(self, *, single):
        # Both call sites already revalidate the Order before rendering.
        # Keep key order stable: the original bytes bind journal intents.
        if single:
            fields = {"market_id": self.market, "side": self.side, "action": self.action,
                      "venue": "sim", "dry_run": self.dry_run, "idempotency_key": self.wire_key()}
        else:
            fields = {"market_id": self.market, "action": self.action, "side": self.side}
        name = "amount" if self.action == "buy" else "shares"
        # Provider schema uses a JSON number. Render an exactly validated decimal
        # rather than rounding through float or passing an upstream string.
        return (json.dumps(fields, sort_keys=single, separators=(",", ":"), ensure_ascii=True)[:-1]
                + ',"' + name + '":' + self.quantity + "}").encode("ascii")

    def wire(self):
        return self._render_wire(single=True)


@dataclass(frozen=True)
class SimOrderLimits:
    """Optional operator ceilings, never a provider entitlement or routing input."""
    max_buy_sim: str | None = None
    max_sell_shares: str | None = None

    def __post_init__(self):
        for name in ("max_buy_sim", "max_sell_shares"):
            value = getattr(self, name)
            if value is not None:
                try:
                    value = _positive_quantity(value)
                except ValueError:
                    raise ValueError("Invalid trusted SIM order limit") from None
                object.__setattr__(self, name, value)

    @classmethod
    def from_mapping(cls, config):
        if type(config) is not dict or set(config) - {"max_buy_sim", "max_sell_shares"}:
            raise ValueError("Invalid trusted SIM order limits")
        return cls(**config)

    def verify(self, order):
        maximum = self.max_buy_sim if order.action == "buy" else self.max_sell_shares
        if maximum is not None and Decimal(order.quantity) > Decimal(maximum):
            deny("POLICY_DENIED")


_MAX_OPERATOR_CONFIG_BYTES = 4096


def _unique_config_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate operator configuration field")
        result[key] = value
    return result


def _reject_config_number(_):
    raise ValueError("Operator limits must be decimal strings")


def parse_sim_operator_config(raw: bytes) -> SimOrderLimits:
    """Parse trusted local configuration, never an MCP request argument."""
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_OPERATOR_CONFIG_BYTES:
        raise ValueError("Invalid SIM operator configuration")
    try:
        config = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_config_pairs,
                            parse_int=_reject_config_number, parse_float=_reject_config_number,
                            parse_constant=_reject_config_number)
        keys = {"mode", "venue", "limits"}
        if type(config) is not dict or set(config) not in (keys, keys | {"schema_version"}):
            raise ValueError("Invalid operator configuration fields")
        version = config.get("schema_version", "1")
        if type(version) is not str or version != "1":
            raise ValueError("Unsupported operator configuration version")
        if select_profile(config["mode"], venue=config["venue"]).mode is not OperatingMode.SIM:
            raise ValueError("Expected SIM operator profile")
        return SimOrderLimits.from_mapping(config["limits"])
    except (ValueError, RecursionError):
        raise ValueError("Invalid SIM operator configuration") from None


def export_sim_operator_config(limits: SimOrderLimits) -> bytes:
    """Canonical SIM policy v1, without secrets, consent or transport permissions."""
    if type(limits) is not SimOrderLimits:
        raise ValueError("Exact trusted SIM order limits required")
    result = {
        "schema_version": "1", "mode": "SIM", "venue": "sim",
        "limits": {"max_buy_sim": limits.max_buy_sim, "max_sell_shares": limits.max_sell_shares},
    }
    return json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _preflight_denied(reason, cause=None):
    raise ProviderError("BLOCKED_AUTHORIZATION", reason, phase="local_preflight") from cause


def _require_live_disabled(document, *, source, required):
    """LIVE hard block: the provider real-money flag must be exactly ``False``.

    Simmer Support (15/12/2026, #88) states that ``sdk_real_trading_enabled``
    on ``GET /api/sdk/settings`` is the real-money switch and recommends keeping
    it ``false``. A missing, null, non-boolean or true value is a denial. The
    agent field ``real_trading_enabled`` only means "claimed" and never
    substitutes for this check.
    """
    if not required and "sdk_real_trading_enabled" not in document:
        return
    if document.get("sdk_real_trading_enabled") is not False:
        _preflight_denied("Cannot establish no-LIVE: the provider SDK real-trading setting "
                          "is not explicitly off (" + source + ").")


def _read_sim_write_settings(pin, key):
    """Read fixed authenticated GETs and enforce the LIVE hard block before identity.

    ``trading_paused`` is deliberately not a SIM gate: Simmer Support states that
    SIM BUY/SELL and SIM automatic exits do not check it (it protects real-money
    orders). SIM therefore stays operational while the account is paused; the
    local automation kill switch is ``execution.sim_kill_switch``.
    """
    deadline = monotonic() + 6
    transport = httpx.HTTPTransport(retries=0, trust_env=False)
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json",
               "Accept-Encoding": "identity"}

    def fetch(client, path):
        with client.stream("GET", PROVIDER_ORIGIN + path, headers=headers) as response:
            if response.status_code != 200:
                # The refusal stays local; the provider's status is only its chained cause.
                _preflight_denied("Could not verify SIM write settings from the provider.",
                                  _status_error(HttpResponse(response.status_code, dict(response.headers), b"")))
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                _preflight_denied("Could not verify SIM write settings from the provider.")
            data = bytearray()
            for chunk in response.iter_raw():
                if monotonic() > deadline or len(data) + len(chunk) > 65_536:
                    _preflight_denied("Provider SIM write preflight exceeded its read budget.")
                data.extend(chunk)
            if monotonic() > deadline:
                _preflight_denied("Provider SIM write preflight exceeded its read budget.")
            return _json_object(HttpResponse(200, dict(response.headers), bytes(data)))

    try:
        with httpx.Client(trust_env=False, follow_redirects=False, transport=transport,
                          timeout=httpx.Timeout(2.0)) as client:
            # Account settings may echo the real-money flag; any value other
            # than False there is a conflict and a denial. Its pause is ignored.
            account = fetch(client, "/api/sdk/user/settings")
            _require_live_disabled(account, source="account settings", required=False)
            # Authoritative real-money flag (Simmer Support, GET /api/sdk/settings).
            settings = fetch(client, "/api/sdk/settings")
            _require_live_disabled(settings, source="SDK settings", required=True)
            identity = fetch(client, "/api/sdk/agents/me")
    except ProviderError as exc:
        if exc.phase == "local_preflight":
            raise
        _preflight_denied("Could not verify the provider SIM write preflight schema.")
    except httpx.RequestError:
        _preflight_denied("Could not read the provider SIM write preflight.")
    except Exception:
        # Fail closed: any unexpected failure while verifying is a denial,
        # never a reason to continue towards the order POST.
        _preflight_denied("Could not complete the provider SIM write preflight.")
    return settings, identity


def _verify_provider_sim_scope(pin, key):
    # This examines fresh service facts, not an operator flag, dry-run, custom
    # header, or asserted wallet balance. POST itself keeps fixed venue=sim.
    settings, identity = _read_sim_write_settings(pin, key)
    # Defence in depth: the reader already enforced this before reading identity.
    _require_live_disabled(settings, source="SDK settings", required=True)
    # Agent eligibility ("claimed") never selects a real venue or the SIM route.
    if type(identity.get("real_trading_enabled")) is not bool:
        _preflight_denied("Invalid provider agent real-trading flag.")
    actual = identity.get("agent_id")
    if (type(actual) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", actual)
            or not hmac.compare_digest(actual, pin)):
        _preflight_denied("Provider identity does not match the authorized SIM agent.")


def _require_lane(post, pin, key):
    """Check exact lane type and snapshot any fixture transport for this call."""
    if type(post) is SimPost:
        transport = post.transport
        if type(transport) is not httpx.MockTransport:
            deny("BLOCKED_AUTHORIZATION")
        return transport
    if type(post) is ProviderSimPost:
        if (type(pin) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", pin)
                or type(key) is not str or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", key)):
            deny("BLOCKED_AUTHORIZATION")
        _verify_provider_sim_scope(pin, key)
        return None
    deny("BLOCKED_AUTHORIZATION")


class SimPost:
    """Fixed HTTPS endpoint, bounded response, no redirects or ambient credentials.

    This exact class is fixture-only. The distinct ProviderSimPost lane
    qualifies the authenticated provider profile and does not send previews.
    """
    def __init__(self, *, timeout=10, transport=None):
        if type(timeout) not in (int,float) or not 0 < timeout <= 30:
            raise ValueError("Invalid SIM order timeout")
        self.timeout, self.transport = timeout, transport

    def require_offline(self):
        if type(self.transport) is not httpx.MockTransport:
            deny("BLOCKED_AUTHORIZATION")

    def require_lane(self, pin, key):
        _require_lane(self, pin, key)

    def _checked_wire(self, order, key):
        if type(order) is not Order or type(key) is not str or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", key):
            deny("BLOCKED_AUTHORIZATION")
        quantity = {"amount" if order.action == "buy" else "shares": order.quantity}
        if order != Order.parse(dict(market_id=order.market, side=order.side, action=order.action,
                            idempotency_key=order.key, dry_run=order.dry_run, venue="sim", **quantity)):
            deny("VALIDATION_ERROR")
        if type(self) is ProviderSimPost and order.dry_run:
            deny("POLICY_DENIED")
        return order.wire()

    def send(self, order, key, *, pin=None, admission=None):
        # The async boundary validates the lane immediately before creating
        # the transport. Do not fetch the same provider settings twice here.
        return anyio.run(SimPost._post, self, order, key, pin, admission)

    async def _post(self, order, key, pin, admission=None):
        transport = _require_lane(self, pin, key)
        # Reconstruct the wire bytes inside the checked boundary; never accept
        # arbitrary JSON or caller-supplied headers, URL or native SDK.
        wire = SimPost._checked_wire(self, order, key)
        return await _fixed_sim_post(wire, key, self.timeout, fixture_transport=transport, admission=admission)


async def _fixed_sim_post(wire, key, timeout, *, fixture_transport=None, capture_non_success=False, admission=None):
    """Fixed SIM HTTPS boundary; only called after an exact wire validation."""
    # The provider lane never uses a configurable transport, CA path,
    # proxy, signer, ambient environment, redirect or retry.
    transport = (httpx.AsyncHTTPTransport(retries=0, trust_env=False)
                 if fixture_transport is None else fixture_transport)
    try:
        with anyio.fail_after(timeout):
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                  timeout=httpx.Timeout(timeout, connect=min(3.0,timeout)),
                  transport=transport) as client:
                with admission() if admission is not None else nullcontext():
                    async with client.stream("POST", _ROUTE, content=wire, headers={
                            "Authorization": "Bearer " + key, "Content-Type": "application/json",
                            "Accept": "application/json", "Accept-Encoding": "identity"}) as response:
                        data = bytearray()
                        if response.status_code == 200 or capture_non_success:
                            if response.headers.get("content-encoding", "identity").lower() != "identity":
                                deny("BLOCKED_PROVIDER_CONTRACT")
                            async for chunk in response.aiter_bytes(chunk_size=4096):
                                data.extend(chunk)
                                if len(data) > _MAX_BODY:
                                    break
                        return HttpResponse(response.status_code, dict(response.headers), bytes(data))
    except (TimeoutError, httpx.TimeoutException):
        deny("TIMEOUT")
    except httpx.RequestError:
        deny("UPSTREAM_UNAVAILABLE")


class ProviderSimPost(SimPost):
    """Fixed SIM HTTPS transport with separately verified provider settings."""
    def __init__(self, *, timeout=30):
        # The provider's own advice for trades. On 28/12 it took 7 s only to record one, and more to answer.
        super().__init__(timeout=timeout)



def _number(value, *, positive=False, max_value=None):
    if type(value) not in (int, Decimal):
        deny("BLOCKED_PROVIDER_CONTRACT")
    n = Decimal(value)
    if not n.is_finite() or n < 0 or (max_value is not None and n > max_value):
        deny("BLOCKED_PROVIDER_CONTRACT")
    if n.is_zero():
        if positive:
            deny("BLOCKED_PROVIDER_CONTRACT")
        return "0"
    # Bound fixed-point expansion before formatting an untrusted JSON exponent.
    if not -(MAX_QUANTITY_CHARS - 2) <= n.adjusted() < MAX_QUANTITY_CHARS:
        deny("BLOCKED_PROVIDER_CONTRACT")
    encoded = format(n, "f")
    if "." in encoded:
        encoded = encoded.rstrip("0").rstrip(".")
    if len(encoded) > MAX_QUANTITY_CHARS:
        deny("BLOCKED_PROVIDER_CONTRACT")
    return encoded


def _unread(field):
    """A fixed field name, never what the provider wrote in it."""
    raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "SIM order was not authorized or verified.", phase="response_" + field)


def _field(row, field, **limits):
    try:
        return _number(row.get(field), **limits)
    except ProviderError:
        _unread(field)


def _cause(exc):
    if not isinstance(exc, ProviderError):
        return "LOCAL_ERROR"
    phase = exc.phase if type(exc.phase) is str and exc.phase.startswith("response_") else None
    return exc.code + (":" + phase.removeprefix("response_") if phase else "")


def project(response, request):
    return _project(response, request)


def _same_number(value, other):
    """Both travel as JSON numbers: beyond a double their digits are not a difference."""
    return float(value) == float(other)


def _project(response, request, *, provider_pin=None):
    if response.status != 200:
        raise _status_error(response)
    row = _json_object(response)
    # Scope is observed, never copied from the caller. A server that omits an
    # echo can only supply a provisional history lookup reference.
    if row.get("success") is not True:
        _unread("success")
    if row.get("market_id") != request.market:
        _unread("market_id")
    if row.get("side") != request.side:
        _unread("side")
    if provider_pin is not None and "agent_id" in row and row["agent_id"] != provider_pin:
        _unread("agent_id")
    expected = {"venue": "sim", "action": request.action, "dry_run": request.dry_run}
    missing_scope = False
    for field, value in expected.items():
        if field not in row and provider_pin is not None and request.dry_run is False:
            missing_scope = True
        elif type(row.get(field)) is not type(value) or row[field] != value:
            _unread(field)
    if request.dry_run:
        if row.get("trade_id") is not None:
            deny("BLOCKED_PROVIDER_CONTRACT")
        return None, None, None
    trade_id = row.get("trade_id")
    if type(trade_id) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", trade_id):
        _unread("trade_id")
    # A BUY commits a spend, not a share count; price determines the latter.
    # A SELL is explicitly bounded by the quantity the operator authorized.
    field = "shares_bought" if request.action == "buy" else "shares_sold"
    opposite = "shares_sold" if request.action == "buy" else "shares_bought"
    if row.get(opposite) is not None and _field(row, opposite) != "0":  # null: not published
        _unread(opposite)
    quantity = _field(row, field, positive=True)
    if request.action == "sell" and _same_number(quantity, request.quantity):
        quantity = request.quantity
    elif request.action == "sell" and Decimal(quantity) > Decimal(request.quantity):
        _unread(field)
    # Do not call post-trade market price an execution price.
    _field(row, "new_price", max_value=Decimal(1))
    full = row.get("fill_status") == "filled"
    if request.action == "sell":
        full = full and Decimal(quantity) == Decimal(request.quantity)
    else:
        spend = _field(row, "cost", positive=True)
        same = _same_number(spend, request.quantity)
        if not same and Decimal(spend) > Decimal(request.quantity):
            _unread("cost")
        full = full and same
    return trade_id, quantity if full and not missing_scope else None, None


class SimOrders:
    """Application boundary. No network adapter is constructed by CLI config.

    'attest' is a separately scoped read-only observer. Its optional returned
    digest must attest corroborating SIM trade/ledger evidence, not the POST.
    """
    def __init__(self, *, journal, pin, api_key, identity, permit, post, attest=None, limits=None,
                 kill_switch=None):
        if limits is not None and type(limits) is not SimOrderLimits:
            raise ValueError("Exact trusted SIM order limits required")
        if kill_switch is not None and type(kill_switch) is not AutomationKillSwitch:
            raise ValueError("Exact local SIM automation kill switch required")
        self.limits = SimOrderLimits() if limits is None else limits
        # Local stop for SIM automations only; never a LIVE gate (see sim_kill_switch).
        self.kill_switch = kill_switch
        self.journal, self.pin, self.api_key = journal, pin, api_key
        self.identity, self.permit, self.post, self.attest = identity, permit, post, attest
        self.strategy_grant = None

    @classmethod
    def from_operator_config(cls, config: bytes, *, journal, pin, api_key,
                             identity, permit, post, attest=None):
        """Construct with operator policy; authorization remains separate."""
        return cls(journal=journal, pin=pin, api_key=api_key, identity=identity,
                   permit=permit, post=post, attest=attest,
                   limits=parse_sim_operator_config(config))

    @classmethod
    def for_strategy(cls, *, journal, pin, api_key, identity, post, strategy, grant_id,
                     attest=None, limits=None, kill_switch=None):
        """Bind an operator-selected persistent grant outside request data."""
        if type(journal) is not Journal or journal_scope(pin) != journal.scope:
            raise JournalDenied("Strategy orders require the agent's dedicated journal")
        match(SCOPE, strategy)
        match(GRANT, grant_id)
        orders = cls(journal=journal, pin=pin, api_key=api_key, identity=identity, permit=None,
                     post=post, attest=attest, limits=limits, kill_switch=kill_switch)
        orders.strategy_grant = strategy, grant_id
        return orders

    def call(self, **args):
        return self._call(args)

    def _call(self, args, *, before_claim=None, admit=None):
        request = Order.parse(args)
        strategy_grant = self.strategy_grant
        if not (type(self.pin) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", self.pin)
                and type(self.api_key) is str and re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", self.api_key)
                and type(self.post) in (SimPost, ProviderSimPost)):
            deny("BLOCKED_AUTHORIZATION")
        if strategy_grant is None:
            if request != self.permit:
                deny("BLOCKED_AUTHORIZATION")
        else:
            if request.dry_run or self.permit is not None:
                deny("BLOCKED_AUTHORIZATION")
            # Automated SIM orders stop while the local kill switch is engaged
            # (or unreadable), before journal, provider reads or network.
            # Fixed public code (POLICY_DENIED); the phase names the local switch.
            if self.kill_switch is not None and self.kill_switch.halted():
                raise ProviderError("POLICY_DENIED", "SIM automation kill switch is engaged.",
                                    phase="local_kill_switch")
            strategy, grant_id = strategy_grant
            scope = dict(agent=self.pin, strategy=strategy, market=request.market, side=request.side,
                         action=request.action, quantity=request.quantity)
            try:
                self.journal.authorize_sim_strategy(grant_id, **scope)
            except JournalDenied:
                deny("BLOCKED_AUTHORIZATION")
        _require_lane(self.post, self.pin, self.api_key)
        self.limits.verify(request)
        SimPost._checked_wire(self.post, request, self.api_key)
        account = self.identity()
        if (type(account) is not dict or type(account.get("agent_id")) is not str
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", account["agent_id"])
                or not hmac.compare_digest(account["agent_id"], self.pin)
                or (type(self.post) is SimPost and account.get("real_trading_enabled") is not False)):
            deny("SCOPE_DENIED")
        if request.dry_run:
            response = SimPost.send(self.post, request, self.api_key, pin=self.pin,
                                    admission=None if admit is None else lambda: admit(lambda: None))
            project(response, request)
            return self._result(request, "preview", None, None, None, None, False)
        if strategy_grant is not None and self.kill_switch is not None and self.kill_switch.halted():
            # Re-checked after the (slow) preflight and before the journal
            # prepare/claim, so a --halt issued meanwhile stops this order too.
            raise ProviderError("POLICY_DENIED", "SIM automation kill switch is engaged.",
                                phase="local_kill_switch")
        intent = hashlib.sha256(request.wire()).hexdigest()
        try:
            if strategy_grant is None:
                op = self.journal.prepare(request.key, intent, venue="sim")
            else:
                op = self.journal.prepare_sim_strategy_attempt(request.key, intent, grant_id, **scope)
        except StrategyAuthorizationDenied:
            deny("BLOCKED_AUTHORIZATION")
        except JournalDenied:
            deny("IDEMPOTENCY_CONFLICT")
        # Reject known replays before the transport performs its second
        # preflight or allocates an async client. This read is not admission:
        # racing requests still contend at the atomic claim below.
        if self.journal.sim_intent_checkpoint(op, intent) != (0, "PREPARED"):
            raise AmbiguousOrder(op) from None
        if before_claim is not None:
            before_claim(op, request)
        admitted = False

        def claim():
            nonlocal admitted
            if strategy_grant is not None and self.kill_switch is not None and self.kill_switch.halted():
                raise ProviderError("POLICY_DENIED", "SIM automation kill switch is engaged.",
                                    phase="local_kill_switch")
            try:
                if strategy_grant is None:
                    claimed = self.journal.claim_sim_attempt(op, intent)
                else:
                    claimed = self.journal.claim_sim_attempt(op, intent, strategy_grant=grant_id)
            except JournalDenied:
                deny("BLOCKED_AUTHORIZATION")
            if not claimed:
                raise AmbiguousOrder(op) from None
            admitted = True

        @contextmanager
        def local_claim():
            claim()
            yield

        response = None
        try:
            response = SimPost.send(self.post, request, self.api_key, pin=self.pin,
                                    admission=local_claim if admit is None else lambda: admit(claim, op))
            trade_id, quantity, price = _project(
                response, request, provider_pin=self.pin if type(self.post) is ProviderSimPost else None)
        except Exception as exc:
            if not admitted:
                raise
            # Even a timeout, response drift or HTTP error ends this write
            # attempt. Never propagate an indication that automatic retry is safe.
            # Expose only an observed HTTP status, never upstream message/headers
            # or a claim that the write was rejected or can be safely retried.
            observed = response.status if type(self.post) is ProviderSimPost and type(response) is HttpResponse else None
            if type(observed) is not int or not 100 <= observed <= 599:
                observed = None
            # 102-B: a provider trade reference in an unaccepted response is
            # kept as a lookup key for read-only reconciliation (ESITO INCERTO).
            if type(self.post) is ProviderSimPost:
                self._keep_uncertain_reference(op, intent, response)
            raise AmbiguousOrder(op, http_status=observed, cause=_cause(exc)) from None
        receipt = ref(("simmer-sim-trade:" + trade_id).encode("ascii"))
        if type(self.post) is ProviderSimPost:
            # INVIATO: the accepted reference is bound exclusively to this
            # attempt before anything is reported. A reference already bound
            # elsewhere makes the outcome uncertain, never a second receipt.
            # (The fixture lane is confirmed only by its offline attestation.)
            try:
                bound = self.journal.bind_sim_acknowledgement(op, intent, receipt[7:])
            except Exception:
                bound = False
            if not bound:
                raise AmbiguousOrder(op, cause="RECEIPT_NOT_BOUND") from None
        try:
            # The fixture callback is not valid provider evidence. The
            # authenticated fill/ledger binding must be qualified separately.
            proof = self.attest(request, trade_id) if type(self.post) is SimPost and self.attest else None
            if quantity is not None and type(proof) is str and re.fullmatch(r"[0-9a-f]{64}", proof):
                self.journal.reconcile(op, verdict="CONFIRMED", observation_hash=proof)
                return self._result(request, "filled", op, receipt, quantity, price, True)
        except Exception:
            pass  # The journal retains the ambiguous state. No compensation.
        return self._result(request, "submitted", op, receipt, None, None, False)

    def _keep_uncertain_reference(self, op, intent, response):
        """Best effort, local only: never raises, never sends, never retries."""
        try:
            if type(response) is not HttpResponse or response.status != 200:
                return
            trade_id = _json_object(response).get("trade_id")
            if type(trade_id) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", trade_id):
                digest = hashlib.sha256(("simmer-sim-trade:" + trade_id).encode("ascii")).hexdigest()
                self.journal.record_sim_uncertain_receipt(op, intent, digest)
        except Exception:
            pass

    @staticmethod
    def _result(req, state, op, receipt, quantity, price, confirmed):
        return {
            "state": state, "currency": "SIM", "request_key": req.key, "receipt_ref": receipt,
            "reconciliation": "not_applicable" if req.dry_run else "confirmed" if confirmed else "pending",
            "legs": [{"leg_ref": op or "sim-preview", "state": state, "receipt_ref": receipt,
                      "filled_shares": quantity, "fill_price": price}],
            "atomicity": "not_asserted",
        }
