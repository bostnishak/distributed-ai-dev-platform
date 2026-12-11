"""The page the platform writes itself when the agent's page for an entity still fails after its repairs: a form, a list and
edit/delete buttons built from the specification's entity and endpoints. Nothing is made up; it calls the real API."""

from __future__ import annotations

import html
import json
from typing import Any

import api_paths
import project_integrate
import project_integrate as pi
from prompt_loader import load_prompt

_STYLE = ("body{font-family:system-ui,sans-serif;margin:0;background:#f5f6f8;color:#1f2328}nav{background:#24292f;padding:10px 16px;display:flex;gap:14px;flex-wrap:wrap}"
          "nav a{color:#fff;text-decoration:none;font-size:14px}main{max-width:960px;margin:0 auto;padding:16px}section{background:#fff;border-radius:8px;padding:14px;margin-bottom:16px;box-shadow:0 1px 3px #0002}"
          "h2{margin:0 0 10px;font-size:18px}form{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end}label{display:flex;flex-direction:column;font-size:13px;gap:3px}"
          "input,select{padding:6px;border:1px solid #c9ced6;border-radius:6px;font-size:14px}button{padding:7px 12px;border:0;border-radius:6px;background:#0969da;color:#fff;cursor:pointer}"
          "button.sil{background:#cf222e}.tablo{overflow-x:auto;margin-top:12px}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #e3e6ea;padding:6px 8px;text-align:left;font-size:14px}"
          ".msg{margin:8px 0;font-size:13px;color:#cf222e}.bos{color:#6a737d}")

_SCRIPT = load_prompt("crud_page.js.txt")

_INPUT = {"integer": "number", "number": "number", "boolean": "checkbox", "date": "date", "datetime": "datetime-local"}


def _section(spec: dict[str, Any], entity: dict[str, Any]) -> dict[str, Any] | None:
    import project_langs

    plural = project_langs._named_path(spec, str(entity.get("name", ""))) or api_paths.plural(str(entity.get("name", "")))
    endpoints = [e for e in spec.get("api_endpoints", []) if str(e.get("path", "")).startswith(f"/api/{plural}")]
    if not endpoints:
        return None
    names = {api_paths.plural(str(e.get("name", ""))) for e in spec.get("entities", [])}
    fields = []
    for field in entity.get("fields", []):
        name = str(field.get("name", ""))
        if project_integrate.server_set(name):  # id, created_at: the server fills them in
            continue
        ref = f"/api/{api_paths.plural(name[:-3])}" if name.endswith("_id") and api_paths.plural(name[:-3]) in names else ""
        fields.append({"name": name, "input": _INPUT.get(pi.field_kind(str(field.get("type", "string"))), "text"), "required": bool(field.get("required", True)), "ref": ref})
    return {"title": str(entity.get("name", plural)), "list": f"/api/{plural}", "fields": fields,
            "canDelete": any(str(e.get("method", "")).upper() == "DELETE" for e in endpoints)}


def page(spec: dict[str, Any], name: str, entities: list[str], menu: str) -> str:
    """The whole page for the entities it is about (all entities when it names none)."""
    chosen = [e for e in spec.get("entities", []) if not entities or e.get("name") in entities]
    sections = [s for e in chosen if (s := _section(spec, e))]
    config = json.dumps({"sections": sections}, ensure_ascii=False).replace("</", "<\\/")
    return (f'<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(name)}</title>'
            f"<style>{_STYLE}</style></head><body><nav>{menu}</nav><main><div id=\"kok\"></div></main><script>{_SCRIPT.replace('__CONFIG__', config)}</script></body></html>")
