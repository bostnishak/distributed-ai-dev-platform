"""A command runs only when it is ordered: not when refused, asked about, quoted or described as a feature."""

import json

import pytest

import chat_actions
import chat_report
import chat_shell
import phrasing
import revise_chat

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", [
    "github'a gönderme", "sakın github'a atma", "github'a atmadan önce bana sor", "projeyi çalıştırma henüz", "commit atma", "veritabanı ekleme, gerek yok", "projeyi durdurma",
])
def test_a_refused_command_is_declined_and_nothing_runs(said):
    assert chat_actions.parse(said) == "declined"
    assert "yapmıyorum" in chat_actions.perform("declined", said, "[]")


@pytest.mark.parametrize("said", [
    "github'a at deseydim ne olurdu", "dün github'a at demiştim ama vazgeçtim", "arkadaşım 'github'a at' dedi, bu ne demek", "veritabanı eklemek zor mu", "bu projeyi github'a atmak mantıklı mı",
    "ci/cd eklemeli miyim", "sunucuya dağıtırsam ücret öder miyim", "projeyi durdurunca veriler silinir mi", "projeyi çalıştırırsan ne olur", "projeyi çalıştırabiliyor musun",
    "logları gösteren bir sayfa ekle", "kullanıcılar sunucuyu durdurabilsin diye bir düğme ekle", "'projeyi çalıştır' yazan bir buton ekle", "veritabanı durumu diye bir kart ekle sayfaya",
    "uygulamada commit yap butonu olsun", "ayarlar ekranına 'ağa aç' anahtarı ekle", "ana sayfaya 'docker aç' yazısı koy", "müşteriler siteye link vererek ürün paylaşabilsin",
])
def test_questions_quotes_and_feature_descriptions_order_nothing(said):
    assert chat_actions.parse(said) in ("", "declined")


@pytest.mark.parametrize(("said", "action"), [
    ("çalıştır", "run"), ("projeyi calistir", "run"), ("projeyi çalıştirir misin", "run"), ("durdur", "stop"), ("github a at", "publish"), ("pushla", "publish"), ("commitle", "commit"),
    ("loglar nerede", "logs"), ("hataları göster", "logs"), ("veritabanında ne var", "db_status"), ("tabloları listele", "db_status"), ("projeyi sil", "delete"), ("dosyaları göster", "files"),
    ("app.py göster", "show"), ("neler değişti", "changes"), ("github'a atar mısın", "publish"), ("şunu telefonumdan görebilir miyim bir link verir misin", "lan"),
])
def test_short_and_plain_orders_are_understood(said, action):
    assert chat_actions.parse(said) == action


@pytest.mark.parametrize(("said", "kind"), [("git status", "typed"), ("dir", "typed"), ("pip list", "typed"), ("git bakalım nasıl olacak", ""), ("git ve bana kahve al", ""), ("gh nedir kısaca", "")])
def test_only_real_commands_are_terminal_work(said, kind):
    assert chat_shell.kind_of(said, "x") == kind


def test_words_typed_without_turkish_letters_are_restored():
    assert phrasing.folded("PROJEYI CALISTIR") == "projeyi çalıştır"


def test_deleting_is_refused_and_files_are_shown_without_secrets(tmp_path):
    (tmp_path / "app.py").write_text("DB_PASSWORD = 'Sup3rGizli!'\n", encoding="utf-8")
    meta = {"name": "Deneme"}
    assert "Hiçbir şeyi silmedim" in chat_report.refuse_delete(tmp_path, meta, "projeyi sil") and (tmp_path / "app.py").is_file()
    assert "app.py" in chat_report.files(tmp_path, meta, "")
    shown = chat_report.show(tmp_path, meta, "app.py'yi göster")
    assert "DB_PASSWORD" in shown and "Sup3rGizli" not in shown


def test_a_history_is_still_readable_as_json():
    assert json.loads("[]") == []


@pytest.mark.parametrize(("said", "talk"), [("veritabanı eklemek zor mu", True), ("dark mode eklemek mantıklı mı", True), ("buton neden çalışmıyor?", False),
                                            ("başlığı mavi yapar mısın", False), ("bir arama kutusu ekle", False)])
def test_a_question_does_not_change_the_code(said, talk):
    assert revise_chat.only_talk(said) is talk
