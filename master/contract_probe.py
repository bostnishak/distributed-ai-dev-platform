"""The API contract a requirements document writes out (status codes, response keys, error messages) read into checks.

The platform's own probe (project_integrate.called) only asks "does the endpoint answer, and take the fields". A document
that spells out `201: {"id", "name"}` and `400 {"error": "Project name cannot be empty."}` is a stricter contract: this
module parses it and probes the running app against it. A difference becomes a fault line the integration agent reads
and fixes; nothing here writes code for the app."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

_HEAD = re.compile(r"^#{2,6}\s.*?\b(GET|POST|PUT|PATCH|DELETE)\s+(/api/[^\s`]+)", re.MULTILINE)
_OK = re.compile(r"\b(200|201)\s*:?\s*(\{.*)")
_ERR = re.compile(r'^[\s\-*]*(\d{3})\s+\{"error":\s*"([^"]+)"\}', re.MULTILINE)
_BODY = re.compile(r"^\s*Body:\s*(\{.*\})\s*$", re.MULTILINE)
_MISSING_ID = 999999


def _top_keys(text: str) -> list[str]:
    """The names at the top level of a `{"id", "name": x, "items": [{...}]}` sketch (both `"k"` and `"k": v` forms)."""
    keys, depth, i = [], 0, 0
    while i < len(text):
        ch = text[i]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth <= 0:
                break
        elif ch == '"' and depth == 1:
            end = text.find('"', i + 1)
            if end < 0:
                break
            keys.append(text[i + 1:end])
            i = end
        i += 1
    return keys


def parse(document: str) -> list[dict[str, Any]]:
    """One entry per endpoint section: method, path, success status and keys, example body, and the error messages."""
    heads = list(_HEAD.finditer(document or ""))
    found = []
    for n, head in enumerate(heads):
        block = document[head.end(): heads[n + 1].start() if n + 1 < len(heads) else len(document)]
        block = re.split(r"^#{1,2}\s", block, maxsplit=1, flags=re.MULTILINE)[0]
        ok = _OK.search(block)
        body = None
        if m := _BODY.search(block):
            try:
                body = json.loads(m[1])
            except ValueError:
                body = None
        found.append({"method": head[1].upper(), "path": head[2].split("?")[0].rstrip("/.,;:"), "status": int(ok[1]) if ok else 0,
                      "keys": _top_keys(ok[2]) if ok else [], "body": body, "errors": [(int(s), msg) for s, msg in _ERR.findall(block)]})
    return [e for e in found if e["status"] or e["errors"]]


def _field(message: str, body: dict[str, Any]) -> str:
    """The body field a message is about ("Event date must be..." -> event_date or date; "A valid email..." -> attendee_email)."""
    low = message.lower()
    for name in body:
        if name.replace("_", " ").lower() in low:
            return name
    for name in body:
        words = [w for w in name.lower().split("_") if len(w) > 3 or w in ("name", "date", "seats")]
        if words and words[-1] in low:
            return name
    return ""


def _bad_value(message: str) -> Any:
    low = message.lower()
    if m := re.search(r"(\d+) characters or fewer", low):
        return "x" * (int(m[1]) + 1)
    if "empty" in low or ("required" in low and "valid" not in low):
        return "  "
    if m := re.search(r"between (\d+) and (\d+)", low):
        return int(m[2]) + 1
    return "zzz-invalid"


def _fresh(body: dict[str, Any], field: str, n: int) -> dict[str, Any]:
    """A copy of an example body whose unique-looking field differs, so a second record is not refused as a duplicate."""
    out = dict(body)
    value = out.get(field)
    if isinstance(value, str) and value:
        out[field] = value.replace("@", f"{n}@", 1) if "@" in value else f"{value} {n}"
    return out


def _resource(path: str) -> str:
    return (re.findall(r"^/api/([^/{}]+)", path) or [""])[0]


def faults(client: Any, contract: list[dict[str, Any]], spec: dict[str, Any], sample: Any) -> list[str]:  # noqa: C901, PLR0912, PLR0915, RUF100
    """The differences between the running app and the document's contract, as lines the integration agent can act on."""
    out: list[str] = []
    ids: dict[str, Any] = {}
    counter = [0]
    bodies: dict[tuple[str, str], dict[str, Any]] = {}

    def body_for(ep: dict[str, Any]) -> dict[str, Any]:
        resource = _resource(ep["path"])
        if ep["body"]:
            return dict(ep["body"])
        entity = next((e for e in spec.get("entities", []) if resource in {str(e.get("name", "")).lower() + "s", str(e.get("name", "")).lower() + "es"}), None)
        return sample(spec, str((entity or {}).get("name", "")), resource, {r: i for r, i in ids.items()})

    def url(ep: dict[str, Any], missing: bool = False) -> str | None:
        path = ep["path"]
        if "{" not in path:
            return path
        key = _resource(path)
        value = _MISSING_ID if missing else ids.get(key)
        return None if value is None else re.sub(r"\{[^}]+\}", str(value), path)

    def send(ep: dict[str, Any], path: str, body: dict[str, Any] | None) -> Any:
        try:
            return client.request(ep["method"], path, json=body if ep["method"] in ("POST", "PUT", "PATCH") else None)
        except (httpx.HTTPError, OSError) as exc:  # no answer (connection, timeout): that is the finding
            return type("Failed", (), {"status_code": 0, "text": str(exc)[:200], "json": staticmethod(lambda: {})})()

    def check(ep: dict[str, Any], answer: Any, note: str = "") -> None:
        if answer.status_code != ep["status"]:
            out.append(f"{ep['method']} {ep['path']}: belge {ep['status']} bekliyor; gelen {answer.status_code} {answer.text[:150]}{note}")
            return
        try:
            data = answer.json()
        except ValueError:
            return
        if isinstance(data, dict) and (lost := [k for k in ep["keys"] if k not in data]):
            out.append(f"{ep['method']} {ep['path']}: yanıtta belgedeki şu anahtarlar yok: {', '.join(lost)} (gelen anahtarlar: {', '.join(list(data)[:12])})")
        elif isinstance(data, list) and ep["keys"]:
            out.append(f"{ep['method']} {ep['path']}: belge {{{', '.join(ep['keys'][:6])}}} gibi bir nesne bekliyor; düz liste geldi")
        if ep["method"] == "POST" and isinstance(data, dict) and data.get("id") is not None:
            ids[_resource(ep["path"])] = data["id"]

    ordered = sorted(contract, key=lambda e: ("POST", "GET", "PUT", "PATCH", "DELETE").index(e["method"]))
    for ep in ordered:
        if not ep["status"]:
            continue
        path = url(ep)
        if path is None:
            continue
        body = body_for(ep) if ep["method"] in ("POST", "PUT", "PATCH") else None
        if ep["method"] == "PUT" and ep["body"] is None:
            body = {}
        if ep["method"] == "POST":
            counter[0] += 1
            msg = next((m for _, m in ep["errors"] if "already" in m.lower()), "")
            if msg and counter[0] > 1:
                body = _fresh(body, _field(msg, body), counter[0])
            bodies[(ep["method"], ep["path"])] = body
        elif ep["method"] == "PUT" and body == {}:
            post = next((b for (m, p), b in bodies.items() if _resource(p) == _resource(ep["path"])), {})
            first = next(iter(post), "")
            body = {first: post[first]} if first and isinstance(post.get(first), str) else {}
        if ep["method"] == "DELETE":
            continue
        check(ep, send(ep, path, body))
    for ep in ordered:
        if ep["method"] == "DELETE" and ep["status"] and (path := url(ep)):
            check(ep, send(ep, path, None))
    for ep in contract:  # the error messages the document names
        for status, message in ep["errors"]:
            low = message.lower()
            body = dict(bodies.get((ep["method"], ep["path"])) or (body_for(ep) if ep["method"] in ("POST", "PUT") else {}))
            sent = ""
            if "not found" in low:
                path = url(ep, missing=True)
                if "{" not in ep["path"]:
                    stem = low.split(" not found")[0].split()[-1]
                    key = next((k for k in body if k.lower().startswith(stem) and k.endswith("_id")), "")
                    if not key:
                        continue
                    body[key], path = _MISSING_ID, ep["path"]
            elif ep["method"] in ("POST", "PUT") and any(w in low for w in ("empty", "fewer", "between", "format", "valid", "must be", "required")):
                field = _field(message, body)
                if not field:
                    continue
                body[field] = _bad_value(message)
                sent, path = f" (gönderilen {field}={str(body[field])[:20]!r})", url(ep)
            elif "already" in low and ep["method"] == "POST":
                path = ep["path"] if "{" not in ep["path"] else url(ep)
                if not path:
                    continue
                twice = dict(bodies.get((ep["method"], ep["path"])) or body)
                send(ep, path, twice)
                body = twice
                sent = " (aynı kayıt ikinci kez gönderildi)"
            else:
                continue
            if not path:
                continue
            answer = send(ep, path, body if ep["method"] in ("POST", "PUT") else None)
            try:
                got = answer.json()
            except ValueError:
                got = None
            if answer.status_code != status or got != {"error": message}:
                out.append(f"{ep['method']} {ep['path']}: belge {status} {json.dumps({'error': message})} bekliyor{sent}; gelen {answer.status_code} {answer.text[:150]}")
    return out[:12]
