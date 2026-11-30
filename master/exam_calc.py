"""A net calculator for a real exam: research first, then arithmetic written by the platform, never by the model.

The web is searched for the exam, the model reads out its tests and question counts, the penalty rule is taken from the
sources' own words when they state it, and every number that no source shows is marked for the user to check.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import json_repair
import research_context
from prompt_loader import load_prompt

_ASK_RE = re.compile(r"\b(?:net|puan)\w*\s+hesap|hesap\w*\s+(?:net|puan)|(?:kpss|tyt|ayt|yks|lgs|ales|dgs|yds|msü|sınav\w*)\b[^.?!]{0,40}\bnet\b", re.IGNORECASE)
_WISH_RE = re.compile(r"istiyorum|isterim|lazım|gerekiyor|\byap\w*|hazırla\w*|oluştur\w*|\bkur\w*|tasarla\w*|geliştir\w*|\bkodla\w*", re.IGNORECASE)
_NOT_RE = re.compile(r"nasıl hesaplanır|nedir|kaç (?:net|puan)", re.IGNORECASE)
_WORDS = {"üç": 3, "dört": 4, "beş": 5}
_EXAM_RE = re.compile(r"\b(kpss|tyt|ayt|yks|lgs|ales|dgs|yds|yökdil|msü|öabt|ekpss|dus|tus|ehliyet)\w*", re.IGNORECASE)


def wants(prompt: str) -> bool:
    """A request to build an exam net calculator (not a question about one)."""
    return len(prompt) <= 600 and bool(_ASK_RE.search(prompt) and _WISH_RE.search(prompt)) and not _NOT_RE.search(prompt)


def penalty_in(text: str) -> int | None:
    """The rule as the sources word it: 4 for "4 yanlış 1 doğruyu götürür"; 0 for "yanlışlar götürmez"; None when unsaid."""
    low = text.lower()
    counts = [_WORDS.get(m, 0) or int(m) for m in re.findall(r"\b([345]|üç|dört|beş)\s+yanlış(?:\s+cevap)?\s*,?\s*(?:1|bir)\s+doğru", low)]
    if counts:
        return max(set(counts), key=counts.count)
    if re.search(r"yanlış\w*[^.]{0,40}(?:götürmez|götürmüyor|etkilemez|etkilemiyor)", low):
        return 0
    return None


def _queries(prompt: str) -> list[str]:
    """Two short searches (the test layout, the penalty rule) work far better than the whole sentence."""
    named = _EXAM_RE.search(prompt)
    subject = named.group(0) if named else research_context._query(_ASK_RE.sub(" ", prompt))
    return [f"{subject} sınavı soru sayısı test dağılımı", f"{subject} yanlış doğruyu götürür mü net hesaplama"]


def _search(prompt: str) -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for query in _queries(prompt):
        for source in research_context.page_facts.enrich(research_context.web_search(query), query)[:4]:
            found.setdefault(source.get("url", ""), source)
    return list(found.values())[:7]


def _shown(name: str, count: int, text: str) -> bool:
    """A source puts this number next to this test ("Genel Yetenek 60", "30 Türkçe soru")."""
    word = re.escape(name.split()[0])
    return bool(re.search(rf"{word}[^.;]{{0,45}}?(?<!\d){count}(?!\d)|(?<!\d){count}(?!\d)\s*(?:soruluk\s+)?{word}", text, re.IGNORECASE))


def _without_totals(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A row that only adds up the others ("GY ve GK 120" next to its two tests) would count questions twice."""
    return [s for s in sections if not (len(sections) > 2 and any(s["questions"] == sum(x["questions"] for x in pair) for pair in _pairs(sections, s) if all(x["name"].lower() in s["name"].lower() for x in pair)))]


def _pairs(sections: list[dict[str, Any]], skip: dict[str, Any]):
    others = [s for s in sections if s is not skip]
    return ([a, b] for i, a in enumerate(others) for b in others[i + 1 :])


def spec_from(data: dict[str, Any], source_text: str, request: str) -> dict[str, Any] | None:
    """The validated structure; None when the model gave nothing usable."""
    sections = []
    for item in (data.get("sections") or [])[:20]:
        if not isinstance(item, dict):
            continue
        name, count = " ".join(str(item.get("name") or "").split())[:60], item.get("questions")
        if name and type(count) is int and 0 < count <= 300:
            sections.append({"name": name, "questions": count, "unverified": not _shown(name, count, source_text)})
    sections = _without_totals(sections)
    if not sections:
        return None
    asked = penalty_in(request)  # what the user says wins, then the sources, then the model
    found = asked if asked is not None else penalty_in(source_text)
    penalty = found if found is not None else data.get("penalty")
    return {"exam": " ".join(str(data.get("exam") or "Sınav").split())[:40], "sections": sections,
            "penalty": penalty if penalty in (0, 3, 4, 5) else 4, "penalty_unverified": found is None,
            "notes": [" ".join(str(n).split())[:240] for n in (data.get("notes") or [])[:4]]}


def _rule(spec: dict[str, Any]) -> str:
    text = f"{spec['penalty']} yanlış 1 doğruyu götürür: net = doğru - yanlış / {spec['penalty']}" if spec["penalty"] else "Yanlışlar doğruyu götürmez: net = doğru sayısı"
    return text + (" (kaynaklarda açıkça bulunamadı, doğrula)" if spec["penalty_unverified"] else "")


def write(ws_dir: Path, spec: dict[str, Any], sources: list[dict[str, str]]) -> None:
    title = html.escape(f"{spec['exam']} Net Hesaplayıcı")
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in spec["notes"])
    listed = "".join(f'<li><a href="{html.escape(s["url"])}" target="_blank" rel="noopener">{html.escape(s["title"])}</a></li>' for s in sources if s.get("url", "").startswith("http"))
    star = "<p>* soru sayısı kaynaklarda doğrulanamadı.</p>" if any(s["unverified"] for s in spec["sections"]) else ""
    page = (f'<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{title}</title>\n'
            f'<link rel="icon" href="data:,">\n<link rel="stylesheet" href="styles.css">\n</head>\n<body>\n<main>\n<h1>{title}</h1>\n<p class="rule">{html.escape(_rule(spec))}</p>\n'
            '<div class="scroll"><table><thead><tr><th>Test</th><th>Soru</th><th>Doğru</th><th>Yanlış</th><th>Boş</th><th>Net</th></tr></thead><tbody id="rows"></tbody></table></div>\n'
            '<div class="total"><span>Toplam net</span><strong id="total">0</strong></div>\n<p id="problem" role="alert"></p>\n'
            '<button type="button" id="save">Sonucu kaydet</button> <button type="button" id="clear" class="ghost">Temizle</button>\n<ul id="history"></ul>\n'
            f'<footer>{star}<p>Bu araç yalnız net hesaplar; puan katsayıları her sınavda açıklandığı için puan tahmini yapmaz. Resmi kılavuzdan doğrula.</p>'
            f'{f"<ul>{notes}</ul>" if notes else ""}{f"<p>Kaynaklar</p><ul>{listed}</ul>" if listed else ""}</footer>\n</main>\n'
            '<script src="exam.js"></script>\n<script src="calc.js"></script>\n</body>\n</html>\n')
    (ws_dir / "index.html").write_text(page, encoding="utf-8")
    (ws_dir / "styles.css").write_text(load_prompt("exam_styles.css.txt"), encoding="utf-8")
    (ws_dir / "calc.js").write_text(load_prompt("exam_page.js.txt"), encoding="utf-8")
    (ws_dir / "exam.js").write_text(f"const EXAM = {json.dumps(spec, ensure_ascii=False, indent=2)};\n", encoding="utf-8")
    (ws_dir / "exam.json").write_text(json.dumps({"spec": spec, "sources": sources}, ensure_ascii=False, indent=2), encoding="utf-8")
    table = "".join(f"| {s['name']} | {s['questions']}{' *' if s['unverified'] else ''} |\n" for s in spec["sections"])
    (ws_dir / "README.md").write_text(f"# {spec['exam']} Net Hesaplayıcı\n\n{_rule(spec)}\n\n| Test | Soru |\n|---|---|\n{table}\n## Kaynaklar\n"
                                      + "".join(f"- {s['title']}: {s['url']}\n" for s in sources), encoding="utf-8")


def _summary(spec: dict[str, Any], sources: list[dict[str, str]]) -> str:
    sections = ", ".join(f"{s['name']} {s['questions']}{' (doğrula)' if s['unverified'] else ''}" for s in spec["sections"])
    read = f"{len(sources)} web kaynağı okundu" if sources else "web kaynağına ulaşılamadı, yapı modelin bilgisinden"
    return f"Sınav yapısı ({read}): {sections}. Kural: {_rule(spec)}."


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    yield {"type": "status", "message": "Sınavın soru dağılımı ve puanlama kuralı web'de araştırılıyor..."}
    sources = await asyncio.to_thread(_search, prompt)
    source_text = "\n".join(f"{s.get('title', '')}: {s.get('snippet', '')} {s.get('facts', '')}" for s in sources)
    ask = f"Kullanıcının isteği: {prompt}\n\nKaynaklar:\n{source_text[:9000] or 'kaynak bulunamadı'}"
    spec = None
    for _attempt in range(2):
        raw = await wb._ollama_generate(model, load_prompt("exam_spec.txt"), ask, num_predict=1200, temperature=0.0)
        if spec := spec_from(json_repair.loads_top(raw) or {}, source_text, prompt):
            break
    if spec is None:
        raise ValueError("Sınavın yapısı çıkarılamadı. Testleri ve soru sayılarını yazarsan hesaplayıcıyı onlarla kurarım.")
    ws_id = wb.make_workspace_id(f"{spec['exam']} net")
    ws_dir = wb.safe_workspace_dir(ws_id)
    ws_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": f"{spec['exam']} Net Hesaplayıcı", "project_type": "web", "description": prompt[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": model, "prompt": prompt, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    yield {"type": "plan", "workspace": meta, "files": [{"path": "index.html", "purpose": "hesaplayıcı"}, {"path": "README.md", "purpose": "kural ve kaynaklar"}]}
    yield {"type": "status", "message": _summary(spec, sources)}
    write(ws_dir, spec, [{"title": s.get("title", ""), "url": s.get("url", "")} for s in sources])
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    warnings = ["Varsayım: soru sayılarını resmi sınav kılavuzundan doğrula; yanlışsa 'Türkçe 30 soru olacak' gibi yazman yeterli."]
    yield {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}


async def revise(ws_dir: Path, prompt: str) -> str:
    """Change the exam structure as the user says and rebuild the page; the reply for the chat."""
    import workspace_builder as wb

    stored = json.loads((ws_dir / "exam.json").read_text(encoding="utf-8"))
    old = stored["spec"]
    ask = f"Mevcut yapı: {json.dumps(old, ensure_ascii=False)}\nKullanıcının düzeltmesi: {prompt}\nDüzeltilmiş yapının tamamını aynı biçimde ver."
    raw = await wb._ollama_generate(await wb.pick_coder_model(None), load_prompt("exam_spec.txt"), ask, num_predict=1200, temperature=0.0)
    data = json_repair.loads_top(raw) or {}
    new = spec_from(data, "", prompt)
    if new is None or (new["sections"], new["penalty"], new["exam"]) == (old["sections"], old["penalty"], old["exam"]):
        return "**Değişiklik UYGULANAMADI:** neyin değişeceğini anlayamadım. Örnek: \"Türkçe 30 soru olacak\" ya da \"3 yanlış 1 doğruyu götürsün\"."
    asked = penalty_in(prompt)
    new["penalty"], new["penalty_unverified"] = (asked, False) if asked is not None else (new["penalty"], old["penalty_unverified"] and new["penalty"] == old["penalty"])
    for section in new["sections"]:
        before = next((s for s in old["sections"] if s["name"] == section["name"] and s["questions"] == section["questions"]), None)
        section["unverified"] = before["unverified"] if before else False
    write(ws_dir, new, stored["sources"])
    meta = wb.load_workspace_meta(ws_dir)
    version = wb.create_snapshot(ws_dir, prompt[:60])
    meta.update(versions=wb.list_snapshots(ws_dir), active_version=version["version"])
    wb.save_workspace_meta(ws_dir, meta)
    return "**Değişiklik uygulandı.** " + _summary(new, stored["sources"])
