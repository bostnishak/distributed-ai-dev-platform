"""The same record-keeping service written by the model in every supported language and proven in the closed Docker box.

Each language gets one request and the same black-box test (create, list, read, update, delete, wrong input -> 400,
unknown id -> 404, data kept in SQLite). Run: master/venv/Scripts/python eval/language_suite.py [language ...]
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "master"))

import app_craft  # noqa: E402
import service_builder  # noqa: E402
import service_craft  # noqa: E402
import service_run  # noqa: E402

REQUEST = "Bir kitapçı için kitap kayıt servisi: kitap ekle, listele, tek kitap getir, güncelle, sil. Fiyat negatif olamaz."
RESOURCES = [{"name": "kitaplar", "fields": {"baslik": "string", "yazar": "string", "sayfa": "integer", "fiyat": "number"}}]
OUT = ROOT / "eval" / "reports" / "languages.json"
WORK = ROOT / "master" / "data" / "workspaces"


async def one(key: str, model: str) -> dict[str, object]:
    language = service_run.LANGUAGES[key]
    ws_dir = WORK / f"dil-{key}"
    shutil.rmtree(ws_dir, ignore_errors=True)
    ws_dir.mkdir(parents=True)
    contract = service_builder.crud_contract("Kitap Servisi", RESOURCES)
    service_craft.prepare(ws_dir, key, False)
    (ws_dir / "test_api.py").write_text(contract.test, encoding="utf-8")
    (ws_dir / "resources.json").write_text(json.dumps(RESOURCES, ensure_ascii=False), encoding="utf-8")
    began, result, rounds = time.time(), "çalıştırılamadı", 0
    async for event in service_craft.write(ws_dir, f"{REQUEST} {service_run.NAMES[key]} ile yaz.", contract, language, model):
        rounds += event.get("message", "").startswith("Testler geçmedi")
        if event["type"] == "verdict":
            result = event["result"]
    passed, total = (int(x) for x in result.split("/")) if "/" in result else (0, 0)
    return {"language": service_run.NAMES[key], "key": key, "result": result, "passed": bool(total) and passed == total, "repairs": rounds, "seconds": round(time.time() - began)}


async def main(keys: list[str]) -> None:
    model = await app_craft.model_for(None)
    rows = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
    for key in keys:
        rows[key] = await one(key, model)
        print(json.dumps(rows[key], ensure_ascii=False), flush=True)
        OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    done = [r for r in rows.values() if r["passed"]]
    print(f"{len(done)}/{len(rows)} dil bütün testleri geçti; model: {model}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:] or list(service_run.LANGUAGES)))
