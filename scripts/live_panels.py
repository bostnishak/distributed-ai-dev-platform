"""Live code-generation exam: real builds of multi-page panels, then every menu page is clicked in a real browser.

Usage: master/venv/Scripts/python.exe scripts/live_panels.py OUT_DIR [key ...]   (needs Ollama and Chrome)
       add --check-only to re-examine the workspaces already built in OUT_DIR.
Writes OUT_DIR/results.json and one screenshot per page.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
_SET = json.loads((ROOT / "eval" / "datasets" / "panel_prompts.json").read_text(encoding="utf-8"))

_PROBE = r"""() => {
  const seen = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' };
  const drawn = c => { try { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 40) if (d[i]) return true; } catch (e) {} return false };
  const canvases = [...document.querySelectorAll('canvas')].filter(seen);
  return {
    text: document.body.innerText.replace(/\s+/g, ' ').trim(),
    canvases: canvases.length, blank: canvases.filter(c => !drawn(c)).length,
    rows: [...document.querySelectorAll('tbody tr')].filter(seen).length,
    controls: [...document.querySelectorAll('input,select,textarea,button')].filter(seen).length,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
  };
}"""

_MENU = "nav a, nav button, nav li, aside a, aside button, aside li, [data-page], [data-target], .sidebar a, .sidebar button, .sidebar li"


def port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def build(base: str, prompt: str) -> tuple[str, str]:
    """(workspace id, the closing text of the stream)."""
    ws_id, said = "", []
    with httpx.stream("POST", f"{base}/api/assistant/chat/stream", files={"prompt": (None, prompt)}, timeout=1800) as response:
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            if event.get("type") == "workspace":
                ws_id = event["workspace"]["id"]
            said.append(str(event.get("content") or ""))
    return ws_id, "".join(said)[-1500:]


def prompt_for(spec: dict) -> str:
    colors = ", ".join(spec["colors"])
    parts = [f"{spec['title']} adlı bir web uygulaması oluştur.", "", _SET["common"], f"Renk paleti: {colors}.", "Grafik gerekiyorsa Chart.js kullan.",
             f"Ekranlar: {', '.join(spec['pages'])}.", "", spec["body"]]
    return chr(10).join(parts)


_FILL = """() => { for (const e of document.querySelectorAll('input,textarea,select')) { if (!e.offsetParent || e.disabled) continue;
  if (e.tagName === 'SELECT') { if (e.options.length > 1) e.selectedIndex = 1 }
  else if (e.type === 'number') e.value = '5'; else if (e.type === 'date') e.value = '2026-12-01'; else if (e.type === 'time') e.value = '10:30';
  else if (!['checkbox','radio','range','file','button','submit'].includes(e.type)) e.value = 'Deneme';
  e.dispatchEvent(new Event('input', {bubbles: true})) } }"""


def dead_buttons(page, dialogs: list) -> list[str]:
    """Visible buttons that change nothing at all when pressed (no DOM change, storage, dialog or download)."""
    dead = []
    for index in range(min(page.locator("button:visible").count(), 12)):
        button = page.locator("button:visible").nth(index)
        try:
            if button.evaluate("b => !!b.closest('nav') || b.disabled || b.classList.contains('active') || b.classList.contains('selected')"):
                continue
            label = (button.inner_text() or button.get_attribute("aria-label") or button.get_attribute("id") or "?").strip()[:30]
            page.evaluate(_FILL)
            page.evaluate("() => { window.__n = 0; window.__o = new MutationObserver(l => window.__n += l.length); window.__o.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true}); window.__s = JSON.stringify(localStorage) }")
            page.wait_for_timeout(700)
            idle = page.evaluate("() => { const n = window.__n; window.__n = 0; return n }")  # screens that tick by themselves
            before = len(dialogs)
            button.click(timeout=1500)
            page.wait_for_timeout(700)
            changed = page.evaluate("() => { window.__o.disconnect(); return [window.__n, JSON.stringify(localStorage) !== window.__s] }")
            if changed[0] <= idle * 1.2 and not changed[1] and len(dialogs) == before:
                dead.append(label)
            page.keyboard.press("Escape")
        except Exception:  # noqa: BLE001  # the button left the screen after an earlier press
            continue
    return dead


def examine(browser, url: str, shots: Path, key: str) -> dict:
    page = browser.new_page(viewport={"width": 1366, "height": 800})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
    page.on("requestfailed", lambda r: errors.append(f"istek başarısız: {r.url[-80:]}"))
    dialogs: list[str] = []

    def answer(dialog) -> None:
        dialogs.append(dialog.type)
        dialog.accept("Deneme" if dialog.type == "prompt" else None)

    page.on("dialog", answer)
    page.on("download", lambda d: dialogs.append("download"))
    page.goto(url)
    page.wait_for_timeout(1500)
    names: list[str] = []
    for text in page.eval_on_selector_all(_MENU, "ns => ns.filter(n => n.offsetParent).map(n => n.innerText.trim())"):
        if text and "\n" not in text and len(text) < 40 and text not in names:
            names.append(text)
    pages, previous = [], ""
    for number, name in enumerate(names[:6] or ["(menü yok)"]):
        if names:
            try:
                page.locator(_MENU).filter(has_text=re.compile(rf"^\s*{re.escape(name)}\s*$")).first.click(timeout=3000)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"tıklanamadı {name}: {type(exc).__name__}")
            page.wait_for_timeout(900)
        seen = page.evaluate(_PROBE)
        page.screenshot(path=str(shots / f"{key}_{number}.png"))
        pages.append({"name": name, "changed": seen["text"] != previous, "chars": len(seen["text"]), **{k: seen[k] for k in ("canvases", "blank", "rows", "controls", "overflow")}})
        previous = seen["text"]
        pages[-1]["dead"] = dead_buttons(page, dialogs)
    page.set_viewport_size({"width": 390, "height": 800})
    page.wait_for_timeout(500)
    narrow = page.evaluate(_PROBE)["overflow"]
    page.close()
    return {"menu": names, "pages": pages, "errors": list(dict.fromkeys(errors))[:8], "narrow_overflow": narrow}


def problems(result: dict) -> list[str]:
    found = list(result["errors"])
    dead = {p["name"]: p["dead"][:6] for p in result["pages"] if p.get("dead")}
    if dead:
        found.append(f"tepkisiz düğme: {dead}")
    if len(result["menu"]) < 4:
        found.append(f"menüde {len(result['menu'])} sayfa: {result['menu']}")
    stuck = [p["name"] for p in result["pages"][1:] if not p["changed"]]
    if stuck:
        found.append(f"tıklayınca değişmeyen: {stuck}")
    if any(p["blank"] for p in result["pages"]):
        found.append("boş grafik var")
    if result.get("chart") and not any(p["canvases"] for p in result["pages"]):
        found.append("hiç grafik yok")
    if result.get("table") and not any(p["rows"] for p in result["pages"]):
        found.append("hiç dolu tablo satırı yok")
    if any(p["overflow"] > 8 for p in result["pages"]) or result["narrow_overflow"] > 8:
        found.append(f"yatay taşma (dar ekran {result['narrow_overflow']} px)")
    if result.get("colors_missing"):
        found.append(f"kullanılmayan renk: {result['colors_missing']}")
    return found


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    check_only = "--check-only" in sys.argv
    wanted = [a for a in sys.argv[2:] if not a.startswith("--")]
    shots = out / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    report = out / "results.json"
    results = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
    api, preview = port(), port()
    env = {**os.environ, "DB_PATH": str(out / "data" / "platform.db"), "WORKSPACES_DIR": str(out / "data" / "workspaces"), "PREVIEW_PORT": str(preview), "PYTHONIOENCODING": "utf-8"}
    log = (out / "server.log").open("a", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "master"), "--host", "127.0.0.1", "--port", str(api)], cwd=ROOT / "master", env=env, stdout=log, stderr=log)
    base = f"http://127.0.0.1:{api}"
    try:
        for _ in range(120):
            time.sleep(0.5)
            try:
                if httpx.get(f"{base}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                continue
        wish = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--istek=")), "")
        projects = [{"key": wanted[0] if wanted else "istek", "wish": wish, "chart": False, "table": False, "colors": []}] if wish else _SET["projects"]
        for spec in projects:
            key = spec["key"]
            if wanted and key not in wanted:
                continue
            entry = results.get(key, {})
            started = time.time()
            try:
                if not check_only:
                    entry = {}
                    entry["ws"], entry["said"] = build(base, spec.get("wish") or prompt_for(spec))
                    entry["seconds"] = round(time.time() - started)
                entry["chart"], entry["table"] = spec["chart"], spec["table"]
                folder = out / "data" / "workspaces" / entry["ws"]
                with sync_playwright() as driver:
                    browser = driver.chromium.launch(channel="chrome")
                    entry.update(examine(browser, f"http://127.0.0.1:{preview}/preview/{entry['ws']}/index.html", shots, key))
                    browser.close()
                sources = " ".join(p.read_text(encoding="utf-8", errors="replace").lower() for p in folder.rglob("*") if p.suffix in (".css", ".js", ".html") and "vendor" not in p.parts)
                entry["colors_missing"] = [c for c in spec["colors"] if c.lower() not in sources]
                entry["problems"] = problems(entry)
            except Exception as exc:  # noqa: BLE001
                entry["problems"] = [f"{type(exc).__name__}: {exc}"[:300]]
            results[key] = entry
            report.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{key} ({entry.get('seconds', 0)} sn): {'TEMİZ' if not entry['problems'] else ' | '.join(entry['problems'])[:400]}", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(server.pid)], capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
