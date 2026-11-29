"""Backend requests are recognised, get a contract with the platform's own test, and attempts are repaired."""

import asyncio

import pytest

import assistant_cad_cnc as cad
import service_builder
import service_run

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", ["bana bir ödeme altyapısı oluştur", "ödeme altyapısı istiyorum backend olsun", "go ile bir ödeme API'si yaz",
                                  "node.js ile stok takip REST API oluştur", "java ile banka hesap servisi yaz", "C# ile kütüphane api projesi yap"])
def test_backend_requests_are_recognised(said):
    assert service_builder.wants_service(said) and cad.is_project_build_request(said, None)


@pytest.mark.parametrize("said", ["ödeme sayfası olan bir web sitesi yap", "REST API nedir", "stok takip paneli yap", "arabamı servise götüreceğim"])
def test_pages_and_questions_are_not_services(said):
    assert not service_builder.wants_service(said)


def test_payment_requests_get_the_fixed_contract_and_others_a_resource_list():
    async def answer(_instruction, _ask):
        return '{"title": "Stok Servisi", "resources": [{"name": "Products", "fields": {"ad": "string", "adet": "integer", "id": "integer", "x": "tarih"}}, {"name": "health", "fields": {"a": "string"}}]}'

    paying = asyncio.run(service_builder.plan_contract("ödeme altyapısı kur", answer))
    assert paying.kind == "payment" and "Idempotency-Key" in paying.text and "tok_decline" in paying.test
    stock = asyncio.run(service_builder.plan_contract("stok servisi yaz", answer))
    assert stock.title == "Stok Servisi" and '"products"' in stock.resources and "health" not in stock.resources and "tarih" not in stock.resources
    assert "POST /products" in stock.text


def test_a_failing_attempt_is_sent_back_with_the_report_and_the_best_one_stays(tmp_path, monkeypatch):
    reports = iter([(False, "FAIL a\nSONUC 10/20"), (False, "DERLEME HATASI:\nx"), (True, "SONUC 20/20")])
    monkeypatch.setattr(service_run, "verify", lambda *_a: next(reports))
    asked, codes = [], iter(["```py\nbir\n```", "```py\niki\n```", "```py\nuc\n```"])

    async def generate(ask):
        asked.append(ask)
        return next(codes)

    async def run():
        return [e async for e in service_builder.write_service(tmp_path, "ödeme", service_builder.payment_contract(), service_run.LANGUAGES["python"], generate)]

    events = asyncio.run(run())
    assert events[-1]["passed"] and (tmp_path / "handler.py").read_text(encoding="utf-8") == "uc\n" and (tmp_path / "server.py").is_file()
    assert "SONUC 10/20" in asked[1] and "bir" in asked[2] and "SONUC 10/20" in asked[2]  # the best attempt is what gets repaired


def test_two_methods_with_one_name_are_named_and_a_stuck_score_starts_over(tmp_path, monkeypatch):
    """The failure the live run found: do_POST three times, and the same 16/24 for four attempts."""
    assert "do_POST" in service_builder._redefined("class H:\n    def do_POST(self): pass\n    def do_POST(self): pass\n")
    assert service_builder._redefined("def a(): pass\ndef b(): pass\n") == "" and service_builder._redefined("def (") == ""
    monkeypatch.setattr(service_run, "verify", lambda *_a: (False, "FAIL x\nSONUC 16/24"))
    asked = []

    async def generate(ask):
        asked.append(ask)
        return "```py\nkod = 1\n```"

    async def run():
        return [e async for e in service_builder.write_service(tmp_path, "ödeme", service_builder.payment_contract(), service_run.LANGUAGES["python"], generate)]

    asyncio.run(run())
    assert "Önceki kod" in asked[1] and "baştan" in asked[2] and "kod = 1" not in asked[2]


def test_the_routing_is_shown_with_a_placeholder_resource():
    ask = service_builder._ask("ödeme", service_builder.payment_contract(), service_run.LANGUAGES["go"], "", "")
    assert 'parts[0] == "health"' in ask and "KAYNAK" in ask


_OWN = {
    "go": 'package main\n\nimport (\n\t"net/http"\n\t"strings"\n)\n\nfunc handle(p string) string { return strings.ToUpper(p) }\n\nfunc main() {\n\thttp.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("}")) })\n\thttp.ListenAndServe(":8080", nil)\n}\n',
    "node": 'const http = require(\'http\');\nfunction handle() { return [200, {}]; }\nconst server = http.createServer(async (req, res) => {\n  res.end(")");\n});\nserver.listen(8080, () => {\n  console.log("x");\n});\nmodule.exports = handle;\n',
    "python": 'from http.server import BaseHTTPRequestHandler, HTTPServer\n\ndef handle(m, p, h, r):\n    return 200, {}\n\nclass H(BaseHTTPRequestHandler):\n    def do_GET(self):\n        pass\n\nif __name__ == "__main__":\n    HTTPServer(("", 8080), H).serve_forever()\n',
}


@pytest.mark.parametrize("language", ["go", "node", "python"])
def test_a_server_written_by_the_model_is_cut_out_and_the_rules_stay(language):
    """The failure the live run found: five attempts refused because the model kept adding a server."""
    import service_trim

    trimmed = service_trim.trim(_OWN[language], language)
    assert "handle" in trimmed and not any(word in trimmed for word in ("func main", "createServer", "listen(", "serve_forever", "BaseHTTPRequestHandler,)", "class H", "net/http"))
    assert service_trim.trim(trimmed, language) == trimmed
    if language == "go":
        assert '"strings"' in trimmed


def test_more_attempts_are_given_only_while_the_score_rises(tmp_path, monkeypatch):
    async def generate(_ask_text):
        return "```py\nkod\n```"

    def run_with(reports):
        calls = iter(reports)
        monkeypatch.setattr(service_run, "verify", lambda *_a: (False, f"FAIL x\nSONUC {next(calls)}/24"))

        async def run():
            return [e async for e in service_builder.write_service(tmp_path, "ödeme", service_builder.payment_contract(), service_run.LANGUAGES["python"], generate)]

        asyncio.run(run())
        return 20 - len(list(calls))

    assert run_with([5, 5, 5, 5, 5] + [5] * 15) == 5
    assert run_with([5, 6, 10, 14, 17, 20, 22, 23, 23] + [23] * 11) == 9


def test_java_gets_its_imports_and_loses_a_second_result_type():
    import service_trim

    code = "public class Handler {\n    record Result(int status, Object body) {}\n    static int f() { Map<String,Object> m = null; return 1; }\n}\n"
    fixed = service_trim.trim(code, "java")
    assert fixed.startswith("import java.util.*;") and "record Result" not in fixed and "static int f()" in fixed
    assert service_trim.trim(fixed, "java") == fixed


def test_go_imports_are_made_to_match_what_is_used():
    """The failure the live run found: one unused import, five attempts, never compiled."""
    import service_trim

    code = 'package main\n\nimport (\n\t"strings"\n)\n\nfunc handle() string {\n\treturn strconv.Itoa(len("strings."))\n}\n'
    fixed = service_trim.trim(code, "go")
    assert '"strconv"' in fixed and '"strings"' not in fixed.split("func")[0]
    assert service_trim.trim(fixed, "go") == fixed
