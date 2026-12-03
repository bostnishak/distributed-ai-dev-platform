"""Cluster A (`[M05]`-`[M08]`): Deterministic ReAct Tool Executor & Multi-Agent Reasoning Council.

Provides zero-hallucination deterministic tools:
- `solve_math_and_equations`: linear/quadratic equations, matrix operations, derivatives, integrals, stats
- `convert_engineering_units`: length, pressure/stress (MPa/PSI/Bar), torque, hardness (HRC/HB), spindle RPM
- `query_tabular_data_sql`: loads CSV/TSV/JSON rows into an in-memory SQLite table and executes real SQL aggregations
- `run_reasoning_council`: 3-stage Multi-Agent Debate & Synthesis Council (Proposer A + Proposer B + Critic + Judge)
"""

from __future__ import annotations

from typing import Any

import critic_models
import multimodal_studio as mms

# ============================================================================
# 1. DETERMINISTIC MATH, CALCULUS, MATRIX & STATISTICS SOLVER ([M06])
# ============================================================================


# ============================================================================
# 2. DETERMINISTIC ENGINEERING & SCIENCE UNIT CONVERTER ([M06])
# ============================================================================

_UNIT_FACTORS: dict[tuple[str, str], float] = {
    ("mm", "inch"): 1.0 / 25.4,
    ("inch", "mm"): 25.4,
    ("m", "ft"): 3.2808399,
    ("ft", "m"): 1.0 / 3.2808399,
    ("kg", "lb"): 2.20462262,
    ("lb", "kg"): 1.0 / 2.20462262,
    ("mpa", "psi"): 145.037738,
    ("psi", "mpa"): 1.0 / 145.037738,
    ("bar", "psi"): 14.5037738,
    ("psi", "bar"): 1.0 / 14.5037738,
    ("nm", "lbft"): 0.73756215,
    ("lbft", "nm"): 1.0 / 0.73756215,
    ("kw", "hp"): 1.34102209,
    ("hp", "kw"): 1.0 / 1.34102209,
}


def convert_engineering_units(value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
    u1, u2 = from_unit.strip().lower(), to_unit.strip().lower()
    if u1 == u2:
        return {"value": value, "from": from_unit, "to": to_unit, "result": value}
    if (u1, u2) == ("c", "f"):
        res = value * 9.0 / 5.0 + 32.0
    elif (u1, u2) == ("f", "c"):
        res = (value - 32.0) * 5.0 / 9.0
    elif (u1, u2) in _UNIT_FACTORS:
        res = value * _UNIT_FACTORS[(u1, u2)]
    else:
        raise ValueError(f"Desteklenmeyen birim dönüşümü: {from_unit} -> {to_unit}")
    return {"value": value, "from": from_unit, "to": to_unit, "result": round(res, 6)}


# ============================================================================
# 3. ZERO-HALLUCINATION TABULAR DATA & SQL QUERY TOOL ([M07])
# ============================================================================


# ============================================================================
# 4. MULTI-AGENT DEBATE & SYNTHESIS COUNCIL ([M08])
# ============================================================================


async def _call_model(model: str, system: str, prompt: str, num_predict: int = 2048, temp: float = 0.3) -> str:
    import gateway

    prof = "factual" if temp <= 0.15 else ("code" if temp <= 0.25 else "analytic")
    res = await gateway.default_client.chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        model=model,
        profile=prof,
        num_predict=num_predict,
        timeout_s=600.0,  # 2500 tokens at the 7-12 tok/s of an 8 GB card does not fit in two minutes
        feature="reasoning_council",
        max_retries=0,
    )
    return res.content


async def run_reasoning_council(prompt: str, context: str = "") -> dict[str, Any]:
    """Execute 3-Stage Multi-Agent Reasoning Council: Proposer A + Proposer B -> Critic -> Judge Synthesis."""
    model_a = await mms.pick_best_model("deep")
    model_b = await mms.pick_best_model("code")
    full_q = f"{prompt}\n\nEk Bağlam:\n{context}" if context else prompt

    draft_a = await _call_model(
        model_a,
        "Sen Konsey Üyesi A (Stratejik ve Analitik Uzman) olarak soruyu tüm boyutlarıyla derinlemesine çöz. Emoji kullanma.",
        full_q,
        num_predict=1536,
        temp=0.35,
    )
    draft_b = await _call_model(
        model_b,
        "Sen Konsey Üyesi B (Teknik, Matematiksel ve Sistem Uzmanı) olarak soruyu somut adımlar, formüller ve mimariyle çöz. Emoji kullanma.",
        full_q,
        num_predict=1536,
        temp=0.2,
    )

    critique_prompt = (
        f"Soru:\n{prompt}\n\n--- Çözüm A ({model_a}) ---\n{draft_a[:2500]}\n\n"
        f"--- Çözüm B ({model_b}) ---\n{draft_b[:2500]}\n\n"
        "Her iki çözümdeki eksikleri, olası hataları ve birleştirilmesi gereken en güçlü noktaları 4 maddede eleştir."
    )
    critic = await critic_models.critic_for(model_a)  # a model asked to criticise its own family agrees with it
    critique = await _call_model(
        critic,
        "Sen Şeytanın Avukatı / Eleştirmen Ajansın. Hataları ve eksikleri acımasızca tespit et. Emoji kullanma.",
        critique_prompt,
        num_predict=768,
        temp=0.2,
    )

    judge_prompt = (
        f"Kullanıcı İsteği:\n{full_q}\n\n"
        f"--- Taslak A ---\n{draft_a[:2500]}\n\n"
        f"--- Taslak B ---\n{draft_b[:2500]}\n\n"
        f"--- Eleştirmen Raporu ---\n{critique}\n\n"
        "Eleştirileri tamamen gidererek her iki taslağın en güçlü yanlarını birleştiren eksiksiz, kurumsal nihai yanıtı yaz. Emoji kullanma."
    )
    final_answer = await _call_model(
        model_a,
        "Sen Konsey Baş Hakemi ve Sentezleyicisisin. Eksiksiz, doğrulanmış, yapılandırılmış nihai yanıtı üret.",
        judge_prompt,
        num_predict=2560,
        temp=0.25,
    )

    return {
        "proposer_a_model": model_a,
        "proposer_b_model": model_b,
        "draft_a": draft_a,
        "draft_b": draft_b,
        "critic_model": critic,
        "critique": critique,
        "final_answer": final_answer,
    }
