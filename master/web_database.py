""""Veritabanı ekle" for a project that already exists.

A multi-screen web app gets a small server that stores its data in SQLite; a backend service already has storage and
gets the schema files of the databases the request names.
"""

from __future__ import annotations

from pathlib import Path

import service_builder
import service_database
import service_kit
from prompt_loader import load_prompt

_SCRIPT = '<script src="js/sync.js"></script>\n'


def _service_answer(ws_dir: Path, meta: dict, prompt: str) -> str:
    service = meta["service"]
    resources = (ws_dir / "resources.json").read_text(encoding="utf-8") if (ws_dir / "resources.json").is_file() else ""
    dialects = service_builder.dialects_of(prompt) or ["sqlite"]
    written = service_kit.write_database_files(ws_dir, service_kit.tables_of(service["kind"], resources), dialects, service["language"])
    uses = "SQLite (data/app.db)" if service["language"] in ("python", "node") else "data/db.json dosyası"
    lines = [f"Servisin verisi zaten kalıcı: {uses}.", f"Şema dosyaları yazıldı: {', '.join(f'`{w}`' for w in written)}."]
    server = [d for d in dialects if d != "sqlite"]
    if len(server) == 1 and service["language"] == "python":
        service["database"] = server[0]
        lines.append(f"Servis artık {service_database.SERVERS[server[0]].label} kullanacak; `projeyi çalıştır` yazınca veritabanı da açılır.")
    elif server:
        lines.append(f"Dikkat: servis kodu {', '.join(server)} sunucusuna bağlanmıyor; şema ve docker-compose.yml hazır.")
    return "\n".join(lines)


def add(ws_dir: Path, meta: dict, prompt: str) -> str:
    """Add storage to the project and say what was done; meta is updated in place."""
    if meta.get("service"):
        return _service_answer(ws_dir, meta, prompt)
    page, shell = ws_dir / "index.html", ws_dir / "js" / "ui.js"
    if not page.is_file() or not shell.is_file() or "window.App" not in shell.read_text(encoding="utf-8", errors="replace"):
        return ("Bu proje türüne veritabanını otomatik bağlayamıyorum. Çok sayfalı web uygulamalarına ve backend servislerine ekleyebiliyorum; "
                "istersen 'X için veritabanlı bir servis oluştur' yaz.")
    (ws_dir / "server.py").write_text(load_prompt("web_server.py.txt"), encoding="utf-8")
    (ws_dir / "js" / "sync.js").write_text(load_prompt("web_sync.js.txt"), encoding="utf-8")
    text = page.read_text(encoding="utf-8")
    if _SCRIPT not in text:
        page.write_text(text.replace("</body>", f"{_SCRIPT}</body>", 1), encoding="utf-8")
    meta["web_database"] = True
    wanted = [d for d in service_builder.dialects_of(prompt) if d != "sqlite"]
    note = f"\nNot: {', '.join(wanted)} yerine SQLite kullandım; web uygulamalarında şimdilik yalnız SQLite var." if wanted else ""
    return ("Veritabanı eklendi: `server.py` uygulamayı sunuyor ve verileri **SQLite** (`data/app.db`) içinde saklıyor; her kayıt listesi ayrı bir tablo. "
            "`projeyi çalıştır` yaz; önizleme penceresinde veriler yine yalnız tarayıcıda kalır.\nGiriş/yetki yoktur: ağa açarsan bağlanan herkes veriyi değiştirebilir." + note)
