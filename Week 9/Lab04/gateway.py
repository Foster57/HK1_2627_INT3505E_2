import hashlib
import logging
from flask import request

from handlers import v1_create_order, v2_create_order

# Config: flip V2_PERCENT through dashboard / feature flag
V2_PERCENT = 5
V2_COHORTS = {"beta", "internal"}
V2_FORCE_ACCOUNTS = {"acct_42", "acct_99"}

log = logging.getLogger("gateway")


def route_to_v2(body: dict) -> bool:
    """3-tier routing: (1) X-Cohort header, (2) allow-list, (3) deterministic hash %."""
    cohort = request.headers.get("X-Cohort", "").lower()
    if cohort in V2_COHORTS:
        return True

    acct = body.get("account_id", "")
    if acct in V2_FORCE_ACCOUNTS:
        return True

    if V2_PERCENT == 0:
        return False

    h = int(hashlib.md5(acct.encode()).hexdigest(), 16)
    return (h % 100) < V2_PERCENT


def dispatch(body: dict) -> tuple[str, dict]:
    """Dispatch order creation to v1 or v2 handler and log the chosen version."""
    if route_to_v2(body):
        log.info("routed account=%s handler=v2", body.get("account_id", ""))
        return "v2", v2_create_order(body)
    log.info("routed account=%s handler=v1", body.get("account_id", ""))
    return "v1", v1_create_order(body)
