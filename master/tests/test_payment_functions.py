"""A payment service takes a new computation, proven on a real payment, and keeps every earlier check."""

import asyncio

import pytest

import service_builder
import service_extend
import service_kit
import service_run

pytestmark = pytest.mark.integration

_CODE = {
    "python": "```python\ndef handle(method, parts, headers, raw, db):\n    if method == 'GET' and len(parts) == 4 and parts[:2] == ['ops', 'installments']:\n        payment = db.get('payments', parts[2])\n        if not payment:\n            return 404, {'error': 'yok'}\n        count = int(parts[3])\n        base, rest = divmod(payment['amount'], count)\n        return 200, {'installments': [base + rest] + [base] * (count - 1), 'total': payment['amount']}\n    return None\n```",
    "node": "```javascript\nmodule.exports = function handle(method, parts, headers, raw, db) {\n  if (method === 'GET' && parts.length === 4 && parts[1] === 'installments') {\n    const payment = db.get('payments', parts[2]);\n    if (!payment) return [404, { error: 'yok' }];\n    const count = Number(parts[3]);\n    const base = Math.floor(payment.amount / count);\n    const list = Array(count).fill(base);\n    list[0] += payment.amount - base * count;\n    return [200, { installments: list, total: payment.amount }];\n  }\n  return null;\n};\n```",
}
_PROOF = ('```json {"actions": [{"label": "Taksit planı", "method": "GET", "path": "/ops/installments/{0}/3"}], "check": {"setup": [{"resource": "payments", '
          '"record": {"amount": 1000, "currency": "TRY", "card_token": "tok_visa"}}], "method": "GET", "path": "/ops/installments/{0}/3", "status": 200, '
          '"expect": {"installments.length": 3, "installments.0": 334, "total": 1000}}} ```').replace("```json ", "```json\n")


@pytest.mark.parametrize("language", ["python", "node"])
def test_an_installment_plan_is_added_to_a_payment_service(tmp_path, language):
    if not service_run.available(service_run.LANGUAGES[language]):
        pytest.skip("Docker ya da imaj yok")
    ws = tmp_path / "odeme"
    ws.mkdir()
    service_kit.install(ws, language, "payment")
    (ws / "test_api.py").write_text(service_builder.payment_contract().test, encoding="utf-8")

    async def generate(_system, _ask):
        return _CODE[language] + "\n" + _PROOF

    async def run():
        return [e async for e in service_extend.add(ws, service_run.LANGUAGES[language], "taksit planı ekle", generate)]

    result = asyncio.run(run())[-1]
    assert result["kept"], result["report"]
    assert "ek islev /ops/installments/{0}/3: installments.0 = 334" in result["report"] and "SONUC 34/34" in result["report"]


_PROBE = """import sys, time, urllib.request, urllib.error
for _ in range(60):
    try:
        urllib.request.urlopen(urllib.request.Request(sys.argv[1] + '/ops/x', headers={'Authorization': 'Bearer test-key'}), timeout=5)
        break
    except urllib.error.HTTPError as error:
        print('SONUC 1/1' if error.code == 400 else 'SONUC 0/1 %s' % error.code)
        sys.exit(0 if error.code == 400 else 1)
    except OSError:
        time.sleep(0.3)
sys.exit(1)
"""
_BROKEN = {"python": "def handle(method, parts, headers, raw, db):\n    return None, None\n", "node": "module.exports = function handle() { return [null, null]; };\n"}


@pytest.mark.parametrize("language", ["python", "node"])
def test_a_function_that_answers_nothing_still_gets_a_reply(tmp_path, language):
    if not service_run.available(service_run.LANGUAGES[language]):
        pytest.skip("Docker ya da imaj yok")
    service_kit.install(tmp_path, language, "payment")
    (tmp_path / ("extra.py" if language == "python" else "extra.js")).write_text(_BROKEN[language], encoding="utf-8")
    (tmp_path / "probe.py").write_text(_PROBE, encoding="utf-8")
    passed, report = service_run.verify(tmp_path, service_run.LANGUAGES[language], test_file="probe.py")
    assert passed, report
