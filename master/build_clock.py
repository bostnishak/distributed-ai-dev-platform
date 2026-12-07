"""The time a build may take: repair rounds stop starting once too little is left, so the user sees the app within the budget.

The deadline lives in a context variable, so it follows the build's own task (and the threads it starts) and nothing else.
"""

from __future__ import annotations

import contextvars
import os
import time

BUDGET_S = int(os.environ.get("PROJECT_BUILD_BUDGET_S", "1000"))  # with the analysis before it, about 20 minutes from the project text to a running app
_DEADLINE: contextvars.ContextVar[float] = contextvars.ContextVar("build_deadline", default=0.0)


def start(seconds: int = BUDGET_S) -> float:
    """Starts the clock for the calling task; the wall-clock time it ends, for the page's countdown."""
    _DEADLINE.set(time.monotonic() + seconds)
    return time.time() + seconds


def left() -> float:
    """Seconds left; endless outside a build (tests, the language suite)."""
    deadline = _DEADLINE.get()
    return deadline - time.monotonic() if deadline else float("inf")


def allows(seconds: float) -> bool:
    """Whether a step that takes about this long still fits."""
    return left() > seconds


_SIMPLE_SIZE = 8  # entities + pages + endpoints/3 of a simple app
_EXTRA_PER_UNIT_S = 90
_MAX_BUDGET_S = 2400


def budget_for(spec: dict) -> int:
    """A simple app has to be there in the budget (the platform's template fills in what the models did not finish); a large or
    unusual one gets more time, because the models keep writing it and a template would not be what the user asked for."""
    size = len(spec.get("entities", [])) + len(spec.get("pages", [])) + len(spec.get("api_endpoints", [])) // 3
    return min(_MAX_BUDGET_S, BUDGET_S + max(0, size - _SIMPLE_SIZE) * _EXTRA_PER_UNIT_S)
