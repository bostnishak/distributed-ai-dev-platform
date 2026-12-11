"""Agent selection algorithm for task assignment.

Selects the best available agent for a task based on:
- Capability scores weighted by task type
- Context window penalty (task needs more tokens than agent has)
- Load penalty (agent is busy)
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from task_weights import get_weights

# Penalty applied when the agent is busy (heartbeat_status == 'busy')
LOAD_PENALTY = 30.0  # per open task: an idle agent within 30 points takes the work instead of it waiting in a queue
UNSCORED_PRIOR = 50.0  # an agent that has not taken the exam yet: a neutral middle score, never 0 (it would never get work)

# Penalty multiplier when task context tokens exceed agent context_length.
# Score reduced proportionally to how much the agent is over its limit.
CONTEXT_PENALTY_BASE = 30.0

# Agents are considered offline if last_seen_at is older than this
ONLINE_THRESHOLD_SECONDS = 300  # 5 minutes


def _is_online(agent: dict) -> bool:
    last_seen = agent.get("last_seen_at")
    if not last_seen:
        return False
    try:
        # Parse ISO 8601 timestamp
        ts = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return (datetime.now(UTC) - ts).total_seconds() < ONLINE_THRESHOLD_SECONDS
    except (ValueError, TypeError):
        return False


def score_agent(
    agent: dict,
    scores_by_dim: dict[str, float],
    task_type: str,
    task_context_tokens: int = 0,
) -> tuple[float, dict]:
    """
    Compute a selection score for an agent.

    score = sum(weight_i * capability_i)
            - context_penalty  (task needs more tokens than agent context window)
            - load_penalty     (agent is busy)

    Returns (score, breakdown).
    """
    weights = get_weights(task_type)
    breakdown: dict = {}
    if not scores_by_dim:
        scores_by_dim = dict.fromkeys(weights, UNSCORED_PRIOR)
        breakdown["unscored_prior"] = UNSCORED_PRIOR

    # Weighted capability score
    weighted = 0.0
    for dim, weight in weights.items():
        cap = scores_by_dim.get(dim, 0.0)
        contribution = weight * cap
        weighted += contribution
        breakdown[f"w_{dim}"] = round(contribution, 3)
    breakdown["weighted_capability"] = round(weighted, 3)

    # Context penalty: if task needs more tokens than the agent can handle
    agent_ctx = agent.get("context_length") or 0
    context_penalty = 0.0
    if task_context_tokens > 0 and agent_ctx > 0 and task_context_tokens > agent_ctx:
        # Penalty proportional to how much we exceed the context window
        overflow_ratio = (task_context_tokens - agent_ctx) / agent_ctx
        context_penalty = min(CONTEXT_PENALTY_BASE * overflow_ratio, CONTEXT_PENALTY_BASE)
    elif task_context_tokens > 0 and agent_ctx == 0:
        # Unknown context length: small penalty
        context_penalty = 5.0
    breakdown["context_penalty"] = round(context_penalty, 3)

    # Load penalty: agent is busy
    # Load penalty: one step per task the agent already holds (in-process stand-ins never report "busy" in a
    # heartbeat, so the open tasks are counted); the heartbeat is used when no count is given.
    open_tasks = agent.get("open_tasks")
    if open_tasks is not None:
        load_penalty = LOAD_PENALTY * int(open_tasks)
    else:
        load_penalty = LOAD_PENALTY if agent.get("heartbeat_status", "idle") == "busy" else 0.0
    breakdown["open_tasks"] = open_tasks
    breakdown["load_penalty"] = round(load_penalty, 3)

    score = weighted - context_penalty - load_penalty
    breakdown["final_score"] = round(score, 3)
    return score, breakdown


def select_agent(
    task_type: str,
    task_context_tokens: int,
    available_agents: list[dict],
    all_scores: dict[str, dict[str, float]],
    exclude_agent_id: str | set[str] | list[str] | None = None,
) -> tuple[str | None, dict]:
    """
    Select the best agent for a task.

    Parameters:
        task_type: string key matching task_weights.WEIGHTS
        task_context_tokens: estimated number of tokens for the task context
        available_agents: list of agent dicts from the database
        all_scores: {agent_id: {dimension: score_0_to_100}}

    Returns:
        (agent_id, reason_dict) or (None, reason_dict) if no agent is available.
    """
    # Filter to online agents only; optionally exclude the task's original author (PB-43)
    online = [a for a in available_agents if _is_online(a)]
    excluded = {exclude_agent_id} if isinstance(exclude_agent_id, str) else set(exclude_agent_id or ())
    if excluded:
        online = [a for a in online if a["agent_id"] not in excluded]
    if not online:
        return None, {"reason": "No online agents", "candidates": [], "excluded": sorted(excluded),
                      "summary": "Uygun çevrimiçi ajan yok" + (f" ({', '.join(sorted(excluded))} hariç tutuldu)" if excluded else "") + "; görev bekliyor."}
    too_small = [a for a in online if task_context_tokens > 0 and (a.get("context_length") or 0) and task_context_tokens > a["context_length"]]
    online = [a for a in online if a not in too_small]  # a model that cannot hold the task is never given it
    if not online:
        return None, {"reason": "Context too large", "candidates": [], "task_context_tokens": task_context_tokens,
                      "summary": f"Görev yaklaşık {task_context_tokens} token; çevrimiçi ajanların bağlam penceresi yetmiyor "
                                 f"({', '.join(f'{a['agent_id']}: {a.get('context_length')}' for a in too_small)}); görev bekliyor."}

    candidates = []
    for agent in online:
        agent_id = agent["agent_id"]
        scores = all_scores.get(agent_id, {})
        final_score, breakdown = score_agent(agent, scores, task_type, task_context_tokens)
        breakdown["agent_id"] = agent_id
        breakdown["heartbeat_status"] = agent.get("heartbeat_status", "idle")
        candidates.append((final_score, agent_id, breakdown))

    if not candidates:
        return None, {"reason": "No scoreable candidates"}

    candidates.sort(key=lambda x: x[0], reverse=True)

    # Among tied candidates, use task_type hash to distribute work across agents.
    # Same task type always routes to the same agent (deterministic), but
    # different task types prefer different agents — visible diversity in the UI.
    top_score = candidates[0][0]
    tied = [c for c in candidates if abs(c[0] - top_score) < 0.001]
    if len(tied) > 1:
        type_hash = int(hashlib.md5(task_type.encode(), usedforsecurity=False).hexdigest(), 16)
        tied.sort(key=lambda c: (int(hashlib.md5((task_type + c[1]).encode(), usedforsecurity=False).hexdigest(), 16) + type_hash) % (2 ** 128))
        candidates = tied + [c for c in candidates if c not in tied]

    best_score, best_agent_id, best_breakdown = candidates[0]

    chosen = next(a for a in online if a["agent_id"] == best_agent_id)
    reason = {
        "selected_agent": best_agent_id,
        "score": best_score,
        "breakdown": best_breakdown,
        "task_context_tokens": task_context_tokens,
        "all_candidates": [
            {"agent_id": c[1], "score": c[0]} for c in candidates
        ],
        "skipped_for_context": [a["agent_id"] for a in too_small],
        "summary": _summary(best_agent_id, best_breakdown, task_context_tokens, chosen.get("context_length") or 0, len(candidates)),
    }
    return best_agent_id, reason


def _summary(agent_id: str, breakdown: dict, tokens: int, window: int, count: int) -> str:
    """Why this agent, in one readable line: capability, context fit and load."""
    fit = f"bağlam {tokens}/{window} token, sığıyor" if window and tokens else "bağlam penceresi bilinmiyor" if tokens else "bağlam ölçülmedi"
    held = breakdown.get("open_tasks")
    load = f"elinde {held} açık görev (yük cezası)" if breakdown.get("load_penalty") else "boşta"
    exam = " (sınava girmedi: nötr 50 puan)" if "unscored_prior" in breakdown else ""
    return (f"{agent_id} seçildi ({count} aday): yetenek puanı {breakdown.get('weighted_capability', 0)}{exam}, {fit}, "
            f"{load}, toplam {breakdown.get('final_score', 0)}.")
