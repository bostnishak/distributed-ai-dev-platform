"""A management screen for a service, and its look. The screen's code is fixed and works through the real API; the
model only chooses colours, layout and shapes, so a design change cannot break what the buttons do.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

import json_repair
import panel_revise
from prompt_loader import load_prompt

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DEFAULT = {"bg": "#f4f6fb", "card": "#ffffff", "text": "#1f2937", "main": "#2563eb", "accent": "#16a34a", "layout": "ust", "radius": 10, "font": "sans", "density": "ferah"}
_FONTS = {"sans": "system-ui, 'Segoe UI', sans-serif", "serif": "Georgia, 'Times New Roman', serif", "mono": "ui-monospace, Consolas, monospace"}


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _picked(data: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """The model's choices that are valid, on top of the current look."""
    theme = dict(current)
    theme.update({key: data[key].lower() for key in ("bg", "card", "text", "main", "accent") if _HEX_RE.match(str(data.get(key) or ""))})
    allowed = {"layout": ("ust", "yan"), "font": tuple(_FONTS), "density": ("sik", "ferah")}
    theme.update({key: data[key] for key, values in allowed.items() if data.get(key) in values})
    if isinstance(data.get("radius"), int):
        theme["radius"] = max(0, min(24, data["radius"]))
    return theme


def _readable(theme: dict[str, Any]) -> dict[str, Any]:
    if min(contrast(theme["text"], theme["card"]), contrast(theme["text"], theme["bg"])) < 4.5:
        theme["text"] = "#111827" if _luminance(theme["card"]) > 0.35 else "#f9fafb"
        if contrast(theme["text"], theme["bg"]) < 4.5:
            theme["bg"] = "#ffffff" if theme["text"] == "#111827" else "#0f172a"
    return theme


def theme_from(data: dict[str, Any], current: dict[str, Any], request: str) -> dict[str, Any]:
    """A readable theme: the model's choice, overridden by colours the user named, repaired where text would not read."""
    theme = _picked(data, current)
    if named := panel_revise.new_palette(request, (theme["bg"], theme["card"], theme["main"], theme["accent"], theme["text"])):
        theme.update(bg=named[0], card=named[1], main=named[2], accent=named[3], text=named[4])
    low = request.lower()
    if re.search(r"sol(?:da|a|dan)?\s+menü|menü\s+sol|yan menü", low):
        theme["layout"] = "yan"
    elif re.search(r"üst(?:te|e)?\s+menü|menü\s+üst", low):
        theme["layout"] = "ust"
    return _readable(theme)


def styles(theme: dict[str, Any]) -> str:
    on_main = "#ffffff" if contrast("#ffffff", theme["main"]) >= contrast("#111827", theme["main"]) else "#111827"
    pad = 8 if theme["density"] == "sik" else 14
    layout = ("header { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; } main { max-width: 1000px; margin: 0 auto; }"
              if theme["layout"] == "ust" else
              ".shell { display: grid; grid-template-columns: 210px 1fr; min-height: 100vh; } header { display: flex; flex-direction: column; gap: 14px; } #menu { flex-direction: column; } "
              "@media (max-width: 720px) { .shell { grid-template-columns: 1fr; } #menu { flex-direction: row; } }")
    return f""":root {{ --bg: {theme['bg']}; --card: {theme['card']}; --text: {theme['text']}; --main: {theme['main']}; --accent: {theme['accent']}; --radius: {theme['radius']}px; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--text); font-family: {_FONTS[theme['font']]}; }}
header {{ background: var(--card); padding: {pad}px 18px; border-bottom: 3px solid var(--main); }}
h1 {{ margin: 0; font-size: 1.25rem; }}
{layout}
main {{ padding: {pad + 4}px; }}
#menu {{ display: flex; flex-wrap: wrap; gap: 8px; }}
button {{ border: 0; border-radius: var(--radius); background: var(--main); color: {on_main}; padding: {pad - 4}px 14px; cursor: pointer; font: inherit; }}
button.ghost, #menu button {{ background: transparent; color: var(--text); border: 1px solid var(--main); margin-right: 4px; }}
#menu button.active {{ background: var(--main); color: {on_main}; }}
.entry {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; background: var(--card); padding: {pad}px; border-radius: var(--radius); margin-bottom: {pad}px; align-items: end; }}
label {{ display: grid; gap: 4px; font-size: .85rem; }}
input {{ padding: 8px; border-radius: var(--radius); border: 1px solid color-mix(in srgb, var(--text) 25%, transparent); background: var(--card); color: var(--text); font: inherit; }}
input[type=checkbox] {{ width: 20px; height: 20px; }}
input[type=search] {{ width: 100%; margin-bottom: 10px; }}
.scroll {{ overflow-x: auto; background: var(--card); border-radius: var(--radius); }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ text-align: left; padding: {pad - 4}px 10px; border-bottom: 1px solid color-mix(in srgb, var(--text) 12%, transparent); }}
th {{ border-bottom: 2px solid var(--accent); }}
.row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
#status {{ min-height: 1.2em; color: var(--accent); }}
#status.bad {{ color: #dc2626; }}
dl {{ display: grid; grid-template-columns: auto 1fr; gap: 4px 16px; }}
"""


def page(title: str) -> str:
    return (f'<!doctype html>\n<html lang="tr">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{html.escape(title)}</title>\n'
            '<link rel="icon" href="data:,">\n<link rel="stylesheet" href="ui/styles.css">\n</head>\n<body>\n<div class="shell">\n'
            f'<header><h1>{html.escape(title)}</h1><nav id="menu"></nav>\n<form id="login" hidden><input name="username" placeholder="Kullanıcı adı" required> <input name="password" type="password" placeholder="Parola (en az 8)" required> '
            '<button value="login">Giriş</button> <button value="register" class="ghost">Kayıt ol</button></form></header>\n'
            '<main><p id="status" role="status"></p><div id="content"></div></main>\n</div>\n<script src="ui/app.js"></script>\n</body>\n</html>\n')


def has_ui(ws_dir: Path) -> bool:
    return (ws_dir / "ui" / "index.html").is_file()


def current_theme(ws_dir: Path) -> dict[str, Any]:
    stored = ws_dir / "ui" / "theme.json"
    return json.loads(stored.read_text(encoding="utf-8")) if stored.is_file() else dict(_DEFAULT)


def write(ws_dir: Path, title: str, theme: dict[str, Any]) -> None:
    folder = ws_dir / "ui"
    folder.mkdir(exist_ok=True)
    payments = not (ws_dir / "resources.json").is_file()  # the payment contract has no resource list; it has its own desk
    resources = "[]" if payments else (ws_dir / "resources.json").read_text(encoding="utf-8")
    sign_in = any("auth_users" in p.read_text(encoding="utf-8") for p in ws_dir.glob("auth.*"))
    (folder / "index.html").write_text(page(title), encoding="utf-8")
    (folder / "app.js").write_text(load_prompt("svc_ui_pay.js.txt" if payments else "svc_ui_app.js.txt"), encoding="utf-8")
    (folder / "resources.json").write_text(resources, encoding="utf-8")
    (folder / "settings.json").write_text(json.dumps({"sign_in": sign_in}), encoding="utf-8")
    if not (folder / "actions.json").is_file():
        (folder / "actions.json").write_text("[]", encoding="utf-8")
    (folder / "theme.json").write_text(json.dumps(theme, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "styles.css").write_text(styles(theme), encoding="utf-8")


async def design(ws_dir: Path, title: str, request: str, ask_model: Any) -> str:
    """Add the screen, or change its look as asked; the reply for the chat."""
    fresh = not has_ui(ws_dir)
    before = current_theme(ws_dir)
    ask = f"Ürün: {title}\nMevcut görünüm: {json.dumps(before)}\nKullanıcının söylediği: {request}"
    data = json_repair.loads_top(await ask_model(load_prompt("svc_theme.txt"), ask)) or {}
    theme = theme_from(data, before, request)
    if not fresh and theme == before:  # the model offered nothing new: change the layout so the answer is visibly different
        theme = theme_from({"layout": "yan" if before["layout"] == "ust" else "ust", "radius": 18 if before["radius"] < 12 else 4}, before, request)
    write(ws_dir, title, theme)
    changed = [name for key, name in (("main", "ana renk"), ("bg", "zemin"), ("text", "yazı rengi"), ("layout", "yerleşim"), ("font", "yazı tipi"), ("radius", "köşeler"), ("density", "sıklık")) if theme[key] != before[key]]
    look = f"ana renk {theme['main']}, zemin {theme['bg']}, menü {'solda' if theme['layout'] == 'yan' else 'üstte'}, yazı tipi {theme['font']}"
    if fresh:
        does = "her kayıt türü için liste, arama, ekleme, düzenleme, silme" if (ws_dir / "resources.json").is_file() else "ödeme alma, tahsil etme, kısmi iade ve ödeme listesi (test modu)"
        return f"**Yönetim ekranı eklendi** (`ui/`): {does}. Görünüm: {look}.\n`projeyi çalıştır` yazınca adresin kendisinde açılır."
    return f"**Tasarım değiştirildi** ({', '.join(changed) or 'değişiklik yok'}). Yeni görünüm: {look}.\nÇalışıyorsa `projeyi çalıştır` ile yeniden aç."
