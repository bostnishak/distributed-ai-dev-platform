"""A conversation against the running platform: a vague request, then complaints in everyday words.

Usage: python scripts/live_revise.py OUT_DIR
Every turn's answer is written to OUT_DIR/turns.json and every page is photographed to OUT_DIR/shots/<turn>_<page>.png.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

from live_panels import ROOT, port

TURNS = (
    "kuaför için bir site istiyorum",
    "randevu kısmında takvim yok ki, böyle olcaktı",
    "hizmetlerin fiyat listesini koymamışsın, tablo olsun",
    "renkleri beğenmedim koyu olsun mor tonlu",
    "bir de yorumlar sayfası ekle",
    "ana sayfada grafik de olmalıydı yapmamışsın",
)


def say(base: str, text: str, ws_id: str) -> tuple[str, str]:
    history = json.dumps([{"role": "assistant", "content": "Proje hazır.", "workspace": {"id": ws_id}}]) if ws_id else "[]"
    said: list[str] = []
    with httpx.stream("POST", f"{base}/api/assistant/chat/stream", files={"prompt": (None, text), "history": (None, history)}, timeout=1800) as response:
        for line in response.iter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event.get("type") == "workspace":
                    ws_id = event["workspace"]["id"]
                said.append(str(event.get("content") or ""))
    return ws_id, "".join(said)


def photograph(url: str, shots: Path, turn: int) -> dict:
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1366, "height": 800})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        page.goto(url)
        page.wait_for_timeout(1200)
        names = page.locator("nav button").all_inner_texts()
        for number in range(len(names)):
            page.locator("nav button").nth(number).click()
            page.wait_for_timeout(700)
            page.screenshot(path=str(shots / f"{turn}_{number}.png"))
        browser.close()
    return {"pages": names, "errors": errors[:5]}


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    shots = out / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    api, preview = port(), port()
    env = {**os.environ, "DB_PATH": str(out / "data" / "platform.db"), "WORKSPACES_DIR": str(out / "data" / "workspaces"), "PREVIEW_PORT": str(preview), "PYTHONIOENCODING": "utf-8"}
    log = (out / "server.log").open("a", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "master"), "--host", "127.0.0.1", "--port", str(api)], cwd=ROOT / "master", env=env, stdout=log, stderr=log)
    base, ws_id, turns = f"http://127.0.0.1:{api}", "", []
    try:
        for _ in range(120):
            time.sleep(0.5)
            try:
                if httpx.get(f"{base}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                continue
        for number, text in enumerate(TURNS):
            started = time.time()
            ws_id, answer = say(base, text, ws_id)
            seen = photograph(f"http://127.0.0.1:{preview}/preview/{ws_id}/index.html", shots, number) if ws_id else {}
            turns.append({"turn": number, "said": text, "seconds": round(time.time() - started), "answer": answer[-1500:], **seen})
            (out / "turns.json").write_text(json.dumps(turns, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{number} ({turns[-1]['seconds']} sn) {text} -> sayfalar={seen.get('pages')} hatalar={seen.get('errors')}", flush=True)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(server.pid)], capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
