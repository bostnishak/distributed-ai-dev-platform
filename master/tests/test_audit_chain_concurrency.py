"""SEC-15: events appended at the same moment still form one hash chain."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from enterprise_security_mcp import AuditTrail

pytestmark = pytest.mark.security


def test_concurrent_appends_keep_the_chain_valid(tmp_path):
    trail = AuditTrail(tmp_path / "chain.jsonl")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: trail.append_event("a", "ACCESS_DENIED", {"n": i}), range(80)))
    result = trail.verify_chain_detailed()
    assert result["valid"] and result["total_entries"] == 80
