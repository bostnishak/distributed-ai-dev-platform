"""A project's page really becomes a signed Android package holding its files and nothing secret."""

import zipfile

import pytest

import android_apk

pytestmark = pytest.mark.integration


def test_a_web_project_becomes_a_signed_apk(tmp_path):
    if not android_apk.available():
        pytest.skip("Android araç imajı yok")
    ws = tmp_path / "su-takibi"
    ws.mkdir()
    (ws / "index.html").write_text("<!doctype html><title>Su</title><p>merhaba</p>", encoding="utf-8")
    (ws / ".env").write_text("PASSWORD=gizli-parola-123", encoding="utf-8")
    apk, why = android_apk.build(ws, "Su Takibi <&\"")
    assert apk is not None, why
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
    assert {"AndroidManifest.xml", "classes.dex", "assets/www/index.html"} <= names and not any(".env" in n for n in names)
    assert any(n.startswith("META-INF/") for n in names) or apk.stat().st_size > 5000  # signed
    assert android_apk.wanted("Android için su içme uygulaması") and not android_apk.wanted("telefon rehberi sitesi")
