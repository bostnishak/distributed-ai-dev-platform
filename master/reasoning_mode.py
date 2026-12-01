"""Let the model think before answering puzzles, proofs and multi-step calculations (slower, far fewer wrong answers)."""

from __future__ import annotations

import os
import re
from contextvars import ContextVar

import chat_stream
import counting
import z3_math

THINK: ContextVar[bool] = ContextVar("think_before_answering", default=False)
_RE = re.compile(
    r"(bulmaca|bilmece|puzzle|riddle|paradoks|paradox|kanıtla|ispat\w*|prove\b|olasıl\w*|probability|how\s+many\s+ways|kaç\s+farklı|kaç\s+yolla|"
    r"permütasyon|kombinasyon|sudoku|yalancı|şövalye|knights?\s+and\s+knaves|hangi\s+kutu|etiket\w*\s+(?:de\s+)?yanlış|labels?\s+are\s+(?:all\s+)?wrong|"
    r"en\s+az\s+kaç\s+(?:hamle|adım|deneme)|minimum\s+number\s+of\s+(?:moves|steps|weighings)|"
    r"(?:uzun|kısa|yaşlı|genç|ağır|hafif|hızlı|yavaş)(?:a|e)?\s+(?:doğru\s+)?sırala|(?:uzun|kısa|yaşlı|genç|ağır|hafif)\w*['\u2019]?(?:dan|den|tan|ten)\b)",
    re.IGNORECASE,
)
_NOT_PUZZLE_RE = re.compile(r"\b(python|kod|fonksiyon|sql|html|excel|word|pdf|sunum|belge|dosya|logo|resim|proje|web\s*sitesi|script|code|function)\b", re.IGNORECASE)
_WORD_PROBLEM_RE = re.compile(r"(kaç\b|how\s+many|how\s+much|ne\s+kadar\s+sürer|kaç\s+(?:yaşında|gün|saat|dakika|km|lira|tl))", re.IGNORECASE)


def needs_thinking(prompt: str) -> bool:
    """Hard logic / probability / counting / multi-step arithmetic questions (not code, documents or everyday chat)."""
    text = (prompt or "").strip()
    if len(text) < 25 or len(text) > 700 or _NOT_PUZZLE_RE.search(text):
        return False
    if _RE.search(text):
        return True
    return len(re.findall(r"\d+(?:[.,]\d+)?", text)) >= 2 and bool(_WORD_PROBLEM_RE.search(text)) and text.endswith("?")


def mark(prompt: str) -> None:
    """Raw thinking tokens are opt-in (REASONING_THINK=1): this model can think for 6000+ tokens and never answer. Puzzles go through solve() instead."""
    THINK.set(needs_thinking(prompt) and os.environ.get("REASONING_THINK", "0") == "1")


def guidance(prompt: str) -> str:
    """System note for puzzle/proof/multi-step questions: a short plan, then one clean answer (no rambling or self-contradiction)."""
    if not needs_thinking(prompt):
        return ""
    return (
        "MANTIK/ÇÖZÜM SORUSU KURALLARI: Önce çözümü kendi içinde doğru kur, sonra yalnızca net sonucu yaz. En fazla 6 numaralı adım kullan, "
        "her adım tek cümle olsun. Aynı şeyi tekrar etme, 'ancak/aslında/peki' diyerek kendini düzeltme; emin olmadığın bir adımı yazma. "
        "Son satırda tek cümlelik kesin sonucu ver."
    )


_JUDGE = (
    "Aşağıda bir mantık/hesap sorusu ve üç aday çözüm var. Soruyu kendin de baştan çöz, adayları karşılaştır ve hatalı olanları ele. "
    "Ardından DOĞRU çözümü yaz: en fazla 6 numaralı kısa adım, sonra tek cümlelik kesin sonuç. Adaylar çelişiyorsa mantığı adım adım doğrulayarak karar ver. "
    "Aday ya da yargıç olduğunu belirtme, aynı şeyi tekrar etme, sadece nihai çözümü yaz."
)


REASONER = "deepseek-r1:8b"


async def _chat(model: str, messages: tuple[str, str], budget: tuple[int, float], think: bool = False) -> str:
    """One non-streaming Ollama chat."""
    import httpx

    from gateway import raw_chat

    try:
        return await raw_chat.chat(model, messages, budget, think)
    except httpx.HTTPError:
        return ""  # a timeout or refused connection means "no answer from this model", the callers fall back


async def reasoner_installed() -> bool:
    import httpx

    import config

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            tags = (await client.get(f"{config.OLLAMA_URL}/api/tags")).json().get("models", [])
    except (httpx.HTTPError, OSError, ValueError):
        return False
    return any(str(m.get("name", "")).startswith(REASONER.split(":")[0]) for m in tags)


_EN_WORDS = frozenset("the and is are if then box boxes label labeled that this which because so you your draw from only contains contain will be it of to in".split())


def _english_ratio(text: str) -> float:
    """Share of English function words in a text: high means a 'Turkish' answer is really English or a mixture."""
    words = re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ]+", text.lower())
    return sum(w in _EN_WORDS for w in words) / len(words) if words else 1.0


_PUZZLE_RE = re.compile(r"(bulmaca|bilmece|şövalye|yalancı|kutu|etiket|paradoks|riddle|puzzle|knight|knave|kanıtla|ispat|prove\b)", re.IGNORECASE)
_COT = (
    "Önce 'DÜŞÜNCE:' başlığı altında soruyu adım adım, tüm olasılıkları tek tek deneyerek çöz ve sonucu kontrol et (kısa notlar). "
    "Sonra 'ÇÖZÜM:' başlığı altında yalnızca doğrulanmış çözümü akıcı, doğru Türkçe ile yaz: en fazla 5 kısa numaralı adım; olası her durumu AYRI AYRI yaz, "
    "her çıkarımın nedenini 'çünkü ...' ile ver, son satırda tek cümlelik net sonuç yaz. Soruda geçen kelimeleri aynen kullan."
)


def _vocab(question: str) -> str:
    return ", ".join(sorted({w for w in re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ]{5,}", question)}, key=str.lower))[:300]


async def _cot(prompt: str, model: str, seed: int) -> str:
    """One quick chain-of-thought answer (the 'ÇÖZÜM' part only); '' on failure."""
    import gateway

    try:
        res = await gateway.default_client.chat([{"role": "system", "content": _COT}, {"role": "user", "content": prompt}], model=model, profile="analytic", num_predict=1400, timeout_s=240.0, feature="reasoning", seed=seed, max_retries=0)
    except (OSError, RuntimeError, ValueError, TypeError):
        return ""
    text = res.content.strip()
    return re.split(r"ÇÖZÜM\s*:", text)[-1].strip() if "ÇÖZÜM" in text else text


async def _reference(prompt: str, model: str) -> str:
    """The reasoning model's verified solution in English (it is far stronger there); '' when it did not finish in time."""
    english_q = await _chat(model, ("Translate the user's question into precise English. Return only the translation.", prompt), (700, 120.0))
    return await _chat(REASONER, ("", english_q + "\n\nGive only the verified final answer: at most 5 short numbered steps that are consistent with your own reasoning (no doubts, no corrections), then a conclusion that covers every case."), (3500, 270.0), think=True)


async def _guided(prompt: str, reference: str, model: str) -> str:
    """Turkish write-up by the general model that follows the verified English solution step by step (logic fixed, wording free)."""
    ask = (
        f"SORU:\n{prompt}\n\nDOĞRULANMIŞ ÇÖZÜM (İngilizce; mantığı ve sonucu DEĞİŞTİRME):\n{reference}\n\n"
        f"Bu çözümü akıcı ve doğru Türkçe ile yaz: en fazla 5 kısa numaralı adım ve tek cümlelik sonuç. Her durumu ayrı yaz, kimin neyi içerdiğini/olduğunu değiştirme. "
        f"Şu kelimeleri aynen kullan: {_vocab(prompt)}."
    )
    return await _chat(model, ("", ask), (1200, 200.0))


async def solve(prompt: str) -> str:
    """Puzzles: verified English solution from the reasoning model, written up in Turkish by the general model. Calculations: two quick
    answers that must agree on their numbers, otherwise three drafts and a judge. '' on failure."""
    import asyncio

    import multimodal_studio as mms

    model = await mms.pick_best_model("deep")
    if _PUZZLE_RE.search(prompt) and await reasoner_installed():
        try:
            if (ref := await _reference(prompt, model)) and (turkish := await _guided(prompt, ref, model)) and _english_ratio(turkish) <= 0.06:
                return turkish
        except (OSError, RuntimeError, ValueError, TypeError):
            pass  # fall back to the quick answers below
    first, second = await asyncio.gather(_cot(prompt, model, 11), _cot(prompt, model, 22))
    if first and second and set(re.findall(r"\d+(?:[.,]\d+)?", first[-200:])) == set(re.findall(r"\d+(?:[.,]\d+)?", second[-200:])):
        return first
    return await _vote(prompt, model, [d for d in (first, second) if d])


_JUDGE_TALK_RE = re.compile(r"[^.\n]*\b(?:aday|candidate)(?:lar\w*|\s*\d|ın|s?\b)[^.\n]*(?:\.|$)", re.IGNORECASE | re.MULTILINE)


def without_judge_talk(text: str) -> str:
    """Drop sentences in which the judge talks about the drafts instead of answering."""
    return re.sub(r"\n{3,}", "\n\n", _JUDGE_TALK_RE.sub("", text)).strip()


async def _vote(prompt: str, model: str, known: list[str]) -> str:
    """Three independent drafts (two may already exist), then a judge pass that verifies them and writes the final answer."""
    import asyncio

    import gateway

    try:
        drafts = known + [d for d in await asyncio.gather(*(_cot(prompt, model, s) for s in (33, 44)[: max(1, 3 - len(known))])) if d]
        if not drafts:
            return ""
        candidates = "\n\n".join(f"ADAY {i}:\n{d}" for i, d in enumerate(drafts, 1))
        res = await gateway.default_client.chat([{"role": "system", "content": _JUDGE}, {"role": "user", "content": f"SORU:\n{prompt}\n\n{candidates}"}], model=model, profile="factual", num_predict=1100, timeout_s=300.0, feature="reasoning", max_retries=0)
    except (OSError, RuntimeError, ValueError, TypeError):
        return ""
    return without_judge_talk(res.content)


async def fastpath(prompt: str, has_file: bool) -> object:
    """SSE response for a puzzle/proof question: a status line, then the verified solution; None for anything else."""
    if not has_file and (computed := counting.answer(prompt)):
        return chat_stream.reply(chat_stream.say(computed), "hesaplama", "hesaplama")
    if has_file or not needs_thinking(prompt) or not _RE.search(prompt):
        return None  # a percentage or a rate question is answered directly: several drafts took minutes
    import json

    from fastapi.responses import StreamingResponse

    def sse(payload: dict[str, str]) -> str:
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def gen():
        yield sse({"type": "status", "message": "Zor bir mantık sorusu: derin akıl yürütme modeliyle çözülüyor, birkaç dakika sürebilir..."})
        answer = await solve(prompt)
        if answer:
            answer += await z3_math.confirm(prompt, answer)
        yield sse({"type": "token", "content": answer or "Bu soruyu güvenilir biçimde çözemedim; soruyu biraz daha ayrıntılı yazarsan tekrar deneyeyim."})
        yield sse({"type": "done", "model": "reasoning-verified", "task_type": "genel"})

    return StreamingResponse(gen(), media_type="text/event-stream")
