"""The capability exam: a model answers real tasks and programs grade the answers; the scores are what the agents page shows.

Five dimensions, each 0-100: coding (code run against tests in the isolated container), reasoning (exact answers),
context (a fact found in texts of growing length), structured_output (JSON with the right keys, types and values) and
speed (tokens per second measured while it answered, 40 t/s or more is 100). Each answer, its grade and why are kept in
the score's details, so a score can be checked item by item.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from pathlib import Path
from typing import Any

import exam_items

FULL_SPEED = 40.0  # tokens per second that earn the full speed score
ASK_S = 300
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
SCORES_FILE = Path(__file__).parent / "data" / "model_scores.json"


def _ask(model: str, prompt: str, num_ctx: int = 8192, fmt: str | None = None) -> tuple[str, float]:
    """(answer, tokens per second); thinking off, as the platform calls the models."""
    from gateway import exam_call

    answer, rate = exam_call.generate(model, prompt, {"temperature": 0, "num_ctx": num_ctx, "num_predict": 1500}, fmt, ASK_S)
    return _THINK.sub("", answer).strip(), rate


def _code(text: str) -> str:
    found = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL)
    return max(found, key=len) if found else text


def _run_tests(answer: str, test: str) -> tuple[bool, str]:
    from sandbox import runner

    marker = f"__gecti_{secrets.token_hex(6)}__"
    done = runner.run_python_code(f"{_code(answer)}\n\n{test}\nprint({marker!r})")
    if not done.get("docker_available", True):
        raise RuntimeError("Yalıtılmış kutu (Docker) yok; kod testleri çalıştırılamadı.")
    if done.get("ok") and marker in str(done.get("stdout", "")):
        return True, "testler geçti"
    return False, ((str(done.get("stderr", "")).strip().splitlines() or ["çıktı yok"])[-1])[:200]


def coding(model: str, rates: list[float]) -> tuple[float, list[dict]]:
    items = []
    for item in exam_items.CODING:
        answer, rate = _ask(model, f"{item['ask']}\nYalnızca Python kodunu ```python bloğu içinde ver; örnek kullanım ya da test yazma.")
        rates.append(rate)
        passed, why = _run_tests(answer, item["test"])
        items.append({"id": item["id"], "passed": passed, "why": why})
    return _percent(items), items


def _final(text: str) -> str:
    said = re.findall(r"(?i)cevap\s*:\s*(.+)", text)
    last = (said[-1] if said else (text.strip().splitlines() or [""])[-1]).strip().lower()
    return re.sub(r"[*`\"'.]|\s*(tl|saat|gün|gun)\b", "", last).strip()


def reasoning(model: str, rates: list[float]) -> tuple[float, list[dict]]:
    items = []
    for item in exam_items.REASONING:
        answer, rate = _ask(model, f"{item['ask']}\nKısa düşün, sonra son satıra yalnızca 'CEVAP: <cevap>' yaz.")
        rates.append(rate)
        got = _final(answer)
        passed = re.search(rf"(?<![\d.]){re.escape(item['answer'])}(?![\d.])", got) is not None
        items.append({"id": item["id"], "passed": passed, "why": f"beklenen {item['answer']}, verilen {got[:60]!r}"})
    return _percent(items), items


class _Dice:
    """The same numbers for the same seed on every machine (a fair exam), from a hash chain; not for secrets."""

    def __init__(self, seed: int):
        self.state = hashlib.sha256(str(seed).encode()).digest()

    def _next(self) -> int:
        self.state = hashlib.sha256(self.state).digest()
        return int.from_bytes(self.state[:8], "big")

    def randint(self, low: int, high: int) -> int:
        return low + self._next() % (high - low + 1)

    def choice(self, items: list) -> Any:
        return items[self._next() % len(items)]

    def sample(self, span: range, count: int) -> list[int]:
        out: list[int] = []
        while len(out) < count:
            value = span[self._next() % len(span)]
            if value not in out:
                out.append(value)
        return out


def _haystack(before: int, after: int, seed: int) -> tuple[str, str, str]:
    """A text of look-alike stock records, the code of the record asked for and its shelf."""
    pick = _Dice(seed)
    people, depots = ["Ayşe", "Mehmet", "Elif", "Can", "Zeynep", "Burak"], ["A", "B", "C", "D"]
    line = lambda n, shelf: f"Kayıt {n:05d}: depo {pick.choice(depots)}, raf {shelf}, sorumlu {pick.choice(people)}, adet {pick.randint(1, 500)}."  # noqa: E731
    codes = pick.sample(range(10000, 99999), before + after + 1)
    target, shelf = codes[before], f"R-{pick.randint(100, 999)}"
    rows = [line(c, f"R-{pick.randint(100, 999)}") for c in codes[:before]] + [line(target, shelf)] + [line(c, f"R-{pick.randint(100, 999)}") for c in codes[before + 1:]]
    return "\n".join(rows), f"{target:05d}", shelf


def context(model: str, rates: list[float]) -> tuple[float, list[dict]]:
    items = []
    for number, (before, after) in enumerate(exam_items.CONTEXT_SIZES):
        text, code, shelf = _haystack(before, after, number)
        tokens = len(text) // 3
        answer, rate = _ask(model, f"Stok kayıtları:\n{text}\n\nSoru: Kayıt {code} hangi rafta? Yalnızca raf kodunu yaz.", num_ctx=min(32768, max(4096, 2 * tokens + 1024)))
        rates.append(rate)
        items.append({"id": f"{before + after + 1} kayıt (~{tokens} token)", "passed": shelf.lower() in answer.lower(), "why": f"beklenen {shelf}, verilen {answer[:40]!r}"})
    return _percent(items), items


def _checked(data: Any, check: dict) -> str:
    """'' when the JSON passes, else why not."""
    if not isinstance(data, dict):
        return "JSON nesnesi değil"
    for key, want in check.get("equals", {}).items():
        if not (data.get(key) == want or (isinstance(want, (int, float)) and isinstance(data.get(key), (int, float)) and abs(data[key] - want) < 0.01)):
            return f"{key} = {data.get(key)!r}, beklenen {want!r}"
    for key, kind in check.get("types", {}).items():
        if type(data.get(key)).__name__ != kind:
            return f"{key} türü yanlış"
    if "path" not in check:
        return ""
    rows = data.get(check["path"])
    if not isinstance(rows, list) or len(rows) < check.get("min_items", 1):
        return f"{check['path']} yeterli öğesi olan bir liste değil"
    if check.get("item_type") and not all(isinstance(r, str) and r.strip() for r in rows):
        return "öğeler metin değil"
    if check.get("list_of") and not all(isinstance(r, dict) and all(k in r for k in check["list_of"]) for r in rows):
        return f"öğelerde {check['list_of']} alanları eksik"
    return _list_values(rows, check)


def _list_values(rows: list, check: dict) -> str:
    import decompose

    names = " ".join(decompose.slug(str(r.get("name", ""))) for r in rows if isinstance(r, dict))
    if missing := [n for n in check.get("names_contain", []) if n not in names]:
        return f"varlık yok: {missing}"
    if check.get("methods") and {str(r.get("method", "")).upper() for r in rows} < set(check["methods"]):
        return "yöntemler eksik"
    if check.get("paths_start") and not all(str(r.get("path", "")).startswith(check["paths_start"]) for r in rows):
        return "yollar istenen biçimde değil"
    return ""


def structured(model: str, rates: list[float]) -> tuple[float, list[dict]]:
    items = []
    for item in exam_items.STRUCTURED:
        answer, rate = _ask(model, f"{item['ask']}\nYalnızca JSON ver.", fmt="json")
        rates.append(rate)
        try:
            why = _checked(json.loads(answer), item["check"])
        except ValueError:
            why = "geçerli JSON değil"
        except (TypeError, AttributeError) as exc:  # JSON of an unexpected shape is a wrong answer, not a broken exam
            why = f"beklenmeyen biçim: {exc}"[:120]
        items.append({"id": item["id"], "passed": not why, "why": why or "doğru"})
    return _percent(items), items


def _percent(items: list[dict]) -> float:
    return round(100 * sum(i["passed"] for i in items) / max(len(items), 1), 1)


DIMENSIONS = {"coding": coding, "reasoning": reasoning, "context": context, "structured_output": structured}


def run(model: str, said: Any = None) -> dict[str, dict]:
    """{dimension: {score, items}} for the model; speed comes from every answer it gave."""
    rates: list[float] = []
    out: dict[str, dict] = {}
    started = time.monotonic()
    for name, exam in DIMENSIONS.items():
        if said:
            said(f"{model}: {name}")
        score, items = exam(model, rates)
        out[name] = {"score": score, "items": items}
    rate = sum(rates) / len(rates) if rates else 0.0
    out["speed"] = {"score": round(min(100.0, 100 * rate / FULL_SPEED), 1), "items": [{"id": "ortalama", "passed": rate > 0, "why": f"{rate:.1f} token/sn"}]}
    _keep(model, out, time.monotonic() - started)
    return out


def _keep(model: str, out: dict[str, dict], seconds: float) -> None:
    """The scores by model, for the team: a role goes to the installed model with the best scores for it."""
    kept = load_scores()
    kept[model] = {**{name: part["score"] for name, part in out.items()}, "seconds": round(seconds), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    SCORES_FILE.parent.mkdir(parents=True, exist_ok=True)
    SCORES_FILE.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")


def load_scores() -> dict[str, dict]:
    try:
        return json.loads(SCORES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
