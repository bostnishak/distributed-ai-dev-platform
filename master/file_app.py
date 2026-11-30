""""Choose a file, process it in Python, show the result": image analysis, CSV reports, PDF text, QR codes and the like.

The server, the page and the file chooser are the platform's; the model writes only process(). It is run in the
container with the packages it imports, on a generated sample file, and its traceback comes back to the model until it
works.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
import shutil
import tempfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import emoji_policy
import json_repair
import workspace_docker
import workspace_requirements
from prompt_loader import load_prompt
from sandbox import runner

_log = logging.getLogger(__name__)
_ATTEMPTS = 4
_KINDS = ("image", "csv", "text", "audio", "file")
_ACCEPT = {"image": "image/*", "csv": ".csv,text/csv", "audio": "audio/*", "file": ""}
_ALLOWED = frozenset({"numpy", "opencv-python-headless", "Pillow", "pandas", "openpyxl", "qrcode", "reportlab", "PyMuPDF", "beautifulsoup4"})
_LIB_RE = re.compile(r"\bopencv\b|\bcv2\b|\bpillow\b|\bpandas\b|\bnumpy\b|scikit|pymupdf|tesseract", re.IGNORECASE)
_SUBJECT_RE = re.compile(
    r"(?:görüntü|görsel|resim|resm|fotoğraf|foto|csv|excel|pdf|ses|dosya)\w*[^.?!]{0,70}?(?:analiz|işle|incele|tanı|algıla|say[ıa]|dönüştür|çevir|oku|ölç|filtre|küçült|çıkar)\w*",
    re.IGNORECASE,
)
_APP_RE = re.compile(r"web ?site\w*|\bsite(?:si)?\b|uygulama\w*|\baraç\b|aracı\b|program\w*|\bsistem\w*|servis\w*", re.IGNORECASE)
_WISH_RE = re.compile(r"istiyorum|isterim|istese|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*|\bkodla\w*|\byaz\w*", re.IGNORECASE)
_NOT_RE = re.compile(r"nedir|nasıl yapılır|açıkla|hakkında bilgi", re.IGNORECASE)


def wants(prompt: str) -> bool:
    """An app that processes the user's files with Python."""
    if len(prompt) > 900 or _NOT_RE.search(prompt) or not (_APP_RE.search(prompt) and _WISH_RE.search(prompt)):
        return False
    return bool(_LIB_RE.search(prompt) or _SUBJECT_RE.search(prompt))


def parse(raw: str) -> tuple[dict[str, str], str]:
    """(page description, processor code) from the model's answer; empty code when it gave none."""
    head = re.search(r"```json\s*\n?(.*?)```", raw, re.DOTALL)
    data = (json_repair.loads_top(head.group(1)) if head else None) or {}
    blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", raw, re.DOTALL)
    code = max(blocks, key=len).strip() + "\n" if blocks else ""
    described = {key: " ".join(str(data.get(key) or default).split())[:200] for key, default in (("title", "Dosya İşleme"), ("about", ""), ("button", "İşle"))}
    described["accepts"] = str(data.get("accepts") or "file") if data.get("accepts") in _KINDS else "file"
    return described, code if re.search(r"^def process\(", code, re.MULTILINE) else ""


def write_files(ws_dir: Path, described: dict[str, str], code: str) -> None:
    kind = described["accepts"]
    chooser = "" if kind == "text" else (f'<label class="drop">Dosya seç<br><input type="file" id="file" accept="{_ACCEPT.get(kind, "")}"></label>\n<small id="chosen"></small>')
    text = '<textarea id="text" aria-label="Metin" placeholder="Metni buraya yaz"></textarea>' if kind in ("text", "file") else ""
    page = load_prompt("fileapp_page.html.txt")
    for mark, value in (("__TITLE__", html.escape(described["title"])), ("__ABOUT__", html.escape(described["about"])), ("__BUTTON__", html.escape(described["button"])), ("__FILE__", chooser), ("__TEXT__", text)):
        page = page.replace(mark, value)
    (ws_dir / "static").mkdir(parents=True, exist_ok=True)
    (ws_dir / "static" / "index.html").write_text(page, encoding="utf-8")
    (ws_dir / "static" / "app.js").write_text(load_prompt("fileapp_page.js.txt"), encoding="utf-8")
    (ws_dir / "app.py").write_text(load_prompt("fileapp_app.py.txt"), encoding="utf-8")
    (ws_dir / "processor.py").write_text(code, encoding="utf-8")
    (ws_dir / "check.py").write_text(load_prompt("fileapp_check.py.txt"), encoding="utf-8")
    packages = sorted({*(p for p in workspace_requirements.declared_packages(ws_dir) if p in _ALLOWED), "fastapi", "uvicorn", "python-multipart"})
    (ws_dir / "requirements.txt").write_text("\n".join(packages) + "\n", encoding="utf-8")
    (ws_dir / "README.md").write_text(f"# {described['title']}\n\n{described['about']}\n\n## Çalıştırma\nSohbete `projeyi çalıştır` yaz ve verilen adresi aç.\n\n"
                                      "Kendin çalıştırmak için:\n```\npip install -r requirements.txt\nuvicorn app:app\n```\n\nİşlemi `processor.py` yapar; "
                                      f"`python check.py {kind}` örnek bir dosyayla dener.\n", encoding="utf-8")


def check(ws_dir: Path, kind: str) -> tuple[bool, str]:
    """Run process() on a sample in the offline container; (worked, output or traceback)."""
    wanted = [p for p in workspace_requirements.declared_packages(ws_dir) if p in _ALLOWED]
    with tempfile.TemporaryDirectory(prefix="cm6453_file_", ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", ".data"))
        workspace_docker._stage(ws_dir, wanted, stage)
        done = runner.run_workspace_command(stage, workspace_docker._sandbox_command(["python", "/sandbox/check.py", kind]), read_only_mount=True, timeout_s=90)
    output = (str(done.get("stdout") or "") + str(done.get("stderr") or "")).strip()
    return done.get("exit_code") == 0 and "SONUC " in output, output[-2000:]


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    async def write(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("fileapp_system.txt"), ask, num_predict=3500, temperature=0.2)

    yield {"type": "status", "message": "İşleme kodu yazılıyor (sunucu, sayfa ve dosya seçici hazır)..."}
    ws_dir, meta, described, code, report, passed = None, {}, {}, "", "", False
    for attempt in range(1, _ATTEMPTS + 1):
        ask = f"İstek: {prompt}\n" + (f"\nÖnceki kod:\n```python\n{code}```\nÖrnek dosyayla çalıştırınca:\n{report[-1500:]}\nHatayı düzelt; iki bloğu da yeniden ver." if code else "")
        new_described, new_code = parse(await write(ask))
        if not new_code:
            report = "Cevapta def process(data, filename, text) içeren python bloğu yoktu."
            continue
        described, code = described or new_described, new_code if emoji_policy.wanted(prompt) else emoji_policy.clean(new_code)
        if ws_dir is None:
            ws_dir = wb.safe_workspace_dir(wb.make_workspace_id(described["title"]))
            ws_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now(UTC).isoformat()
            meta = {"id": ws_dir.name, "name": described["title"], "project_type": "fullstack", "description": prompt[:180], "entry_point": "app.py",
                    "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now, "file_app": described["accepts"]}
            wb.save_workspace_meta(ws_dir, meta)
            yield {"type": "plan", "workspace": meta, "files": [{"path": "processor.py", "purpose": "işleme"}, {"path": "app.py", "purpose": "sunucu"}, {"path": "static/index.html", "purpose": "dosya seçme sayfası"}]}
        write_files(ws_dir, described, code)
        if not await asyncio.to_thread(workspace_docker.available):
            report = "Docker kapalı"
            break
        yield {"type": "status", "message": f"Örnek dosyayla deneniyor (deneme {attempt})..."}
        passed, report = await asyncio.to_thread(check, ws_dir, described["accepts"])
        if passed:
            break
        _log.warning("dosya uygulaması denemesi %s: %s", attempt, report[-600:])
    if ws_dir is None:
        raise ValueError("İşleme kodu yazılamadı; ne yapılacağını biraz daha açık yazar mısın?")
    warnings = ["Çalıştırmak için `projeyi çalıştır` yaz; dosya seçme düğmesi bilgisayarındaki dosyaları açar."]
    if passed:
        yield {"type": "status", "message": "Örnek dosyada çalıştı: " + report.split("SONUC ", 1)[1][:300]}
        warnings.append("Not: örnek dosyayla çalıştığı denendi; sonuçların doğruluğunu kendi dosyalarınla kontrol et.")
    else:
        warnings.append(f"Teslim durumu: örnek dosyada çalışmadı: {report.splitlines()[-1][:300] if report else 'denenemedi'}")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}


async def revise(ws_dir: Path, prompt: str) -> str:
    """Rewrite process() as asked; kept only when it still works on the sample. The reply for the chat."""
    import workspace_builder as wb

    meta = wb.load_workspace_meta(ws_dir)
    kind = str(meta.get("file_app"))
    target = ws_dir / "processor.py"
    before = target.read_text(encoding="utf-8")
    code, report = before, ""
    for _attempt in range(3):
        ask = (f"İstek: {meta.get('prompt')}\nKabul edilen girdi: {kind}\nMevcut processor.py:\n```python\n{code}```\nKullanıcının istediği değişiklik: {prompt}\n"
               + (f"Önceki denemenin hatası:\n{report[-1200:]}\n" if report else "") + "Çalışan kısımları koruyarak iki bloğu da ver.")
        _described, new_code = parse(await wb._ollama_generate(await wb.pick_coder_model(None), load_prompt("fileapp_system.txt"), ask, num_predict=3500, temperature=0.2))
        if not new_code or new_code == before:
            report = report or "Kod değişmedi."
            continue
        code = new_code if emoji_policy.wanted(prompt) else emoji_policy.clean(new_code)
        target.write_text(code, encoding="utf-8")
        passed, report = await asyncio.to_thread(check, ws_dir, kind)
        if passed:
            version = wb.create_snapshot(ws_dir, prompt[:60])
            meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
            wb.save_workspace_meta(ws_dir, meta)
            return "**Değişiklik uygulandı** (örnek dosyada çalıştı). Açıksa `projeyi çalıştır` ile yeniden başlat."
    target.write_text(before, encoding="utf-8")
    return "**Değişiklik UYGULANAMADI:** çalışan bir sürüm yazılamadı; uygulama eski haliyle duruyor."
