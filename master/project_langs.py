"""What a project's requirements ask for beyond a Python web app: another language, Ollama, Docker, GitHub.

A backend in another language is written by the coder model and proven in the closed Docker box against the black-box
test made from the specification's entities, as the assistant does for a service; the pages then call the same paths.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ai_team
import api_paths
import service_run

_OLLAMA_RE = re.compile(r"ollama|yerel (?:dil )?model|\bllm\b|yapay zeka (?:ile|kullan)|yapay zekâ (?:ile|kullan)|ai ile|özetle\w* .*model|model(?:e|i) sor", re.IGNORECASE)
_DOCKER_RE = re.compile(r"docker|konteyner|container|compose", re.IGNORECASE)
_GITHUB_RE = re.compile(r"github|\bgit\b|ci/cd|\bci\b|actions", re.IGNORECASE)
_KINDS = {"integer": "integer", "number": "number", "boolean": "boolean"}


def wants(document: str) -> dict[str, Any]:
    """{"language": key or "", "ollama", "docker", "github"} read from the requirements."""
    import service_builder
    import service_database

    named = list(dict.fromkeys(service_run.languages_in(document)))
    key = named[0] if len(named) == 1 else "python"  # "Node.js, Python or Java" is a choice left to us, not a request for Java
    database = next((d for d in service_builder.dialects_of(document) if d in service_database.SERVERS), "")
    return {"language": "" if key == "python" else key, "database": database, "ollama": bool(_OLLAMA_RE.search(document)),
            "docker": bool(_DOCKER_RE.search(document)), "github": bool(_GITHUB_RE.search(document))}


def _named_path(spec: dict[str, Any], entity: str) -> str:
    """The resource name the specification's own endpoints use for an entity (/api/books -> books), so a document written
    in English keeps its paths instead of getting the Turkish plural (booklar)."""
    for endpoint in spec.get("api_endpoints", []):
        found = re.match(r"^/api/([A-Za-z0-9_-]+)", str(endpoint.get("path", "")))
        if found and str(endpoint.get("entity", "")).strip().lower() == entity.strip().lower():
            return found[1]
    return ""


def resources(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The specification's entities as the service contract's resources: ASCII plural names and its four field types."""
    import project_integrate

    found = []
    for entity in spec.get("entities", []):
        fields = {re.sub(r"[^A-Za-z0-9_]", "", api_paths._fold(str(f.get("name", "")))): _KINDS.get(project_integrate.field_kind(str(f.get("type", "string"))), "string")
                  for f in entity.get("fields", [])}
        fields = {k: v for k, v in fields.items() if k and k.lower() != "id"}
        name = _named_path(spec, str(entity.get("name", ""))) or api_paths.plural(str(entity.get("name", "")))
        if name and fields and name not in (r["name"] for r in found):
            found.append({"name": name, "fields": fields})
    return found


def endpoints(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The paths the written service answers, in the specification's form, so pages and checks use them."""
    out = []
    for resource in found:
        base, entity = f"/{resource['name']}", resource["name"]
        out += [{"method": "GET", "path": base, "entity": entity, "description": 'liste; yanıt {"items": [kayıtlar]}'},
                {"method": "POST", "path": base, "entity": entity, "description": "ekle; bütün alanlar zorunlu; yanıt 201 ve id'li kayıt; hatalıysa 400 {\"error\"}"},
                {"method": "GET", "path": f"{base}/{{id}}", "entity": entity, "description": "tek kayıt; yoksa 404"},
                {"method": "PUT", "path": f"{base}/{{id}}", "entity": entity, "description": "güncelle; bütün alanlar gönderilir"},
                {"method": "DELETE", "path": f"{base}/{{id}}", "entity": entity, "description": "sil"}]
    return out


async def write_backend(ws_dir: Path, document: str, spec: dict[str, Any], key: str, said: Callable[[str], None]) -> tuple[str, dict[str, Any]]:
    """(test result, the specification with the service's paths); the service files are in ws_dir."""
    import service_builder
    import service_craft
    import workspace_builder as wb

    found = resources(spec)
    if not found:
        raise ValueError("Şartnamede alanları belli bir varlık yok; servis yazılamadı.")
    language = service_run.LANGUAGES[key]
    contract = service_builder.crud_contract(str(spec.get("project_name") or ws_dir.name)[:50], found)
    service_craft.prepare(ws_dir, key, False)
    (ws_dir / "test_api.py").write_text(contract.test, encoding="utf-8")
    (ws_dir / "resources.json").write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = wb.load_workspace_meta(ws_dir)
    meta.update(service={"language": key, "kind": "crud", "database": ""}, entry_point=language.source, web_database=False, database="")
    wb.save_workspace_meta(ws_dir, meta)
    result = "çalıştırılamadı"
    async for event in service_craft.write(ws_dir, document[:4000], contract, language, await asyncio.to_thread(ai_team.model, "backend")):
        if event["type"] == "status":
            said(f"{service_run.NAMES[key]}: {event['message']}")
        elif event["type"] == "verdict":
            result = event["result"]
    return result, {**spec, "api_endpoints": endpoints(found)}
