from fastapi import HTTPException

CAPABILITIES: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "organization.manage",
            "members.manage",
            "applications.manage",
            "payments.read",
            "orders.write",
            "transactions.review",
            "devices.manage",
            "receivers.manage",
            "api_keys.manage",
            "webhooks.manage",
            "audit.read",
            "analytics.read",
        }
    ),
    "admin": frozenset(
        {
            "members.manage",
            "applications.manage",
            "payments.read",
            "orders.write",
            "transactions.review",
            "devices.manage",
            "receivers.manage",
            "api_keys.manage",
            "webhooks.manage",
            "audit.read",
            "analytics.read",
        }
    ),
    "developer": frozenset({"payments.read", "orders.write", "api_keys.manage", "webhooks.manage"}),
    "finance": frozenset({"payments.read", "transactions.review", "audit.read", "analytics.read"}),
    "support": frozenset({"payments.read"}),
    "viewer": frozenset({"payments.read", "analytics.read"}),
}


def require_capability(role: str, capability: str) -> None:
    if capability not in CAPABILITIES.get(role, frozenset()):
        raise HTTPException(403, "FORBIDDEN")
