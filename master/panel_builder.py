"""Multi-screen apps, one screen at a time: a small model cannot hold a whole panel in one file.

The shell (navigation, theme, phone frame, widgets) is fixed code from prompts/. The model writes only the sample data and
the body of each screen; every screen is then opened in a real browser and repaired when it fails.
"""

from __future__ import annotations

import asyncio
import html
import logging
import os
import re
import shutil
import subprocess
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import asset_vault
import done_gate
import emoji_policy
import panel_check
import panel_mend
import panel_plan
import panel_shop
import panel_templates
import screen_list
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
_COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")
_STUB_RE = re.compile(r"(?://|/\*)[^\n]*(?:buraya|burada olacak|eklenecek|TODO|diğer|\.\.\.)|=>\s*\{\s*(?:/\*[^*]*\*/\s*|//[^\n]*\s*)?\}", re.IGNORECASE)
_ATTEMPTS = 4
MAX_SCREENS = 12
_ICON_NAMES = ("ev, kisi, sepet, arama, yildiz, kalp, oynat, onay, takvim, saat, zil, kilit, kamera, enerji, kutu, arac, grafik, muzik, film, ucak, "
               "kitap, yaprak, damla, agirlik, kart, telefon, konum, ayar, yemek, belge, hayvan")
# measured on an 8 GB card: qwen3.5:9b stays fully on the GPU, writes a screen in about 40 s and fills far more of it
# than qwen2.5-coder:7b did; the 14B spills to the CPU and made one project take 46 minutes
MODEL = os.environ.get("PANEL_CODER_MODEL", "qwen3.5:9b")
REPAIR_MODEL = os.environ.get("PANEL_REPAIR_MODEL", "qwen3.5:9b")
_BROKEN = ("dondu", "kod metni", "neredeyse boş", "tablo boş açılıyor")
_DEFAULT_COLORS = ("#f8fafc", "#ffffff", "#4f46e5", "#06b6d4", "#f59e0b")


@dataclass(frozen=True)
class Spec:
    title: str
    screens: tuple[tuple[str, str], ...]  # (name, what it holds)
    colors: tuple[str, ...]
    phone: bool
    request: str
    deadline: float = 0.0  # time.monotonic() by which the app must be handed over; 0 for no limit


def _screen_names(prompt: str) -> list[str]:
    if listed := screen_list.listed(prompt):
        return [name for name, _ in listed]
    found = [n.strip() for n in re.findall(r"^\s*\d+[.)]\s*([^:\n]{2,30}):", prompt, re.MULTILINE)]
    return found if len(found) >= 3 else []


def _described(prompt: str, names: list[str], name: str) -> str:
    """The text that follows "Name:" up to the next screen's own heading."""
    others = "|".join(re.escape(n) for n in names if n != name) or "(?!)"
    found = re.search(rf"(?<![\w]){re.escape(name)}(?:\s+ve\s+[^\W\d]+)?\s*:\s*(.+?)(?=(?:\s|^)(?:\d+[.)]\s*)?(?:{others})\s*(?:ve\s+\w+\s*)?:|\Z)", prompt.split("Ekranlar:")[-1], re.DOTALL)
    return found.group(1).strip() if found else ""


def parse(prompt: str) -> Spec | None:
    names = _screen_names(prompt)[:MAX_SCREENS]
    if len(names) < 2:
        return None
    notes = dict(screen_list.listed(prompt))
    screens = tuple((name, _described(prompt, names, name) or notes.get(name, "")) for name in names)
    given = [c.lower() for c in _COLOR_RE.findall(prompt)]
    colors = tuple((given + list(_DEFAULT_COLORS[len(given):]))[:5])
    title = re.split(r"\s+adlı\b|[\n.:]", prompt.strip(), maxsplit=1)[0].strip()[:60] or "Uygulama"
    phone = bool(re.search(r"telefon ekranı|mobil (?:uygulama|ekran)", prompt, re.IGNORECASE))
    seconds = panel_plan.budget_seconds(prompt)
    # a fifth is kept back for planning, the delivery checks and a model that is slow to load
    return Spec(title, screens, colors, phone, prompt, time.monotonic() + seconds * 0.8 if seconds else 0.0)


def _luminance(color: str) -> float:
    r, g, b = (int(color[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _readable_on(color: str) -> str:
    return "#111827" if _luminance(color) > 0.45 else "#ffffff"


def styles(spec: Spec) -> str:
    bg, card, main, accent, extra = spec.colors
    wanted = extra if abs(_luminance(extra) - _luminance(bg)) > 0.55 else _readable_on(bg)  # a fifth colour that reads as text is the text colour
    sheet = load_prompt("panel_styles.css.txt")
    for mark, value in (("__BG__", bg), ("__CARD__", card), ("__MAIN__", main), ("__ACCENT__", accent), ("__EXTRA__", extra), ("__TEXT__", wanted), ("__ONMAIN__", _readable_on(main))):
        sheet = sheet.replace(mark, value)
    return sheet


def page(spec: Spec) -> str:
    title = html.escape(spec.title)
    menu = "".join(f'<button type="button">{html.escape(name)}</button>' for name, _ in spec.screens)
    sections = "".join(f"<section hidden aria-label=\"{html.escape(name)}\"></section>" for name, _ in spec.screens)
    scripts = "".join(f'<script src="js/screen{i}.js"></script>\n' for i in range(len(spec.screens)))
    return (f'<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{title}</title>\n'
            f'<link rel="icon" href="data:,">\n<link rel="stylesheet" href="css/styles.css">\n</head>\n<body class="{"phone" if spec.phone else "wide"}">\n<div class="app">\n<header><h1>{title}</h1><nav>{menu}</nav>'
            f'<button type="button" id="reset" class="btn ghost small">Sıfırla</button></header>\n<main>{sections}</main>\n</div>\n'
            '<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>\n<script src="js/ui.js"></script>\n<script src="js/data.js"></script>\n' + scripts + "</body>\n</html>\n")


def _finished(raw: str, spec: Spec) -> str:
    """The code block of an answer, without emojis unless the user asked for them."""
    code = code_of(raw)
    return code if emoji_policy.wanted(spec.request) else emoji_policy.clean(code)


def code_of(raw: str) -> str:
    blocks = re.findall(r"```(?:javascript|js)?\s*\n(.*?)```", raw, re.DOTALL)
    return (max(blocks, key=len) if blocks else raw.strip().strip("`")).strip() + "\n"


_FEATURES = (  # words of a screen's description -> what must be visible on it
    (r"tablo|liste(?:si)?\b", {"satir": 5}), (r"grafi[kğ]", {"grafik": 1}), (r"form", {"form": 2}), (r"arama", {"arama": 1}),
    (r"kaydırıcı", {"kaydirici": 1}), (r"anahtar", {"anahtar": 1}), (r"ilerleme|hedef çubuk", {"ilerleme": 1}), (r"düğme", {"dugme": 1}),
    (r"kart|karo|ızgara|harita", {"kart": 3}), (r"takvim", {"takvim": 1}),
)


def expected(description: str) -> dict[str, int]:
    """The visible things a screen's description asks for, with the smallest acceptable number."""
    low = description.replace("I", "ı").replace("İ", "i").lower()
    wanted: dict[str, int] = {}
    for pattern, needs in _FEATURES:
        if re.search(pattern, low):
            wanted.update(needs)
    if rows := re.search(r"(\d+)\s*(?:satırlık|hisselik)", low):
        wanted["satir"] = int(rows.group(1))
    kinds = sum(bool(re.search(word, low)) for word in (r"çizgi", r"halka|pasta", r"sütun grafi|çubuk grafi|, sütun (?:ve )?grafi"))
    if "grafik" in low or "grafiğ" in low:
        wanted["grafik"] = max(wanted.get("grafik", 1), kinds)
    if charts := re.search(r"(\d+)\s*grafik", low):
        wanted["grafik"] = int(charts.group(1))
    if seats := re.search(r"(\d+)\s*x\s*(\d+)\s*koltuk", low):
        wanted["koltuk"] = int(seats.group(1)) * int(seats.group(2))
        wanted.pop("kart", None)
    return wanted


_WIDGETS = (  # words of a screen's description -> the ready widget that draws it
    (r"koltuk", "Koltuk haritasını ui.seats(satır, sütun, {taken, selected, onPick}) ile çiz; kendi koltuk düğmelerini yazma."),
    (r"pano|sütun(?:lu|lar)|sürükle", "Sütunları ui.board(sütunlar, taşımaİşlevi) ile çiz."),
    (r"durum adım|aşama|sipariş takib|adım çubu", "Aşamaları ui.steps(adlar, etkinSıra) ile göster."),
    (r"arama", "Aramayı kendin yazma: ui.table ve ui.gallery arama kutusunu içinde getirir; ui.input ile arama yapma."),
    (r"takvim", "Takvimi ui.calendar({year, month, events:[{date, title}]}) ile çiz; ay değiştirme düğmeleri ui.local.ay değerini değiştirsin."),
    (r"kaydırıcı", "Kaydırıcı: ui.slider(etiket, değer, min, max, yeni => {...}); kartın extra alanına koyabilirsin."),
    (r"anahtar|aç/kapa", "Aç/kapat: ui.toggle(etiket, açıkMı, yeni => {...}); düğme yerine bunu kullan."),
    (r"kart|ızgara|karo|albüm|ürün|film|cihaz|poster|menü|restoran|egzersiz", "Kartları ui.gallery(dizi, x => ui.tile({title, text, badge, art: x.simge || true, actions}), 4) ile çiz; arama kutusu galerinin içindedir, kendi aramanı yazma."),
)


def widget_hints(description: str) -> str:
    low = description.replace("I", "ı").replace("İ", "i").lower()
    return "".join(f"\n{advice}" for pattern, advice in _WIDGETS if re.search(pattern, low))


def _data_ask(spec: Spec) -> str:
    wanted = "\n".join(f"- {name}: {text}" for name, text in spec.screens)
    records = max([10, *(expected(text).get("satir", 0) for _name, text in spec.screens)])
    pictures = ("Görsel gereken kayda emoji alanı (simge) ekle." if emoji_policy.wanted(spec.request)
                else f"Emoji KULLANMA. Görsel gereken kayda simge alanı ekle; değeri şu adlardan biri olsun: {_ICON_NAMES}.")
    charted = any(expected(text).get("grafik") for _name, text in spec.screens)
    history = " Değeri zamanla izlenen her ana kayda (hisse, ürün, cihaz gibi) gecmis alanı ekle: 12 sayılık dizi, ör. gecmis: [101, 103, 102, ...]." if charted else ""
    lists = ", ".join(f"'{name}'" for name, _ in spec.screens)
    today = datetime.now(UTC).date().isoformat()
    return (f"Uygulama: {spec.title}\nBugün: {today} (tarihleri bu ayın günlerinden ver).\nHer ekranın gösterdiği şeyler için ayrı bir dizi olmalı; şu ekranların hiçbiri verisiz kalmasın: {lists}.\nEkranlar:\n{wanted}\n\nBu uygulamanın bütün ekranlarının kullanacağı örnek veriyi yaz. Biçim tam olarak: App.data = {{ ... }};\n"
            f"Türkçe ve gerçekçi olsun. Yalnız üst düzey diziler ve sayılar kullan, iç içe yapı kurma. Her dizide en az 10, ana listede {records} kaydın TAMAMINI tek tek yaz; \"...\" ya da \"diğer kayıtlar\" yorumu bırakma. Her kayıtta benzersiz id olsun. Yalnız veri yaz, fonksiyon yazma. İnternet resmi bağlantısı koyma; {pictures}{history}"
            " Adlar birbirinden farklı olsun, tür/kategori alanlarında en az 4 ayrı değer kullan. Grafik gereken her konu için en az 7 noktalık bir zaman dizisi ekle (ör. haftalik: [{gun: 'Pzt', deger: 12}, ...]).")


def _screen_ask(spec: Spec, index: int, data: str, schema: str = "") -> str:
    name, text = spec.screens[index]
    return (f"Uygulama: {spec.title}\nYazacağın ekran: \"{name}\" (sıra {index})\nBu ekranda olması gerekenlerin HEPSİ: {text or name}\n\n"
            f"Kullanılacak veri (ui.state bunun kopyasıdır):\n{schema or data[:6000]}\n"
            "Yalnız bu adları ve alanları kullan; başka alan gerekiyorsa önce oluştur.\n\n"
            f"Biçim tam olarak:\nApp.screen({index}, (root, ui) => {{\n  const db = ui.state;\n  root.append(...);\n}});\n"
            f"Tarayıcıda sayılacak asgari öğeler: {expected(text)}{widget_hints(name + ' ' + text)}\n"
            "İstenen her öğeyi gerçekten yap; yorumla geçiştirme. Veride olmayan bir alan gerekiyorsa ekranın içinde varsayılanını oluştur.")


def _weight(problems: list[str]) -> tuple[int, int]:
    """A screen that cannot be drawn is worse than any number of missing parts."""
    return sum(1 for p in problems if _is_broken(p)), sum(p.count(";") + 1 for p in problems)


def _is_broken(problem: str) -> bool:
    return problem.startswith(panel_check.ERROR) or any(mark in problem for mark in _BROKEN)


def _syntax_line(path: Path) -> str:
    """The browser only says "Unexpected token"; node also shows the line, which the model needs to fix it."""
    node = shutil.which("node")
    if not node:
        return ""
    try:
        done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False)  # noqa: S603, RUF100  # own file
    except (OSError, subprocess.TimeoutExpired) as exc:
        _log.warning("sözdizimi denetimi yapılamadı: %s", exc)
        return ""
    lines = done.stderr.split("\n")
    return "Sözdizimi hatasının yeri:\n" + "\n".join(lines[1:3]) if done.returncode and len(lines) > 2 else ""


def _error_line(path: Path, problems: list[str]) -> str:
    """The code line a runtime error points at ("[satır N]" is added by the shell)."""
    found = re.search(r"\[satır (\d+)\]", " ".join(problems))
    lines = path.read_text(encoding="utf-8").split("\n")
    return f"Hata veren satır: {lines[int(found.group(1)) - 1].strip()[:200]}" if found and 0 < int(found.group(1)) <= len(lines) else ""


_ATTEMPT_S = 75  # one write and its browser check on the 8 GB card
_SCREEN_S = 150  # without a deadline, a screen still gets only this long before the platform's own one stands in


def time_for(spec: Spec, index: int, now: float) -> float:
    """Seconds screen `index` may take: what is left, shared between the screens still to be written."""
    return _SCREEN_S if not spec.deadline else (spec.deadline - now) / max(1, len(spec.screens) - index)


async def _write_screen(spec: Spec, ws_dir: Path, index: int, generate: Any, last: Any = None) -> list[str]:
    """Writes screen `index`, trying again with the browser's complaints; returns what is still wrong."""
    path = ws_dir / "js" / f"screen{index}.js"
    data = (ws_dir / "js" / "data.js").read_text(encoding="utf-8")
    schema = await asyncio.to_thread(panel_check.schema, ws_dir)
    ask, best, best_problems = _screen_ask(spec, index, data, schema), "", [panel_check.ERROR + "yazılamadı"]
    started = time.monotonic()
    share = time_for(spec, index, started)
    for attempt in range(_ATTEMPTS):
        if (attempt and time.monotonic() - started + _ATTEMPT_S > share) or (spec.deadline and not attempt and spec.deadline - started < _ATTEMPT_S / 2):
            break  # no time for another try: keep the best, or the data table below
        write = last if last and attempt == _ATTEMPTS - 1 else generate
        code = await asyncio.to_thread(panel_mend.mend, _finished(await write(ask), spec))
        path.write_text(code, encoding="utf-8")
        stub = _STUB_RE.search(code)
        problems = [f"yer tutucu bırakılmış, bu kısmı gerçekten yaz: {stub.group().strip()[:80]}"] if stub else []
        problems += await asyncio.to_thread(panel_check.screen, ws_dir, index, expected(spec.screens[index][1]))
        if renamed := panel_mend.misspelled(code, " ".join(problems)):
            path.write_text(renamed, encoding="utf-8")
            again = await asyncio.to_thread(panel_check.screen, ws_dir, index, expected(spec.screens[index][1]))
            if _weight(again) < _weight(problems):
                code, problems = renamed, again
            else:
                path.write_text(code, encoding="utf-8")
        if place := _syntax_line(path) or _error_line(path, problems):
            problems = [*problems, place]
        _log.warning("ekran %s deneme %s: %s", index, attempt + 1, "; ".join(problems)[:400] or "temiz")
        if not best or _weight(problems) < _weight(best_problems):
            best, best_problems = code, problems
        if not problems:
            break
        if attempt == _ATTEMPTS - 2:  # still failing: a fresh, simpler try instead of patching the same code again
            ask = f"{_screen_ask(spec, index, data, schema)}\nÖnceki denemeler şu yüzden reddedildi: {'; '.join(problems)[:500]}\nBu kez daha kısa ve sade yaz."
            continue
        ask = f"{_screen_ask(spec, index, data, schema)}\n\nÖnceki denemen şöyle bitti:\n```js\n{code[:6000]}\n```\nTarayıcıda görülen sorunlar:\n- " + "\n- ".join(problems) + "\nSorunları gidererek ekranın tamamını yeniden yaz."
    if any(_is_broken(p) for p in best_problems):  # never hand over a blank or crashing screen
        best = await asyncio.to_thread(panel_templates.stand_in, ws_dir, index, spec.screens[index][0], spec.screens[index][1])
        reason = next(p for p in best_problems if _is_broken(p))
        best_problems = [f"ekran model tarafından yazılamadı, yerine platformun hazır kayıt ekranı kondu: ekleme, silme, arama çalışır ama istediğin özel düzen yok ({reason[:120]})"]
    path.write_text(best, encoding="utf-8")
    return best_problems


async def _write_data(ws_dir: Path, spec: Spec, generate: Any, last: Any = None) -> str:
    """`generate` and `last` are asked with the data-only instructions."""
    path = ws_dir / "js" / "data.js"
    ask, best = _data_ask(spec), ""
    for attempt in range(_ATTEMPTS):
        data = _finished(await (last if last and attempt else generate)(ask), spec)
        path.write_text(data, encoding="utf-8")
        problems = (["veri yerine ekran kodu yazdın: yalnız App.data = { ... }; yaz"] if re.search(r"App\.screen|\bui\.|=>", data)
                    else await asyncio.to_thread(panel_check.data, ws_dir))
        if not problems or (spec.deadline and attempt and spec.deadline - time.monotonic() < len(spec.screens) * _ATTEMPT_S):
            return data
        if all("kayıt" in p for p in problems) and len(data) > len(best):
            best = data  # it runs, it is only too small
        ask = f"{_data_ask(spec)}\n\nÖnceki denemenin sorunu: {problems[0]}. Sözdizimi doğru ve eksiksiz yaz."
    data = best or "App.data = {};\n"
    path.write_text(data, encoding="utf-8")
    return data


def _workspace(spec: Spec, model: str) -> tuple[Path, dict[str, Any]]:
    import workspace_builder as wb

    ws_id = wb.make_workspace_id(spec.title)
    ws_dir = wb.safe_workspace_dir(ws_id)
    for folder in ("css", "js"):
        (ws_dir / folder).mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    meta = {"id": ws_id, "name": spec.title, "project_type": "web", "description": spec.request[:180], "entry_point": "index.html",
            "requested_dirs": [], "model": model, "prompt": spec.request, "created_at": now, "updated_at": now}
    wb.save_workspace_meta(ws_dir, meta)
    (ws_dir / "PLAN.md").write_text(f"# {spec.title}\n\n" + "".join(f"## {name}\n{text}\n\n" for name, text in spec.screens), encoding="utf-8")
    (ws_dir / "index.html").write_text(page(spec), encoding="utf-8")
    (ws_dir / "css" / "styles.css").write_text(styles(spec), encoding="utf-8")
    (ws_dir / "js" / "ui.js").write_text(load_prompt("panel_ui.js.txt") + "\n", encoding="utf-8")
    for index in range(len(spec.screens)):
        (ws_dir / "js" / f"screen{index}.js").write_text("", encoding="utf-8")
    (ws_dir / "js" / "data.js").write_text("App.data = {};\n", encoding="utf-8")
    asset_vault.localize(ws_dir)
    return ws_dir, meta


async def _build_screen(spec: Spec, ws_dir: Path, index: int, writers: tuple[Any, Any]) -> list[str]:
    """One screen of a first build; what the user must be told about it."""
    name, text = spec.screens[index]
    if said := await asyncio.to_thread(panel_shop.built, ws_dir, spec.screens, index) or await asyncio.to_thread(panel_templates.filtered, ws_dir, index, name):
        return [f"Not: {said}"]
    if left := await _write_screen(spec, ws_dir, index, *writers):
        return [f"Teslim durumu: \"{name}\" ekranında giderilemeyen sorun: {'; '.join(left)[:300]}"]
    doubt = panel_templates.unchecked(name, text)
    return [doubt] if doubt else []


async def stream_generate(prompt: str, model: str) -> AsyncIterator[dict[str, Any]]:
    import workspace_builder as wb

    spec = parse(prompt)
    if spec is None:
        return
    ws_dir, meta = _workspace(spec, model)
    files = [{"path": p, "purpose": d} for p, d in (("index.html", "kabuk"), ("css/styles.css", "tema"), ("js/ui.js", "araçlar"), ("js/data.js", "örnek veri"),
                                                       *((f"js/screen{i}.js", name) for i, (name, _) in enumerate(spec.screens)))]
    yield {"type": "plan", "workspace": meta, "files": files}
    system = load_prompt("panel_system.txt")
    if spec.deadline:
        minutes = panel_plan.budget_seconds(spec.request) // 60
        yield {"type": "status", "message": f"Süre sınırı: {minutes} dakika. Bütün sayfalar yazılacak; düzeltmeye yalnız zaman kaldıkça devam edilecek."}

    async def generate(ask: str) -> str:
        return await wb._ollama_generate(model, system, ask, num_predict=6000, temperature=0.2)

    async def repair(ask: str) -> str:
        return await wb._ollama_generate(await wb.pick_coder_model(REPAIR_MODEL), system, ask, num_predict=6000, temperature=0.3)

    async def records(ask: str) -> str:
        return await wb._ollama_generate(model, load_prompt("panel_data_system.txt"), ask, num_predict=5000, temperature=0.3)

    yield {"type": "status", "message": f"Örnek veri yazılıyor ({model}); {len(spec.screens)} sayfalık uygulama yaklaşık {1 + 2 * len(spec.screens)} dakika sürer..."}
    await _write_data(ws_dir, spec, records)
    asked = _screen_names(spec.request)
    warnings: list[str] = [f"Eksik: en fazla {MAX_SCREENS} sayfa kuruyorum; şunlar kurulmadı: {', '.join(asked[MAX_SCREENS:])}."] if len(asked) > MAX_SCREENS else []
    for index, (name, _text) in enumerate(spec.screens):
        yield {"type": "status", "message": f"Ekran {index + 1}/{len(spec.screens)} yazılıyor ve tarayıcıda deneniyor: {name} (en çok yaklaşık {2 * (len(spec.screens) - index)} dk kaldı)"}
        warnings += await _build_screen(spec, ws_dir, index, (generate, repair))
    if spec.deadline and warnings:
        warnings.append("Süre sınırı nedeniyle düzeltme turları kısaltıldı; eksikleri 'devam et' ya da sayfayı adıyla yazarak düzelttirebilirsin.")
    wb.create_snapshot(ws_dir, "İlk oluşturma")
    meta["versions"] = wb.list_snapshots(ws_dir)
    meta["updated_at"] = datetime.now(UTC).isoformat()
    wb.save_workspace_meta(ws_dir, meta)
    done = {"type": "done", "workspace": meta, "tree": wb.build_file_tree(ws_dir), "warnings": warnings}
    try:
        done = await done_gate.apply(ws_dir, done)
    except (OSError, RuntimeError, ValueError) as exc:
        _log.warning("teslim kapısı çalışmadı: %s", exc)
    yield done
