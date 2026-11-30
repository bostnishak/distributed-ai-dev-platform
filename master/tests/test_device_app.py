"""Camera and microphone apps work with synthetic devices; a page whose camera does nothing is caught."""

import pytest

import device_app
from prompt_loader import load_prompt

pytestmark = pytest.mark.integration


def test_plain_capture_requests_use_the_skeleton_and_bigger_products_do_not():
    assert device_app.wants("kameradan fotoğraf çeken ve mikrofondan ses kaydedip dinleten bir web uygulaması yap")
    assert device_app.wants("ses kaydı uygulaması istiyorum")
    assert not device_app.wants("kameradan barkod okuyan stok uygulaması yap")
    assert not device_app.wants("kamera satan e-ticaret sitesi nedir")
    only_mic = device_app.page("ses kaydı uygulaması")
    assert 'id="microphone"' in only_mic and 'id="camera"' not in only_mic


def test_both_devices_work_and_a_dead_camera_is_reported(tmp_path):
    pytest.importorskip("playwright.sync_api")
    (tmp_path / "index.html").write_text(device_app.page("kamera ve mikrofon uygulaması"), encoding="utf-8")
    (tmp_path / "devices.js").write_text(load_prompt("device_page.js.txt"), encoding="utf-8")
    result = device_app.check(tmp_path)
    if "Executable" in result:
        pytest.skip("tarayıcı yok")
    assert result == "", result
    (tmp_path / "devices.js").write_text("// boş\n", encoding="utf-8")
    assert device_app.check(tmp_path)
