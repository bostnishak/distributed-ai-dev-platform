"""Scalable Approximate Nearest Neighbor (ANN) index using multi-probe random hyperplanes + optional native backends."""

from __future__ import annotations

import importlib.util
from typing import Any


def probe_ann_backends() -> dict[str, Any]:
    """Report available vector ANN acceleration backends honestly."""
    return {
        "numpy_lsh_ann": True,
        "sqlite_vec": importlib.util.find_spec("sqlite_vec") is not None,
        "hnswlib": importlib.util.find_spec("hnswlib") is not None,
        "faiss": importlib.util.find_spec("faiss") is not None,
    }


