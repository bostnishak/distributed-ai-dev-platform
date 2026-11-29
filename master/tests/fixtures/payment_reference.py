"""A correct payment handler, used only to prove that the platform's plumbing, test and runner are right."""

import hashlib
import hmac
import json
import os
import uuid

SECRET = os.environ.get("WEBHOOK_SECRET", "test-secret").encode()
payments, keys = {}, {}


def create(data, key):
    if not key or "card_number" in data:
        return 400, {"error": "idempotency key required; card numbers are not accepted"}
    if key in keys:
        return 200, payments[keys[key]]
    amount = data.get("amount")
    if type(amount) is not int or amount <= 0 or data.get("currency") not in ("TRY", "USD", "EUR"):
        return 400, {"error": "invalid"}
    if data.get("card_token") == "tok_decline":
        return 402, {"error": "declined"}
    pid = uuid.uuid4().hex
    payments[pid] = {"id": pid, "amount": amount, "currency": data["currency"], "status": "authorized", "refunded_amount": 0}
    keys[key] = pid
    return 201, payments[pid]


def handle(method, parts, headers, raw):
    if method == "GET":
        if parts == ["health"]:
            return 200, {"status": "ok"}
        if parts == ["payments"]:
            return 200, {"items": list(payments.values())}
        payment = payments.get(parts[1]) if len(parts) == 2 else None
        return (200, payment) if payment else (404, {"error": "not found"})
    if parts == ["webhooks"]:
        expected = hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
        ok = hmac.compare_digest(expected, headers.get("x-signature") or "")
        return (200 if ok else 401), {"received": ok}
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        return 400, {"error": "bad json"}
    if parts == ["payments"]:
        return create(data, headers.get("idempotency-key"))
    payment = payments.get(parts[1]) if len(parts) == 3 else None
    if not payment:
        return 404, {"error": "not found"}
    if parts[2] == "capture":
        if payment["status"] != "authorized":
            return 409, {"error": "not authorized"}
        payment["status"] = "captured"
        return 200, payment
    amount = data.get("amount")
    if payment["status"] != "captured" or type(amount) is not int or amount <= 0 or payment["refunded_amount"] + amount > payment["amount"]:
        return 409, {"error": "cannot refund"}
    payment["refunded_amount"] += amount
    if payment["refunded_amount"] == payment["amount"]:
        payment["status"] = "refunded"
    return 200, payment
