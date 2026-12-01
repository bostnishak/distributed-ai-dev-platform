"""How well does the local model build small games, apps and animations? Runs the platform's own path and records the result.

    python scripts/craft_bench.py <out folder> [model] [case ids...]
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "master"))

import app_craft
import workspace_builder as wb

CASES = {
    "tetris": "tarayıcıda oynanan bir tetris oyunu yap",
    "yilan": "bir yılan oyunu oluştur, yem yedikçe büyüsün, kendi kuyruğuna ya da duvara çarparsa ölsün ve yeniden başlayabilsin",
    "hesap": "bir hesap makinesi uygulaması yap",
    "giris": "web sitem için animasyonlu bir giriş ekranı yap",
    "uc_boyut": "3 boyutlu dönen bir güneş sistemi animasyonu yap",
    "kosu": "temple run gibi üstten ve alttan engelleri olan, koşan bir adamın parkur oyununu yap",
    "seker": "candy crush gibi 3 bölümlü basit bir şeker patlatma oyunu yap",
    "satranc": "arkadaşımla ya da yapay zekaya karşı oynayabileceğim bir satranç oyunu yap",
    "uc_oyun": "3 boyutlu, topu engellerden kaçırdığım bir oyun yap",
}


async def main(out: Path, model: str, names: list[str]) -> None:
    for name in names:
        began = time.time()
        row = {"case": name, "model": model, "ask": CASES[name]}
        try:
            async for event in app_craft.stream_generate(CASES[name], model):
                if event["type"] == "status":
                    print(f"  [{name}] {event['message'][:220]}", flush=True)
                elif event["type"] == "done":
                    row |= {"workspace": event["workspace"]["id"], "verdict": event["warnings"][0], "note": event["warnings"][1],
                            "folder": str(wb.safe_workspace_dir(event["workspace"]["id"]))}
        except Exception as exc:  # one failed case must not end the measurement
            row["verdict"] = f"HATA: {type(exc).__name__}: {exc}"
        row["seconds"] = round(time.time() - began)
        with (out / "results.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{name} {row['seconds']}s {row['verdict'][:200]}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    asyncio.run(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "qwen3.5:9b", sys.argv[3:] or list(CASES)))
