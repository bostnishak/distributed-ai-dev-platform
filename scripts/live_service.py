"""Backend requests built with the local model and judged by the platform's black-box tests.

Usage: python scripts/live_service.py OUT_DIR "request" ["request" ...]
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def build(request: str) -> dict:
    import project_flow
    import workspace_builder as wb

    started, entry = time.time(), {"request": request, "log": []}
    async for event in project_flow.stream_generate(request):
        if event["type"] == "status":
            entry["log"].append(event["message"])
            print("  " + event["message"][:200], flush=True)
        elif event["type"] == "done":
            ws_dir = wb.safe_workspace_dir(event["workspace"]["id"])
            entry.update(folder=str(ws_dir), warnings=event.get("warnings", []), files=sorted(p.name for p in ws_dir.iterdir() if p.is_file()))
    entry["seconds"] = round(time.time() - started)
    return entry


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DB_PATH"] = str(out / "data" / "platform.db")
    os.environ["WORKSPACES_DIR"] = str(out / "data" / "workspaces")
    sys.path.insert(0, str(ROOT / "master"))
    report = out / "services.json"
    done = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else []
    for request in sys.argv[2:]:
        print(f"== {request}", flush=True)
        try:
            entry = asyncio.run(build(request))
        except Exception as exc:  # one failing request must not stop the others; it is reported
            entry = {"request": request, "error": f"{type(exc).__name__}: {exc}"[:500]}
        done.append(entry)
        report.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"== bitti ({entry.get('seconds', 0)} sn) {entry.get('error') or ' | '.join(entry.get('warnings', []))[:300]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
