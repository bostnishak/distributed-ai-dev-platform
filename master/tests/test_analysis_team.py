"""The requirements are analysed by several models, each in its role; a reviewer that fails does not stop the analysis."""

import asyncio

import pytest

import ai_team
import analysis_team
import build_clock
import llm
from spec_factory import make_spec

pytestmark = pytest.mark.unit


class _Answer:
    def __init__(self, content):
        self.content = content


def test_each_role_gets_its_own_installed_model(monkeypatch):
    monkeypatch.setattr(ai_team, "installed", lambda: ["qwen3.5:9b", "deepseek-r1:8b", "qwen2.5-coder:7b", "sorun-qwen3.5-9b:latest"])
    team = {m["role"]: m["model"] for m in ai_team.roster()}
    assert team["analyst"] == "qwen3.5:9b"
    assert team["critic"] == "deepseek-r1:8b"
    assert team["architect"] == "qwen2.5-coder:7b"
    assert "sorun" not in " ".join(team.values())  # another project's model is never taken
    assert len({team["analyst"], team["critic"], team["architect"]}) == 3


def test_reviewers_notes_reach_the_final_analysis_and_a_failing_reviewer_is_left_out(monkeypatch):
    monkeypatch.setattr(ai_team, "installed", lambda: ["qwen3.5:9b", "deepseek-r1:8b", "qwen2.5-coder:7b"])
    asked: list[tuple[str, str]] = []

    async def structured(system, user, schema, num_ctx, model=None):
        asked.append((model, user))
        return make_spec().model_dump_json()

    async def review(messages, **opts):
        if opts["model"] == "deepseek-r1:8b":
            return _Answer("<think>uzun düşünce</think>- Silme ucu eksik.")
        raise RuntimeError("model yanıt vermedi")

    import gateway

    monkeypatch.setattr(llm, "chat_structured", structured)
    monkeypatch.setattr(gateway.default_client, "chat", review)
    result, team = asyncio.run(analysis_team.analyze("Kütüphane: kitap ekle, listele, sil."))
    assert result.spec.entities
    assert [m["model"] for m in team] == ["qwen3.5:9b", "qwen2.5-coder:7b", "deepseek-r1:8b"]
    assert "yapılamadı" in team[1]["part"]
    assert {model for model, _ in asked} == {"qwen3.5:9b"}
    final = [user for _, user in asked if not user.startswith("Document:")][-1]  # the calls after it check the open questions
    assert "Silme ucu eksik" in final and "uzun düşünce" not in final
    assert "deepseek-r1:8b" in analysis_team.label(team)


def test_build_clock_is_endless_outside_a_build_and_counts_down_inside():
    assert build_clock.allows(10**9)

    async def inside():
        build_clock.start(100)
        return build_clock.allows(50), build_clock.allows(200)

    assert asyncio.run(inside()) == (True, False)


@pytest.fixture(autouse=True)
def _no_exam_scores(monkeypatch):
    import model_exam

    monkeypatch.setattr(model_exam, "load_scores", dict)


def test_exam_scores_decide_who_plays_a_role(monkeypatch):
    import model_exam

    monkeypatch.setattr(ai_team, "installed", lambda: ["qwen2.5-coder:7b", "qwen2.5-coder:14b"])
    monkeypatch.setattr(model_exam, "load_scores", lambda: {"qwen2.5-coder:7b": {"coding": 90, "reasoning": 60, "context": 80, "structured_output": 80},
                                                           "qwen2.5-coder:14b": {"coding": 50, "reasoning": 50, "context": 50, "structured_output": 50}})
    assert ai_team.model("architect") == "qwen2.5-coder:7b"  # preferred second, but it scored better
    assert ai_team.roster(("architect",))[0]["fit"] > 70


def test_exam_grades_answers_with_programs(monkeypatch):
    import model_exam

    assert model_exam._final("düşündüm...\nCEVAP: 660 TL") == "660"
    good = {"plaka": "34 ABC 123", "tarih": "2026-03-15", "km": 85200, "islem": "yağ değişimi", "ucret": 1450.75}
    check = next(i["check"] for i in model_exam.exam_items.STRUCTURED if i["id"] == "record")
    assert model_exam._checked(good, check) == ""
    assert "km" in model_exam._checked({**good, "km": "85200"}, check)
    text, code, shelf = model_exam._haystack(30, 30, 1)
    assert f"Kayıt {code}:" in text and shelf in text and len(text.splitlines()) == 61


def test_every_structured_check_grades_a_right_and_a_wrong_answer():
    import model_exam

    right = {"entities": {"entities": [{"name": "Kitap", "fields": ["baslik"]}, {"name": "Üye", "fields": ["ad"]}]},
             "endpoints": {"endpoints": [{"method": m, "path": "/api/gorevler" + ("/{id}" if m in ("PUT", "DELETE") else "")} for m in ("GET", "POST", "PUT", "DELETE")]},
             "record": {"plaka": "34 ABC 123", "tarih": "2026-03-15", "km": 85200, "islem": "yağ", "ucret": 1450.75},
             "questions": {"open_questions": ["Saat aralığı?", "İptal kuralı?"]},
             "nested": {"masa": 4, "kalemler": [{"urun": "çay", "adet": 2, "birim": 15}, {"urun": "tost", "adet": 1, "birim": 60}], "toplam": 90}}
    for item in model_exam.exam_items.STRUCTURED:
        assert model_exam._checked(right[item["id"]], item["check"]) == "", item["id"]
        assert model_exam._checked({"x": [1]}, item["check"]) != "", item["id"]


def test_links_between_pages_are_mended(tmp_path):
    import project_integrate

    (tmp_path / "gorev_listesi.html").write_text('<link rel="stylesheet" href="style.css"><a href="gorev-ekleme.html">+</a>', encoding="utf-8")
    (tmp_path / "gorev_ekleme.html").write_text("<script>location.href = '/ui/gorev-listesi.html?ok=1';</script>", encoding="utf-8")
    assert project_integrate.mend_links(tmp_path) == 3
    assert (tmp_path / "style.css").is_file() and 'href="gorev_ekleme.html"' in (tmp_path / "gorev_listesi.html").read_text(encoding="utf-8")
    assert "'gorev_listesi.html?ok=1'" in (tmp_path / "gorev_ekleme.html").read_text(encoding="utf-8")


def test_form_fields_are_read_from_the_script(tmp_path):
    import project_integrate

    page = tmp_path / "a.html"
    page.write_text("body: JSON.stringify({ sorumlu: el('s').value, durum: document.getElementById('d').value })", encoding="utf-8")
    assert project_integrate.form_fields(page) == "sorumlu, durum"


def test_sqlite_connections_are_made_thread_safe(tmp_path):
    import project_live

    source = tmp_path / "main.py"
    source.write_text("a = sqlite3.connect(os.path.join(d, 'x.db'))\nb = sqlite3.connect(f, check_same_thread=False)\n", encoding="utf-8")
    assert project_live.thread_safe(source)
    assert source.read_text(encoding="utf-8").count("check_same_thread=False") == 2
    assert source.read_text(encoding="utf-8").count("isolation_level=None") == 2


def test_fetch_with_the_wrong_method_is_found():
    import project_integrate

    endpoints = [{"method": "GET", "path": "/api/notlar"}, {"method": "POST", "path": "/api/notlar"}, {"method": "POST", "path": "/api/notlar/{id}/ozet"}]
    wrong = project_integrate.wrong_methods("fetch(`/api/notlar/${id}/ozet`); fetch('/api/notlar', {method: 'POST', body: x})", endpoints)
    assert len(wrong) == 1 and "POST" in wrong[0]


def test_turkish_suffix_apostrophes_do_not_break_scripts():
    import project_integrate

    page = "<p>Ali'nin</p><script>throw new Error('API'den veri alınamadı'); x['id']; f('a','b'); s = \"it's\";</script>"
    fixed = project_integrate.apostrophes(page)
    assert "'API\u2019den veri alınamadı'" in fixed and "x['id']" in fixed and "f('a','b')" in fixed and "<p>Ali'nin</p>" in fixed


def test_functions_called_from_inline_handlers_become_global():
    import project_integrate

    page = "<script>document.addEventListener('DOMContentLoaded', () => { async function deleteRecord(id) {} function draw() { return `<button onclick=\"deleteRecord(1)\">Sil</button>`; } });</script>"
    fixed = project_integrate.reachable(page)
    assert "window.deleteRecord = async function deleteRecord(" in fixed and "window.draw" not in fixed
    assert project_integrate.reachable(fixed) == fixed


def test_async_routes_that_never_await_become_plain(tmp_path):
    import project_live

    source = tmp_path / "main.py"
    source.write_text('@app.post("/api/a/{id}/ozet")\nasync def ozet(id: int):\n    return call_model(id)\n\n\n@app.get("/api/b")\nasync def b():\n    return await thing()\n', encoding="utf-8")
    assert project_live.unblocked(source)
    text = source.read_text(encoding="utf-8")
    assert "\ndef ozet(" in text and "async def b(" in text


def test_a_form_must_send_the_entity_fields():
    import project_integrate

    spec = {"entities": [{"name": "gorev", "fields": [{"name": "baslik", "required": True}, {"name": "sorumlu", "required": True}]}]}
    page = {"name": "gorev_ekle", "entities": ["gorev"]}
    assert project_integrate.form_gaps('<input name="baslik">', [("POST", "")], spec, page)
    assert not project_integrate.form_gaps('<input name="baslik"><input id="sorumlu">', [("POST", "")], spec, page)
    assert not project_integrate.form_gaps("<p>liste</p>", [("GET", "")], spec, page)


def test_server_placeholders_in_sqlite_queries_are_turned_back(tmp_path):
    import project_live

    source = tmp_path / "main.py"
    source.write_text("def run(sql, args=()):\n    if URL:\n        sql = sql.replace('?', '%s')\n\nrun(\"DELETE FROM t WHERE id = %s\", (1,))\nlabel = '%s kayit' % 3\n", encoding="utf-8")
    assert project_live.placeholders(source)
    text = source.read_text(encoding="utf-8")
    assert '"DELETE FROM t WHERE id = ?"' in text and "'%s kayit'" in text and "replace('?', '%s')" in text


def test_functions_called_but_never_defined_are_found():
    import project_integrate

    page = ("<script>async function loadNotes() { const r = await fetch('/api/n'); renderList(await r.json()); }"
            " const renderList = (rows) => rows.forEach(r => editNote(r)); x.addEventListener('click', loadNotes);"
            " setTimeout(loadNotes, parseInt('5'));</script>")
    assert project_integrate.undefined_calls(page) == ["editNote"]


def test_data_attributes_looked_up_but_never_given_are_found():
    import project_integrate

    lookup = "<script>document.querySelector(`.card[data-id=\"${id}\"]`).append(x);</script>"
    assert project_integrate.unset_data(lookup) == ["id"]
    assert project_integrate.unset_data(lookup + "<script>card.dataset.id = note.id;</script>") == []
    assert project_integrate.unset_data(lookup + '<div data-id="${n.id}"></div>') == []


def test_children_of_a_rewritten_container_are_found():
    import project_integrate

    page = ('<div id="list"><p id="empty">Yok</p></div><script>const box = document.getElementById("list");'
            'box.innerHTML = ""; document.getElementById("empty").style.display = "block";</script>')
    assert project_integrate.wiped_children(page) == ["empty (list içinde)"]
    assert project_integrate.wiped_children(page.replace('<p id="empty">Yok</p></div>', '</div><p id="empty">Yok</p>')) == []


def test_sqlite_branch_that_turns_question_marks_into_percent_s_is_turned_around(tmp_path):
    import project_live

    code = tmp_path / "main.py"
    code.write_text('def run(sql):\n    if is_sqlite:\n        # note\n        sql = sql.replace("?", "%s")\n    return sql\n', encoding="utf-8")
    assert project_live.inverted(code)
    assert 'sql.replace("%s", "?")' in code.read_text(encoding="utf-8")
    assert not project_live.inverted(code)


def test_lookups_of_ids_the_page_does_not_have_are_found():
    import project_integrate

    page = '<form id="a"></form><script>const body = document.getElementById("rows"); body.innerHTML = "";</script>'
    assert project_integrate.missing_elements(page) == ["rows"]
    assert project_integrate.missing_elements(page + '<tbody id="rows"></tbody>') == []
    assert project_integrate.missing_elements(page.replace("body.innerHTML", "if (body) body.innerHTML")) == []
    assert project_integrate.missing_elements('<script>document.getElementById("x").value = 1;</script>') == ["x"]


def test_cursor_returned_after_a_commented_finally_close_is_buffered(tmp_path):
    import project_live

    code = tmp_path / "main.py"
    code.write_text("def run(sql):\n    conn = connect()\n    try:\n        cur = conn.cursor()\n        return cur\n    finally:\n        # close\n        conn.close()\n", encoding="utf-8")
    assert project_live.buffered(code)
    assert "return _Fetched(cur)" in code.read_text(encoding="utf-8")


def test_record_text_inside_an_inline_handler_is_found():
    import project_integrate

    assert project_integrate.inline_text("""<button onclick="edit(${n.id}, '${esc(n.title)}')">x</button>""")
    assert not project_integrate.inline_text("""<button onclick="edit(${n.id})">x</button>""")


def test_per_record_ids_that_are_never_given_are_found():
    import project_integrate

    page = "<script>const b = document.getElementById(`btn-ozet-${id}`); b.disabled = true;</script>"
    assert project_integrate.missing_elements(page) == ["btn-ozet-${...}"]
    assert project_integrate.missing_elements(page + "<script>btn.id = `btn-ozet-${n.id}`;</script>") == []


def test_sample_body_points_references_at_records_that_exist():
    import project_integrate

    spec = {"entities": [{"name": "Ders", "fields": [{"name": "ad", "type": "string"}, {"name": "ogretmen_id", "type": "integer"}]}]}
    assert project_integrate.sample_body(spec, "Ders", "dersler", {"ogretmenler": 7})["ogretmen_id"] == 7
    assert project_integrate.sample_body(spec, "Ders", "dersler")["ogretmen_id"] == 1


def test_list_and_form_pages_of_one_entity_become_one_page():
    import decompose

    pages = [decompose.Page(name="Öğrenci Listesi", description="liste", entities=["Öğrenci"]),
             decompose.Page(name="Öğrenci Ekleme Formu", description="form", entities=["Öğrenci"]),
             decompose.Page(name="Not Özeti", description="özet", entities=["Öğrenci", "Not"])]
    out = decompose._one_page_per_entity(pages)
    assert [p.name for p in out] == ["Öğrenci Yönetimi", "Not Özeti"]


def test_a_record_that_can_be_deleted_by_id_can_be_read_by_id():
    import api_paths
    import decompose

    ends = [decompose.Endpoint(method="DELETE", path="/api/urunler/{id}", description="sil", entity="Ürün")]
    out = api_paths.tidy(ends, [decompose.Entity(name="Ürün", description="", fields=[])])
    assert sorted(e.method for e in out) == ["DELETE", "GET"]


def test_platform_page_is_built_from_the_specification():
    import crud_page

    spec = {"entities": [{"name": "Ders", "fields": [{"name": "ad", "type": "string"}, {"name": "kredi", "type": "integer"}]}],
            "api_endpoints": [{"method": "GET", "path": "/api/dersler"}, {"method": "POST", "path": "/api/dersler"}, {"method": "DELETE", "path": "/api/dersler/{id}"}]}
    html = crud_page.page(spec, "Ders Yönetimi", ["Ders"], "")
    assert '"list": "/api/dersler"' in html and '"canDelete": true' in html and '"name": "kredi"' in html


def test_helper_returning_cursor_and_last_id_is_buffered(tmp_path):
    import project_live

    code = tmp_path / "main.py"
    code.write_text("def run(sql):\n    conn = connect()\n    try:\n        cursor = conn.cursor()\n        cursor.execute(sql)\n        last_id = cursor.lastrowid\n        return cursor, last_id\n    finally:\n        conn.close()\n", encoding="utf-8")
    assert project_live.buffered(code)
    assert "return _Fetched(cursor), last_id" in code.read_text(encoding="utf-8")


def test_platform_backend_serves_every_endpoint_of_the_spec(tmp_path, monkeypatch):
    import importlib.util

    from fastapi.testclient import TestClient

    import crud_backend

    spec = {"entities": [{"name": "hasta", "fields": [{"name": "ad", "type": "string", "required": True}, {"name": "yas", "type": "integer", "required": True}]},
                         {"name": "randevu", "fields": [{"name": "hasta_id", "type": "integer", "required": True}]}]}
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    file = tmp_path / "generated.py"
    file.write_text(crud_backend.source(spec), encoding="utf-8")
    loaded = importlib.util.spec_from_file_location("generated_backend", file)
    module = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(module)
    client = TestClient(module.app)
    assert client.post("/api/randevular", json={"hasta_id": 5}).status_code == 400  # the patient does not exist
    made = client.post("/api/hastalar", json={"ad": "Ali", "yas": "30"}).json()
    assert made["yas"] == 30 and client.post("/api/randevular", json={"hasta_id": made["id"]}).status_code == 201
    assert client.put(f"/api/hastalar/{made['id']}", json={"ad": "Veli"}).json()["ad"] == "Veli"
    assert client.delete(f"/api/hastalar/{made['id']}").status_code == 200 and client.get(f"/api/hastalar/{made['id']}").status_code == 404
