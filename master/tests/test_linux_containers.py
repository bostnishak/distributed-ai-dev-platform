"""What only shows on another system or clock: who the containers run as, and two copies made at the same instant."""

import os
from datetime import UTC, datetime

import pytest

import dbconn
import migrate
import process_utils
import project_run
import service_run

pytestmark = pytest.mark.integration


def test_containers_that_use_our_files_run_as_their_owner(monkeypatch):
    posix = hasattr(os, "getuid")  # the limits were built when the modules were imported, before the ids are faked
    monkeypatch.setattr(os, "getuid", lambda: 1001, raising=False)
    monkeypatch.setattr(os, "getgid", lambda: 118, raising=False)
    assert process_utils.container_user() == ["--user", "1001:118"]
    for limits in (service_run._LIMITS, project_run._LIMITS):
        assert ("--user" in limits) == posix
    assert project_run._LIMITS[-2:] == ["--restart", "no"]  # run_command drops exactly these two


def test_copies_made_at_the_same_instant_do_not_overwrite_each_other(tmp_path, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 1, tzinfo=UTC)

    monkeypatch.setattr(migrate, "datetime", Frozen)
    target = tmp_path / "t.db"
    with dbconn.connection(target) as conn:
        conn.execute("CREATE TABLE keep (v TEXT)")
    made = [migrate.snapshot(target, tmp_path / "snap") for _ in range(migrate.SNAPSHOTS_KEPT + 3)]
    assert sorted(p.name for p in (tmp_path / "snap").glob("*.db")) == [p.name for p in made[-migrate.SNAPSHOTS_KEPT :]]
