"""PR10 read projection. Unscoped monitor routes intentionally do not run."""
from decimal import Decimal
from ..projections import fields, page, typed
from ..rest_reads import ProviderError, SimmerRestReads, _json_object
from .monitors import ratio
from .policy import RiskRefusal

RISK_DISPATCH = {
    "sm_get_user_settings": "user_settings",
    "sm_get_settings": "blocked",
    "sm_get_positions_monitors": "blocked",
    "sm_get_risk_alerts": "blocked",
    "sm_patch_user_settings": "review",
    "sm_post_settings": "review",
    "sm_post_positions_market_id_monitor": "review",
    "sm_delete_positions_market_id_monitor": "review",
    "sm_delete_risk_alerts_market_id_side": "review",
}


class RiskReads:
    def __init__(self, client):
        if type(client) is not SimmerRestReads or not client.risk_enabled:
            raise ValueError("Exact opt-in risk read transport required")
        self.client = client

    def user_settings(self):
        self.client._verify_sim_identity()
        row = _json_object(self.client._get("/api/sdk/user/settings"))
        values = {}
        for key in ("default_stop_loss_pct", "default_take_profit_pct"):
            value = row.get(key)
            if value is not None:
                try:
                    if type(value) not in (int, str, Decimal):
                        raise RiskRefusal("Unexpected provider type")
                    text = str(value)
                    if not 0 <= ratio(text) <= 1:
                        raise RiskRefusal("Out of range")
                except RiskRefusal:
                    raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "Invalid risk threshold unit") from None
                values[key] = ("decimal", text, "ratio")
        monitor = row.get("auto_risk_monitor_enabled")
        if monitor is not None:
            if type(monitor) is not bool:
                raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "Invalid monitor flag")
            values["auto_risk_monitor_enabled"] = ("boolean", monitor, None)
        if not values:
            raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "No documented settings observed")
        # Account-wide defaults only: not proof of SIM entitlement or a trigger.
        return typed("sdk-risk-settings.documented-v1",
                     [{"record_id":"account-risk-defaults", "fields":fields(**values)}],
                     page(1, total=1))

    @staticmethod
    def blocked():
        raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "No verified SIM projection for this upstream surface")

    @staticmethod
    def review(review_ref):
        raise ProviderError("POLICY_DENIED", "Settings and monitor mutations are not executable")
