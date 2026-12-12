"""PB-60: an open question the document already answers is not asked.

The word-overlap rule in ``doc_checks`` misses answers written in other words ("fixed length intervals" for "are the
intervals fixed or dynamic?"). A model is asked to copy the sentence of the document that answers each question, and the
question is dropped only when that sentence really is in the document, so the model cannot drop one by assertion.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable

import llm

Chat = Callable[[str, str, dict, int], Awaitable[str]]
_MIN_QUOTE = 25

_SYSTEM = (
    "You check one open question against a requirements document. Find the sentence of the document that already answers "
    "it, fully or for its main point, and copy that one sentence exactly, character for character, into quote. Questions "
    "may use other words than the document (fixed or dynamic, automatic or manual, who may do what). If the document does "
    "not decide what is asked, leave quote empty."
)
_SCHEMA = {"type": "object", "properties": {"quote": {"type": "string"}}, "required": ["quote"]}


def _flat(text: str) -> str:
    """The text without markdown marks, list numbers of requirements and line breaks, lower-cased."""
    plain = re.sub(r"[*_`#>]|\bN?FR-\d+\s*:?", " ", text)
    return " ".join(plain.split()).strip(" .\"'-").casefold()


def quoted(quote: str, document: str) -> bool:
    """The quote is really in the document and long enough to be a sentence."""
    found = _flat(quote)
    return len(found) >= _MIN_QUOTE and found in _flat(document)


async def _is_answered(question: str, document: str, chat: Chat) -> bool:
    user = f"Document:\n\n{document}\n\nQuestion: {question}"
    num_ctx = min(32768, len(user) // 3 + 2048)
    try:
        reply = json.loads(await chat(_SYSTEM, user, _SCHEMA, num_ctx))
        return quoted(str(reply.get("quote") or ""), document)
    except (llm.LLMError, ValueError, AttributeError):
        return False


async def unanswered(questions: list[str], document: str, chat: Chat) -> list[str]:
    """``questions`` without those the document answers, one model call each; a call that fails keeps its question."""
    return [q for q in questions if not await _is_answered(q, document, chat)]
