"""The backend the platform writes itself from the specification when the agents' backend is missing or cannot be completed in
time: one table and the list / read / create / update / delete routes for every entity, with references checked. No model is
called, so it is ready at once and does what the specification's paths say."""

from __future__ import annotations

import json
from typing import Any

import api_paths
import project_integrate as pi
from prompt_loader import load_prompt

_TYPES = {"integer": "INTEGER", "number": "REAL", "boolean": "INTEGER", "date": "TEXT", "datetime": "TEXT", "string": "TEXT"}

_TEMPLATE = load_prompt("crud_backend.py.txt")


def source(spec: dict[str, Any]) -> str:
    """The whole backend/main.py for the specification's entities."""
    tables = {api_paths.plural(str(e.get("name", ""))): api_paths.plural(str(e.get("name", ""))) for e in spec.get("entities", [])}
    items = []
    for entity in spec.get("entities", []):
        resource = api_paths.plural(str(entity.get("name", "")))
        fields = []
        for field in entity.get("fields", []):
            name = str(field.get("name", ""))
            if not name or name == "id":
                continue
            kind = pi.field_kind(str(field.get("type", "string")))
            ref = tables.get(api_paths.plural(name[:-3])) if name.endswith("_id") else None
            fields.append({"name": name, "sql": _TYPES.get(kind, "TEXT"), "required": bool(field.get("required", True)), "bool": kind == "boolean", "ref": ref})
        items.append({"resource": resource, "table": resource, "fields": fields})
    return _TEMPLATE.replace("__ENTITIES__", repr(json.dumps(items, ensure_ascii=False)))
