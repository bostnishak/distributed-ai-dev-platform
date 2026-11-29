"""A correct payment service, used only to prove that the platform's black-box test and runner are right."""

import hashlib
import hmac
import json
import os
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = os.environ.get("WEBHOOK_SECRET", "test-secret").encode()
payments, keys, lock = {}, {}, threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_GET(self):
        if self.path == "/health":
            return self.send(200, {"status": "ok"})
        if self.path == "/payments":
            return self.send(200, {"items": list(payments.values())})
        payment = payments.get(self.path.removeprefix("/payments/"))
        return self.send(200, payment) if payment else self.send(404, {"error": "not found"})

    def do_POST(self):
        raw = self.body()
        if self.path == "/webhooks":
            expected = hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
            ok = hmac.compare_digest(expected, self.headers.get("X-Signature") or "")
            return self.send(200 if ok else 401, {"received": ok})
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            return self.send(400, {"error": "bad json"})
        with lock:
            if self.path == "/payments":
                return self.create(data)
            parts = self.path.strip("/").split("/")
            payment = payments.get(parts[1]) if len(parts) == 3 else None
            if not payment:
                return self.send(404, {"error": "not found"})
            if parts[2] == "capture":
                if payment["status"] != "authorized":
                    return self.send(409, {"error": "not authorized"})
                payment["status"] = "captured"
                return self.send(200, payment)
            amount = data.get("amount")
            if payment["status"] != "captured" or not isinstance(amount, int) or amount <= 0 or payment["refunded_amount"] + amount > payment["amount"]:
                return self.send(409, {"error": "cannot refund"})
            payment["refunded_amount"] += amount
            if payment["refunded_amount"] == payment["amount"]:
                payment["status"] = "refunded"
            return self.send(200, payment)

    def create(self, data):
        key = self.headers.get("Idempotency-Key")
        if not key or "card_number" in data:
            return self.send(400, {"error": "idempotency key required; card numbers are not accepted"})
        if key in keys:
            return self.send(200, payments[keys[key]])
        amount = data.get("amount")
        if type(amount) is not int or amount <= 0 or data.get("currency") not in ("TRY", "USD", "EUR"):
            return self.send(400, {"error": "invalid"})
        if data.get("card_token") == "tok_decline":
            return self.send(402, {"error": "declined"})
        pid = uuid.uuid4().hex
        payments[pid] = {"id": pid, "amount": amount, "currency": data["currency"], "status": "authorized", "refunded_amount": 0}
        keys[key] = pid
        return self.send(201, payments[pid])


ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
