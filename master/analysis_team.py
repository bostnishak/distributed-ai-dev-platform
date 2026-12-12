"""Requirements analysed by a team of models instead of one.

The analyst drafts the specification; the database architect and the critic, each a model of its own, review the draft
against the document; the analyst writes the final specification with their notes. A reviewer that fails or runs out of
time is left out, so the analysis never stops because of one member.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import ai_team
import config
import decompose
import llm
import question_check

REVIEW_S = 100  # a reviewer that has not answered by then is left out
_REVIEWS = {
    "architect": ("Sen bir veritabanı mimarısın. Belgeyi ve taslak şartnameyi incele. Yalnızca veri modeliyle ilgili somut eksik ve hataları madde madde yaz: "
                  "eksik varlık ya da alan, yanlış tür (tam sayı, ondalıklı, tarih, metin, mantıksal), zorunlu olması gereken alan, varlıklar arası ilişki (*_id), "
                  "benzersiz olması gereken alan. En fazla 8 madde, Türkçe, kısa. Sorun yoksa yalnızca 'Sorun yok' yaz."),
    "critic": ("Sen titiz bir gereksinim denetçisisin. Belgeyi ve taslak şartnameyi karşılaştır. Belgede istenip taslakta olmayan ya da taslakta olup belgede "
               "istenmeyen şeyleri madde madde yaz: eksik sayfa, eksik API ucu (listeleme, ekleme, güncelleme, silme, arama), eksik iş kuralı, yanlış yorum. "
               "En fazla 8 madde, Türkçe, kısa. Sorun yoksa yalnızca 'Sorun yok' yaz."),
}
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _chat_with(model: str, notes: str = "") -> decompose.ChatFn:
    async def chat(system: str, user: str, schema: dict, num_ctx: int) -> str:
        if notes:
            user += f"\n\nEkip üyelerinin taslak şartname hakkındaki notları (belgeyle uyuşanları uygula, belgeyle çelişenleri yok say):\n{notes}"
        return await llm.chat_structured(system, user, schema, min(num_ctx + 2048, 32768), model=model)
    return chat


async def _review(role: str, document: str, draft: str) -> str:
    import gateway

    res = await gateway.default_client.chat(
        [{"role": "system", "content": _REVIEWS[role]}, {"role": "user", "content": f"Belge:\n{document[:6000]}\n\nTaslak şartname (JSON):\n{draft[:6000]}"}],
        model=ai_team.model(role), profile="extract", num_predict=900, num_ctx=6144, timeout_s=REVIEW_S,
        feature="requirements_review", max_retries=0)
    text = _THINK.sub("", res.content or "").strip()
    return "" if re.fullmatch(r"(?i)\W*sorun yok\W*", text) else text[:1800]


async def analyze(document: str) -> tuple[decompose.AnalysisResult, list[dict[str, Any]]]:
    """The final analysis and the team that made it: [{role, title, model, part}]."""
    analyst = ai_team.model("analyst")
    team: list[dict[str, Any]] = [{**ai_team.roster(("analyst",))[0], "part": "taslak ve son şartname"}]
    first = await decompose.analyze_document(document, chat=_chat_with(analyst))
    draft = json.dumps(first.spec.model_dump(), ensure_ascii=False)
    notes = []
    for role in _REVIEWS:
        member = ai_team.roster((role,))[0]
        try:
            text = await asyncio.wait_for(_review(role, document, draft), REVIEW_S + 30)
        except (TimeoutError, OSError, RuntimeError, ValueError) as exc:  # the gateway's errors are RuntimeError/OSError subclasses
            team.append({**member, "part": f"inceleme yapılamadı ({type(exc).__name__})"})
            continue
        team.append({**member, "part": "inceledi: " + (f"{len(text.splitlines())} not" if text else "sorun bulmadı")})
        if text:
            notes.append(f"{member['title']} ({member['model']}):\n{text}")
    result = first
    if notes:
        try:
            result = await decompose.analyze_document(document, chat=_chat_with(analyst, "\n\n".join(notes)))
        except (decompose.AnalysisError, llm.LLMError):
            pass  # the draft stands when the revision does not fit the schema
    result.spec.open_questions = await question_check.unanswered(result.spec.open_questions, document, _chat_with(analyst))
    return result, team


def label(team: list[dict[str, Any]]) -> str:
    return ai_team.said(team) if team else config.MASTER_MODEL
