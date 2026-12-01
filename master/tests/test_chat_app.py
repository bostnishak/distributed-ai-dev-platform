"""The shipped chat: two browsers really talk through its server."""

import socket
import subprocess
import sys
import time

import httpx
import pytest

import assistant_cad_cnc as cad
import capability
import chat_app

pytestmark = pytest.mark.integration

_ASK = "gerçek zamanlı bir sohbet uygulaması yap, iki kişi farklı tarayıcıdan mesajlaşabilsin"


def test_a_chat_request_gets_the_chat_and_no_false_limit():
    assert chat_app.wants(_ASK) and cad.is_project_build_request(_ASK, None) and capability.NO_NETWORK not in capability.before(_ASK)
    assert not chat_app.wants("müşteri sorularını cevaplayan chatbot uygulaması yap")


@pytest.fixture
def server(tmp_path):
    chat_app.write_files(tmp_path, "Deneme Odası")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    process = subprocess.Popen([sys.executable, "server.py"], cwd=tmp_path, env={"PORT": str(port), "DATA_DIR": str(tmp_path / "d"), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")})
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            httpx.get(url + "/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    yield url
    process.kill()


def test_bad_messages_are_refused(server):
    assert chat_app.two_clients(server) == ""
    assert httpx.post(server + "/api/messages", json={"name": "a", "text": "x"}).status_code == 400
    assert httpx.post(server + "/api/messages", content=b"x" * 10_000).status_code == 413
    assert httpx.get(server + "/../server.py").status_code == 404


def test_two_browsers_talk(server):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        errors = []
        pages = []
        for who in ("Ece", "Can"):
            page = browser.new_context().new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(server)
            page.fill("#name", who)
            page.click("#who button")
            pages.append(page)
        ece, can = pages
        ece.fill("#text", "<b>merhaba</b> Can")
        ece.click("#send button")
        can.wait_for_selector("text=<b>merhaba</b> Can", timeout=10000)
        can.wait_for_function("document.getElementById('online').textContent.includes('Ece')", timeout=30000)
        can.fill("#text", "merhaba Ece")
        can.click("#send button")
        ece.wait_for_selector("text=merhaba Ece", timeout=10000)
        assert can.locator("#messages b").count() == 0 and not errors
        browser.close()
