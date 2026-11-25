_SEQ = 0


def _next_id() -> int:
    global _SEQ
    _SEQ += 1
    return _SEQ


def v1_create_order(body: dict) -> dict:
    """Legacy v1 order handler (HTTP 200)."""
    oid = _next_id()
    return {
        "order_id": f"ord_v1_{oid}",
        "account_id": body.get("account_id", ""),
        "amount": body.get("amount", 0),
        "version": "v1",
    }


def v2_create_order(body: dict) -> dict:
    """New v2 order handler (HTTP 201, structured money)."""
    oid = _next_id()
    amount = body.get("amount", 0)
    return {
        "id": f"ord_v2_{oid}",
        "account_id": body.get("account_id", ""),
        "amount_cents": int(round(float(amount) * 100)),
        "currency": body.get("currency", "VND"),
        "version": "v2",
    }
