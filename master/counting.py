"""The common counting questions, computed: dealing distinct things so everyone gets one, choosing, lining up."""

from __future__ import annotations

import re
from math import comb, factorial

_N_WORD = r"(\d{1,2})"
_DEAL_RE = re.compile(rf"{_N_WORD}\s+(?:farklı|ayrı)\s+(\w+)\s+{_N_WORD}\s+(\w+?)(?:ye|ya|e|a|lere|lara)\b[^?]*?her\s+\w+\s+en\s+az\s+(?:bir|1)\b[^?]*?kaç", re.IGNORECASE)
_CHOOSE_RE = re.compile(rf"{_N_WORD}\s+(\w+)\s*(?:arasından|içinden|['\u2019]?(?:den|dan|ten|tan))\s+{_N_WORD}\s*(?:kişilik|tanesi|tane|\w+)\b[^?]*?kaç\s+(?:farklı\s+)?(?:şekilde|yolla)[^?]*?seç", re.IGNORECASE)
_LINE_RE = re.compile(rf"^[^.?!\d]*{_N_WORD}\s+(?:farklı\s+|ayrı\s+)?(\w+)\s+(?:yan yana\s+|bir\s+(?:sıraya|rafa)\s+|sıraya\s+|rafa\s+)(?:\w+\s+)?kaç\s+(?:farklı\s+)?(?:şekilde|biçimde|yolla)\s+(?:diz|sırala)", re.IGNORECASE)
_EXTRA_RE = re.compile(r"yan yana olma|ayrı ol|başta|sonda|özdeş|aynı olan|daire|yuvarlak", re.IGNORECASE)  # a further condition: not these simple forms


def deals(things: int, people: int) -> int:
    """Ways to give `things` distinct things to `people` distinct people so that each gets at least one."""
    return sum((-1) ** i * comb(people, i) * (people - i) ** things for i in range(people + 1))


def answer(prompt: str) -> str:
    """The computed answer with its formula, "" when the question is not one of the simple forms."""
    text = " ".join(prompt.split())
    if len(text) > 300 or _EXTRA_RE.search(text):
        return ""
    if found := _DEAL_RE.search(text):
        things, people = int(found.group(1)), int(found.group(3))
        if not 1 <= people <= things <= 20:
            return ""
        terms = " ".join(f"{'-' if i % 2 else '+'} C({people},{i})·{people - i}^{things}" for i in range(people)).lstrip("+ ")
        ways = f"{deals(things, people):,}".replace(",", ".")
        return f"**{ways}** farklı şekilde.\n\nHerkesin en az bir tane aldığı dağıtımlar (içerme-dışarma ile): {terms} = {ways}."
    if found := _CHOOSE_RE.search(text):
        total, chosen = int(found.group(1)), int(found.group(3))
        if 1 <= chosen <= total <= 60:
            return f"**{comb(total, chosen)}** farklı şekilde.\n\nSıra önemli olmadığı için C({total},{chosen}) = {total}! / ({chosen}!·{total - chosen}!) = {comb(total, chosen)}."
    if found := _LINE_RE.search(text):
        count = int(found.group(1))
        if 1 <= count <= 15:
            return f"**{factorial(count)}** farklı şekilde.\n\n{count} farklı şeyin sıralanışı {count}! = {factorial(count)}."
    return ""
