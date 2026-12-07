"""Terminalden canlı izleme: bir proje üretilirken hangi üyenin ajanı hangi adımı yapıyor, adım adım.

Kullanım:
    python scripts/izle.py                 # en son proje
    python scripts/izle.py 62              # 62 numaralı proje
    python scripts/izle.py bekle           # yeni bir proje başlayana kadar bekler, sonra onu izler
    python scripts/izle.py 62 --adres http://100.64.0.1:8000   # Tailscale adresindeki master

Proje bitince (ya da Ctrl+C ile) durur. Yalnızca okur; hiçbir şeyi değiştirmez.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from typing import Any

import httpx

_DONE = {"done", "tamamlandı", "completed"}
_BAD = {"failed", "error", "hata"}
_POLL_S = 2.0


def stamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def say(line: str) -> None:
    sys.stdout.write(f"[{stamp()}] {line}\n")
    sys.stdout.flush()


def get(client: httpx.Client, path: str) -> Any:
    try:
        reply = client.get(path)
        return reply.json() if reply.status_code < 300 else None
    except (httpx.HTTPError, ValueError):
        return None


def members(client: httpx.Client) -> dict[str, dict[str, Any]]:
    """agent id -> {name, model, online}."""
    rows = get(client, "/api/agents") or []
    rows = rows if isinstance(rows, list) else rows.get("agents", [])
    return {a["agent_id"]: {"name": a.get("member_name") or a["agent_id"], "model": a.get("model", ""), "online": bool(a.get("online"))} for a in rows}


def who(agent_id: str | None, known: dict[str, dict[str, Any]]) -> str:
    if not agent_id:
        return "henüz kimseye atanmadı"
    found = known.get(agent_id)
    return f"{found['name']} ({agent_id}, {found['model']})" if found else agent_id


def by_model(model: str, known: dict[str, dict[str, Any]]) -> str:
    """The member whose agent runs this model (a role of the team is played by the model of a member)."""
    for agent_id, found in known.items():
        if found["model"] == model:
            return f"{found['name']} ({agent_id})"
    return "master sunucusu"


def pick_project(client: httpx.Client, wanted: str) -> int:
    if wanted.isdigit():
        return int(wanted)
    start = {p["id"] for p in _projects(client)}
    if wanted == "bekle":
        say("Yeni proje bekleniyor (arayüzden gönderilmesini bekliyorum)...")
        while True:
            fresh = [p for p in _projects(client) if p["id"] not in start]
            if fresh:
                return max(p["id"] for p in fresh)
            time.sleep(_POLL_S)
    rows = _projects(client)
    if not rows:
        raise SystemExit("Hiç proje yok.")
    return max(p["id"] for p in rows)


def _projects(client: httpx.Client) -> list[dict[str, Any]]:
    rows = get(client, "/api/projects") or []
    return rows if isinstance(rows, list) else rows.get("projects", [])


def watch(client: httpx.Client, project: int) -> None:
    seen_tasks: dict[str, tuple[str, str]] = {}
    online: dict[str, bool] = {}
    status = stage = ""
    announced = False
    told_team = False
    say(f"Proje {project} izleniyor. Çıkmak için Ctrl+C.")
    while True:
        known = members(client)
        for agent_id, found in known.items():
            if online.get(agent_id) != found["online"]:
                if agent_id in online or found["online"]:
                    say(f"AJAN {'bağlandı' if found['online'] else 'koptu'}: {found['name']} ({agent_id}, {found['model']})")
                online[agent_id] = found["online"]
        row = get(client, f"/api/projects/{project}")
        if row is None:
            time.sleep(_POLL_S)
            continue
        if not announced:
            say(f"Proje: {row.get('name')} | belge: {row.get('source_filename') or 'yapıştırılan metin'}")
            say("Çevrimiçi ajanlar: " + (", ".join(f"{f['name']} ({a}, {f['model']})" for a, f in known.items() if f["online"]) or "yok (yedek ajanlar devreye girer)"))
            announced = True
        if row.get("status") != status:
            status = row.get("status", "")
            if status == "analyzing":
                say("ANALİZ başladı: gereksinim analisti, veritabanı mimarı ve denetçi sırayla çalışıyor.")
            elif status == "decomposed":
                spec = row.get("spec") or {}
                team = str(row.get("analysis_model") or "").split(" + ")
                for part in team:
                    say(f"  analiz ekibi: {part}")
                say(f"ANALİZ bitti ({row.get('analysis_seconds')} sn): {len(spec.get('entities', []))} varlık, {len(spec.get('api_endpoints', []))} API ucu, {len(spec.get('pages', []))} sayfa.")
            else:
                say(f"Proje durumu: {status}")
        for task in row.get("tasks") or []:
            state = (str(task.get("status")), str(task.get("assigned_to") or ""))
            if seen_tasks.get(task["key"]) == state:
                continue
            before = seen_tasks.get(task["key"])
            seen_tasks[task["key"]] = state
            head = f"GÖREV {task['key']} [{task.get('type')}] {task.get('title', '')[:60]}"
            if state[0] in _DONE:
                took = f", {task['perf_ms'] / 1000:.0f} sn" if task.get("perf_ms") else ""
                say(f"{head}\n           ✓ bitti: {who(task.get('performed_by') or state[1], known)}{took}")
            elif state[0] in _BAD:
                say(f"{head}\n           ✗ hata: {who(state[1], known)}")
            elif state[1] and (before is None or before[1] != state[1]):
                say(f"{head}\n           → {who(state[1], known)} çalışıyor")
            elif before is None:
                say(f"{head}\n           · sırada")
        web = get(client, f"/api/projects/{project}/web")
        if web and web.get("stage"):
            if not told_team and web.get("team"):
                for role in web["team"]:
                    say(f"EKİP ROLÜ: {role.get('title')}: {role.get('model')} ← {by_model(role.get('model', ''), known)}")
                told_team = True
            if web["stage"] != stage:
                stage = web["stage"]
                say(f"WEBDE AÇ: {stage}")
            if web.get("done"):
                say("Webde aç bitti." + (f" HATA: {web['error']}" if web.get("error") else ""))
                for note in web.get("notes", []):
                    say(f"  not: {note[:200]}")
                if web.get("url"):
                    say(f"Uygulama adresi: {web['url']}")
                return
        time.sleep(_POLL_S)


def main() -> int:
    parser = argparse.ArgumentParser(description="Projeyi üreten ajanları terminalden canlı izle")
    parser.add_argument("proje", nargs="?", default="son", help="proje numarası, 'son' ya da 'bekle'")
    parser.add_argument("--adres", default="http://127.0.0.1:8000", help="master adresi (Tailscale adresi olabilir)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with httpx.Client(base_url=args.adres, timeout=15) as client:
        try:
            watch(client, pick_project(client, args.proje))
        except KeyboardInterrupt:
            say("İzleme durduruldu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
