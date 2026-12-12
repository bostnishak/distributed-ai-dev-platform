"""PB-60: a question is dropped only when the model quotes a sentence that is really in the document."""

import asyncio
import json

import pytest

import llm
import question_check

pytestmark = pytest.mark.unit

DOCUMENT = "## Kurallar\n\n- **FR-5:** Randevular sabit uzunlukta aralıklara bölünür.\n  Varsayılan aralık 20 dakikadır.\n"


def _run(questions, reply):
    async def chat(system, user, schema, num_ctx):
        if isinstance(reply, Exception):
            raise reply
        return json.dumps({"quote": reply})

    return asyncio.run(question_check.unanswered(questions, DOCUMENT, chat))


def test_a_quoted_sentence_of_the_document_drops_the_question():
    assert _run(["Aralıklar sabit mi?"], "FR-5: Randevular sabit uzunlukta aralıklara bölünür.") == []


def test_an_invented_or_empty_quote_keeps_the_question():
    assert _run(["SMS gönderilecek mi?"], "Randevu öncesi hastaya SMS gönderilir.") == ["SMS gönderilecek mi?"]
    assert _run(["Aralıklar sabit mi?"], "") == ["Aralıklar sabit mi?"]


def test_a_failing_model_keeps_every_question():
    assert _run(["a?", "b?"], llm.LLMError("kapalı")) == ["a?", "b?"]
