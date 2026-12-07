"""What the war room shows beside a run: how a branch differs from where it came from, and what was proved."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ledger
import workspace_builder as wb
from sandbox import runner

_PROOF_WORDS = re.compile(r"mutasyon|z3|biçimsel|iş kuralı|karşı örnek|teslim durumu|özellik testi|veri akışı|sızıntı", re.IGNORECASE)
_MAX_DIFF = 6000


def isolation_tier(ready: Callable[[], tuple[bool, str]] = runner.docker_daemon_ready, platform: str = sys.platform) -> str:
    """Where generated code runs right now: the strongest layer that is actually available."""
    if ready()[0]:
        return "Yalıtım: Docker kutusu (ağsız, yetkisiz kullanıcı)"
    if platform == "win32":
        return "Yalıtım: yalnız Windows süreç sınırı — Docker kapalı, proje kodu çalıştırılmıyor"
    return "Yalıtım yok — Docker kapalı, proje kodu çalıştırılmıyor"


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def proofs(ws_id: str) -> dict[str, Any]:
    """Delivery stages, the lines about formal, mutation and property checks, and the verified/open ledger."""
    ws_dir = wb.safe_workspace_dir(ws_id)
    record = _json(ws_dir / ".ai-os" / "proof.json")
    warnings = [str(w) for w in _json(ws_dir / ".provenance.json").get("warnings", [])]
    known = ledger.read(ws_dir)
    return {"stages": record.get("proofs", {}), "evidence": [w for w in warnings if _PROOF_WORDS.search(w)][:12],
            "verified": known.get("verified", [])[:20], "open": known.get("open", [])[:20]}
