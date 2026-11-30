"""File-processing apps: recognised, the model's function is really run, and the app takes a real file over HTTP."""

import io

import httpx
import pytest

import assistant_cad_cnc as cad
import file_app
import project_server
import workspace_docker

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("said", [
    "görüntü analizi yapan bir web sitesi istiyorum", "fotoğraf yükleyip kenarlarını çıkaran uygulama yap, opencv kullan",
    "csv dosyasını analiz eden bir araç yap", "pdf dosyasındaki metni okuyan bir site hazırla",
])
def test_file_processing_requests_are_builds(said):
    assert file_app.wants(said) and cad.is_project_build_request(said, None)


@pytest.mark.parametrize("said", ["görüntü işleme nedir", "excel raporu hazırla", "fotoğraf galerisi sitesi yap", "bu dosyayı analiz et"])
def test_documents_questions_and_galleries_are_not(said):
    assert not file_app.wants(said)


_PROCESSOR = '''import cv2
import numpy as np


def process(data, filename, text):
    picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if picture is None:
        raise ValueError("Bu bir görüntü dosyası değil.")
    edges = cv2.Canny(picture, 50, 150)
    return {"summary": "Kenarlar bulundu.", "values": {"genişlik": int(picture.shape[1]), "kenar noktası": int((edges > 0).sum())},
            "image_png": cv2.imencode(".png", edges)[1].tobytes()}
'''


def test_the_answer_is_split_into_page_and_code():
    described, code = file_app.parse('```json\n{"title": "Kenar", "accepts": "image", "button": "Bul"}\n```\n```python\n' + _PROCESSOR + "```")
    assert described["title"] == "Kenar" and described["accepts"] == "image" and code.startswith("import cv2")
    assert file_app.parse("```python\nx = 1\n```")[1] == ""


def test_an_opencv_app_is_checked_and_serves_a_chosen_file(tmp_path):
    if not workspace_docker.available():
        pytest.skip("Docker yok")
    ws = tmp_path / "kenar-deneme"
    ws.mkdir()
    file_app.write_files(ws, {"title": "Kenar", "about": "a", "accepts": "image", "button": "Bul"}, _PROCESSOR)
    assert 'type="file"' in (ws / "static" / "index.html").read_text(encoding="utf-8")
    assert "opencv-python-headless" in (ws / "requirements.txt").read_text(encoding="utf-8")
    passed, report = file_app.check(ws, "image")
    assert passed, report
    (ws / "processor.py").write_text("def process(data, filename, text):\n    return {'summary': 'x'}\n", encoding="utf-8")
    assert not file_app.check(ws, "image")[0]  # an empty answer is not accepted
    (ws / "processor.py").write_text(_PROCESSOR, encoding="utf-8")
    try:
        url = project_server.start(ws)
        from PIL import Image

        picture = io.BytesIO()
        Image.new("RGB", (64, 48), (255, 255, 255)).save(picture, "PNG")
        assert 'type="file"' in httpx.get(url, timeout=10).text
        good = httpx.post(f"{url}/api/process", files={"file": ("a.png", picture.getvalue(), "image/png")}, timeout=30)
        assert good.status_code == 200 and good.json()["values"]["genişlik"] == 64 and good.json()["image_png"], good.text
        bad = httpx.post(f"{url}/api/process", files={"file": ("a.txt", b"merhaba", "text/plain")}, timeout=30)
        assert bad.status_code == 400 and "görüntü" in bad.json()["error"]
    finally:
        project_server.stop(ws.name)
