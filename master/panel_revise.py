"""Changes to a multi-screen app asked for in everyday words ("grafik koymamışsın", "böyle olacaktı", "koyu olsun").

Only the screens concerned are rewritten, each one is opened in the browser again, and a change that would break a
working screen is not applied. The answer says what was checked and what could not be.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import json_repair
import panel_builder
import panel_check
import panel_mend
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_ATTEMPTS = 3
_MAX_SCREENS = 3
_COMPLAINT_RE = re.compile(
    r"düzelt|duzelt|değiştir|degistir|geliştir|gelistir|güncelle|düzenle|ekle|kaldır|\bsil\b|büyüt|küçült|çalışmıyor|calismiyor|olmamış|olmadı|beğenmedim|begenmedim|sevmedim|bozuk|hatalı"
    r"|yapmamışsın|yapmamissin|koymamışsın|koymadın|yapmadın|eksik|\byok\b|olacaktı|olacakti|olmalı|olucak|gelmiyor|görünmüyor|gözükmüyor|açılmıyor|istemiştim|istedim|istiyorum"
    r"|\bolsun\b|\byap\b|\bkoy\b|\bgöster|basınca|tıklayınca|renk|\btema\b|daha (?:büyük|küçük|güzel|sade|koyu|açık|fazla|iyi)",
)
_ELSEWHERE_RE = re.compile(r"nedir|ne demek|nasıl yapılır|açıkla|yeni (?:bir )?(?:proje|uygulama|site)|başka bir (?:proje|site|uygulama)|sıfırdan|pdf|word|excel|sunum|e-?posta")
_NEW_PAGE_RE = re.compile(r"((?:[^\W\d_]{2,}\s+){1,5})(?:sayfa(?:sı)?|sekme(?:si)?|ekran(?:ı)?)\s+(?:da\s+|de\s+)?(?:ekle|olsun|koy|yap|lazım|aç)")
_DOES_RE = re.compile(r"(?:yen|yan|eren|iren|sunan|tutan)$")  # "listeleyen", "gösteren": what the page does, not its name
_NOT_A_NAME = {"bir", "yeni", "ayrı", "bir de", "de yeni", "bir yeni", "şu", "bu", "de", "da", "ayrıca", "ek", "mevcut", "lütfen", "bana"}
_NOT_PART = {"olan", "bulunan", "içeren", "icin", "için", "formu", "formlu", "listesi olan"}  # how the page is described, not what it is called
_COLOR_WORDS = {"mavi": "#2563eb", "lacivert": "#1e3a8a", "yeşil": "#16a34a", "kırmızı": "#dc2626", "turuncu": "#ea580c", "mor": "#7c3aed", "pembe": "#db2777",
                "sarı": "#eab308", "turkuaz": "#0d9488", "gri": "#475569", "siyah": "#111827", "bordo": "#9f1239", "kahverengi": "#92400e"}
_DARK = ("#0f172a", "#1e293b")
_LIGHT = ("#f8fafc", "#ffffff")


def _low(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def is_panel(ws_dir: Path) -> bool:
    return (ws_dir / "PLAN.md").is_file() and (ws_dir / "js" / "ui.js").is_file()


def is_complaint(prompt: str) -> bool:
    low = _low(prompt)
    return len(prompt) <= 2000 and bool(_COMPLAINT_RE.search(low)) and not _ELSEWHERE_RE.search(low)


def new_palette(prompt: str, colors: tuple[str, ...]) -> tuple[str, ...] | None:
    """The palette after a request about colours or the theme; None when the message is not about them."""
    low = _low(prompt)
    if not re.search(r"renk|tema|arka ?plan|koyu|açık|#[0-9a-f]{6}|" + "|".join(_COLOR_WORDS), low):
        return None
    bg, card, main, accent, extra = colors
    if re.search(r"koyu|karanlık|dark", low):
        bg, card = _DARK
        extra = "#f8fafc"
    elif re.search(r"açık (?:tema|renk|olsun|yap)|aydınlık|beyaz|light", low):
        bg, card = _LIGHT
        extra = "#0f172a"
    named = re.findall(r"#[0-9a-f]{6}", low) or [code for word, code in _COLOR_WORDS.items() if re.search(rf"\b{word}", low)]
    if named:
        main, accent = named[0], named[1] if len(named) > 1 else accent
    changed = (bg, card, main, accent, extra)
    return changed if changed != colors else None


def new_page_name(prompt: str, existing: list[str]) -> str:
    found = _NEW_PAGE_RE.search(_low(prompt))
    if not found:
        return ""
    words = [w for w in found.group(1).split() if w not in _NOT_A_NAME]
    does = bool(words) and bool(_DOES_RE.search(words[-1]))
    while words and (_DOES_RE.search(words[-1]) or words[-1] in _NOT_PART):
        words.pop()
    if does and words and words[-1].endswith(("leri", "ları")):  # "üyeleri listeleyen": the object's suffix is not part of the name
        words[-1] = words[-1][:-1]
    name = " ".join(words[-2:]).title()
    return "" if not name or any(_low(name) in _low(e) or _low(e) in _low(name) for e in existing) else name


async def targets(spec: panel_builder.Spec, prompt: str, ask_model: Any) -> list[int]:
    """The screens a message is about: those it names, else the model's choice."""
    low = _low(prompt)
    named = [i for i, (name, _) in enumerate(spec.screens) if _low(name)[: max(4, len(name) - 2)] in low]
    if named:
        return named[:_MAX_SCREENS]
    listed = "\n".join(f"{i}: {name} - {text[:160]}" for i, (name, text) in enumerate(spec.screens))
    raw = await ask_model('Yalnız JSON döndür: {"screens": [sıra numaraları]}. Kullanıcının söylediği değişikliğin yapılacağı sayfaları seç; emin değilsen tek sayfa seç.',
                          f"Sayfalar:\n{listed}\n\nKullanıcı: {prompt}")
    picked = (json_repair.loads_top(raw) or {}).get("screens") or []
    valid = [i for i in picked if isinstance(i, int) and 0 <= i < len(spec.screens)]
    return valid[:_MAX_SCREENS] or [0]


async def change_screen(spec: panel_builder.Spec, ws_dir: Path, index: int, prompt: str, generate: Any) -> tuple[bool, str]:
    """(applied, what was verified or why not). The old screen stays unless the new one is at least as sound."""
    path = ws_dir / "js" / f"screen{index}.js"
    old = path.read_text(encoding="utf-8")
    name = spec.screens[index][0]
    wanted = panel_builder.expected(prompt)
    wanted.pop("satir", None)
    schema = await asyncio.to_thread(panel_check.schema, ws_dir)
    before = await asyncio.to_thread(panel_check.screen, ws_dir, index, {})
    counts, shown = await asyncio.to_thread(panel_check.look, ws_dir, index)
    present = [f"{panel_check._NAMES.get(k, k)}: {counts[k]} adet" for k, number in wanted.items() if counts.get(k, 0) >= number]
    already = f" Not: bu sayfada zaten vardı ({', '.join(present)}); görmediysen aşağı kaydır ya da ne istediğini biraz daha tarif et." if present else ""
    base = (f'Uygulama: {spec.title}\nSayfa: "{name}" (sıra {index})\nVeri (ui.state bunun kopyasıdır):\n{schema}\n\nŞu anki kod:\n```js\n{old[:7000]}\n```\n\n'
            f"Kullanıcı bu sayfadan şikâyetçi ya da değişiklik istiyor; gündelik dille yazdı:\n\"{prompt}\"\n\n"
            "Ne istediğini anla ve YAP. Çalışan diğer parçaları aynen koru; hiçbirini silme. Eksik veri gerekiyorsa sayfanın başında db.x = db.x || [...] ile oluştur. "
            f"Sayfanın tamamını yeniden döndür.{panel_builder.widget_hints(name + ' ' + prompt)}")
    ask, problems = base, ["yazılamadı"]
    for _attempt in range(_ATTEMPTS):
        code = await asyncio.to_thread(panel_mend.mend, panel_builder._finished(await generate(ask), replace(spec, request=prompt)))
        path.write_text(code, encoding="utf-8")
        problems = await asyncio.to_thread(panel_check.screen, ws_dir, index, wanted)
        broken = [p for p in problems if panel_builder._is_broken(p)]
        fresh = [p for p in problems if p not in before]
        same = code.strip() == old.strip() or (shown and (await asyncio.to_thread(panel_check.look, ws_dir, index))[1] == shown)
        if not same and not broken and not any("eksik" in p for p in fresh):
            checked = f"; ekranda doğrulandı: {', '.join(panel_check._NAMES.get(k, k) for k in wanted)}" if wanted else ""
            return True, f"\"{name}\" sayfası değiştirildi ve tarayıcıda sorunsuz açıldı{checked}" + (f" (kalan uyarı: {fresh[0][:140]})" if fresh else "") + already
        reason = "ekranda görünür hiçbir değişiklik olmadı; isteneni görünür biçimde yap" if same else "; ".join(problems)[:500]
        ask = f"{base}\n\nÖnceki denemen kabul edilmedi: {reason}\nBu sorunları gidererek yeniden yaz."
    path.write_text(old, encoding="utf-8")
    why = "; ".join(problems)[:160] or "ekranda görünür bir değişiklik oluşmadı"
    return False, f"\"{name}\" sayfasında istediğin değişikliği yapamadım, eski hâli duruyor ({why}).{already}"


def _save(ws_dir: Path, spec: panel_builder.Spec, prompt: str, indexes: list[int]) -> None:
    """The demand becomes part of the screen's plan, so a later change keeps it."""
    screens = list(spec.screens)
    for index in indexes:
        name, text = screens[index]
        screens[index] = (name, f"{text} Sonradan istenen: {' '.join(prompt.split())[:200]}")
    (ws_dir / "PLAN.md").write_text(f"# {spec.title}\n\n" + "".join(f"## {name}\n{text}\n\n" for name, text in screens), encoding="utf-8")


def _spec_of(ws_dir: Path, meta: dict[str, Any]) -> panel_builder.Spec | None:
    spec = panel_builder.parse(str(meta.get("prompt") or ""))
    plan = (ws_dir / "PLAN.md").read_text(encoding="utf-8")
    screens = tuple((name.strip(), text.strip()) for name, text in re.findall(r"^## (.+)\n(.*)$", plan, re.MULTILINE))
    if spec is None or not screens:
        return None
    colors = tuple(meta.get("colors") or spec.colors)
    return replace(spec, screens=screens, colors=colors, deadline=0.0)


def _add_page(ws_dir: Path, spec: panel_builder.Spec, name: str, prompt: str) -> panel_builder.Spec:
    bigger = replace(spec, screens=(*spec.screens, (name, " ".join(prompt.split())[:300])))
    index = len(bigger.screens) - 1
    (ws_dir / "js" / f"screen{index}.js").write_text("", encoding="utf-8")
    html = (ws_dir / "index.html").read_text(encoding="utf-8")
    html = html.replace("</nav>", f'<button type="button">{name}</button></nav>', 1).replace("</main>", f'<section hidden aria-label="{name}"></section></main>', 1)
    html = html.replace("</body>", f'<script src="js/screen{index}.js"></script>\n</body>', 1)
    (ws_dir / "index.html").write_text(html, encoding="utf-8")
    return bigger


async def stream(ws_id: str, prompt: str) -> AsyncIterator[dict[str, Any]]:
    """{"type": "status"|"done", ...} events of one change request."""
    import workspace_builder as wb

    ws_dir = wb.safe_workspace_dir(ws_id)
    meta = wb.load_workspace_meta(ws_dir)
    spec = _spec_of(ws_dir, meta)
    if spec is None:
        yield {"type": "done", "applied": False, "lines": ["Bu projenin sayfa planı okunamadı; değişiklik yapılmadı."], "workspace": meta, "tree": wb.build_file_tree(ws_dir)}
        return
    wb.create_snapshot(ws_dir, "Değişiklikten önce")
    (ws_dir / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt") + "\n", encoding="utf-8")  # the platform's own helpers, as they are now
    model = await wb.pick_coder_model(panel_builder.MODEL)
    system = load_prompt("panel_system.txt")

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, system, ask, num_predict=6000, temperature=0.2)

    async def choose(instruction: str, ask: str) -> str:
        return await wb._ollama_generate(model, instruction, ask, num_predict=200, temperature=0.0)

    lines: list[str] = []
    applied = False
    palette = new_palette(prompt, spec.colors)
    if palette:
        spec = replace(spec, colors=palette)
        (ws_dir / "css" / "styles.css").write_text(panel_builder.styles(spec), encoding="utf-8")
        meta["colors"] = list(palette)
        applied = True
        lines.append(f"Renkler değiştirildi: arka plan {palette[0]}, ana renk {palette[2]}")
    added = new_page_name(prompt, [name for name, _ in spec.screens]) if len(spec.screens) < 6 else ""
    if added:
        spec = _add_page(ws_dir, spec, added, prompt)
        yield {"type": "status", "message": f"\"{added}\" sayfası yazılıyor..."}
        left = await panel_builder._write_screen(spec, ws_dir, len(spec.screens) - 1, generate)
        applied = True
        lines.append(f"\"{added}\" sayfası eklendi" + (f" (kalan sorun: {left[0][:160]})" if left else " ve tarayıcıda sorunsuz açıldı"))
        _save(ws_dir, spec, "", [])
    only_colors = palette and not re.search(r"grafik|tablo|düğme|buton|form|liste|kart|sayfa|çalışm|yok|eksik|ekle", _low(prompt))
    if not added and not only_colors:
        chosen = await targets(spec, prompt, choose)
        done: list[int] = []
        for index in chosen:
            yield {"type": "status", "message": f"\"{spec.screens[index][0]}\" sayfası isteğine göre yeniden yazılıyor ve tarayıcıda deneniyor..."}
            ok, said = await change_screen(spec, ws_dir, index, prompt, generate)
            lines.append(said)
            if ok:
                applied = True
                done.append(index)
        _save(ws_dir, spec, prompt, done)
    meta["updated_at"] = datetime.now(UTC).isoformat()
    if applied:
        wb.create_snapshot(ws_dir, f"Değişiklik: {prompt[:60]}")
        meta["versions"] = wb.list_snapshots(ws_dir)
    wb.save_workspace_meta(ws_dir, meta)
    _log.info("panel değişikliği: %s", json.dumps(lines, ensure_ascii=False))
    yield {"type": "done", "applied": applied, "lines": lines, "workspace": meta, "tree": wb.build_file_tree(ws_dir)}
