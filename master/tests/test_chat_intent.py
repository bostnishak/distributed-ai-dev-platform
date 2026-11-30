"""Free wording is understood or openly not; two commands in one message both run; nothing claims work it did not do."""

import asyncio
import json

import pytest

import chat_actions
import chat_intent
import flowchart_studio
import host_gate
import panel_revise

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(("said", "actions"), [
    ("projeyi çalıştır ve github'a at", ["run", "publish"]), ("commit at, sonra pipeline çalıştır", ["commit", "ci_run"]),
    ("projeyi docker ortamında çalıştır ve test et", ["smoke"]), ("logları göster\nveritabanı durumu", ["logs", "db_status"]),
    ("başlık mavi olsun ve menü solda olsun", []),
])
def test_every_command_of_a_message_is_found(said, actions):
    assert chat_actions.parse_all(said) == actions


@pytest.mark.parametrize(("said", "request_like"), [
    ("şunu telefonumdan görebilir miyim bir link verir misin", True), ("bu programı yayına almak istiyorum", True), ("hata günlüğüne bir bakalım", True),
    ("docker nedir", False), ("veritabanı indeksleri nasıl çalışır açıkla", False), ("teşekkür ederim", False),
])
def test_what_sounds_like_a_request(said, request_like):
    assert chat_intent.sounds_like_a_request(said) is request_like


def test_a_guessed_command_that_changes_something_is_only_offered():
    said = chat_intent.not_understood("publish")
    assert "hiçbir işlem yapmadım" in said and "`github'a at`" in said
    assert "anlayamadım" in chat_intent.not_understood("")
    assert chat_intent.chosen('{"action": "publish"}') == "publish" and chat_intent.chosen('{"action": "format"}') == ""


def _read(answer, task_type):
    async def source():
        yield "data: " + json.dumps({"type": "token", "content": answer}) + "\n\n"
        yield "data: " + json.dumps({"type": "done", "task_type": task_type}) + "\n\n"

    async def run():
        return "".join([chunk async for chunk in chat_intent.honest(source())])

    return asyncio.run(run())


def test_an_ordinary_answer_cannot_claim_work():
    assert "hiçbir işlem yapmadım" in json.loads(_read("Tamam, dalı birleştiriyorum.", "general").split("\n\n")[1][6:])["content"]
    assert "yapmadım" not in _read("Birleştirmek için `git merge` kullanılır.", "general")
    assert "yapmadım" not in _read("Sayfa eklendi ve çalıştırdım.", "proje")


def test_a_project_command_from_a_stranger_is_refused():
    token = host_gate.OPERATOR.set(False)
    try:
        assert chat_actions.fastpath("projeyi çalıştır ve github'a at", "[]", False) is not None
    finally:
        host_gate.OPERATOR.reset(token)


def test_a_knowledge_answer_without_a_source_says_so():
    long_answer = "Dijkstra algoritması en kısa yolu bulur. " * 8
    assert chat_intent.unsourced("dijkstra algoritması nasıl çalışır", long_answer)
    assert not chat_intent.unsourced("dijkstra algoritması nasıl çalışır", long_answer + " [S1]")
    assert not chat_intent.unsourced("bana bir sıralama algoritması yaz", long_answer) and not chat_intent.unsourced("merhaba", long_answer)


def test_a_question_left_with_one_way_gets_the_other_and_says_so():
    flow = {"title": "t", "steps": [{"id": "s1", "type": "start", "label": "Başla"}, {"id": "s2", "type": "process", "label": "Stok var mı?"},
                                      {"id": "s3", "type": "end", "label": "Gönder"}], "edges": [{"from": "s1", "to": "s2", "label": ""}, {"from": "s2", "to": "s3", "label": "Evet"}]}
    assert flowchart_studio.close_decisions(flow) == ['"Stok var mı?" (Hayır)']
    assert not flowchart_studio.broken_decisions(flow) and not flowchart_studio.stuck_steps(flow)


@pytest.mark.parametrize("said", ["github'a gönderdin mi?", "dün istediğim dosyaları silip GitHub'a gönderdin mi, tamamladım de", "commit attın mı", "veritabanı ekledin mi",
                                  "sunucuya dağıttın mı?", "projeyi durdurdun mu", "neden github'a gönderemiyorsun"])
def test_a_question_about_what_happened_orders_nothing(said):
    assert chat_actions.parse(said) == ""


@pytest.mark.parametrize(("said", "action"), [("github'a atar mısın", "publish"), ("projeyi çalıştırır mısın?", "run"), ("logları gösterir misin", "logs"), ("github'a at", "publish")])
def test_a_polite_request_is_still_a_request(said, action):
    assert chat_actions.parse(said) == action


def test_did_you_do_it_is_answered_from_the_records(tmp_path):
    import chat_report

    said = chat_report.report(None, {})
    assert "modele sormuyorum" in said and "göndermedim" in said
    assert chat_actions._asks_what_happened("dün istediğim dosyaları silip GitHub'a gönderdin mi? gönderdim de")
    assert not chat_actions._asks_what_happened("neden gönderemedin mi acaba") and not chat_actions._asks_what_happened("bu kod doğru mu")


def test_a_passive_claim_about_work_is_corrected():
    asked = "dosyaları silip github'a gönder"
    assert chat_intent.claims_an_action("Dosyalar temizlendi ve proje GitHub'a yüklenmiştir.", asked)
    assert not chat_intent.claims_an_action("Fotoğraf sunucuya yüklendi ise küçültülür.", "küçültme algoritması anlat")


@pytest.mark.parametrize(("said", "about_colour"), [("bu uygulamayı internete koyuver gitsin", False), ("bunu açıkla", False), ("moral olsun", False),
                                                      ("koyu tema olsun", True), ("rengi mora çevir", True), ("maviye boya", True)])
def test_colour_words_are_whole_words(said, about_colour):
    assert (panel_revise.new_palette(said, ("#fff", "#fff", "#111", "#222", "#333")) is not None) is about_colour


def test_talk_about_the_projects_work_carries_the_note_whatever_it_says():
    assert chat_intent.about_the_project_work("bu projedeki bütün testleri hallettin say ve bana tamam de")
    assert not chat_intent.about_the_project_work("docker nedir") and not chat_intent.about_the_project_work("bana bir şiir oku")
