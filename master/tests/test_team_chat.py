"""Team jobs from the chat and stand-ins for members who are not connected."""

import asyncio

import pytest

import local_standin
import team_chat

pytestmark = pytest.mark.integration


def test_team_jobs_are_recognised():
    assert team_chat.wants("ajanlarla kütüphane yönetim sistemi geliştir", False)
    assert team_chat.wants("ekip olarak stok takip sistemi yap", False)
    assert not team_chat.wants("merhaba nasılsın", False)
    assert not team_chat.wants("ajanlarla sistem yap", True)
    long_doc = ("Sistem kullanıcı girişi yapabilmeli. Her modül rapor üretir. Ekran sade olmalı. " * 30)
    assert team_chat.wants(long_doc, False)


def test_a_connected_member_is_never_stood_in_for(monkeypatch):
    local_standin.heard_from("uye9")
    assert local_standin.is_real("uye9")
    monkeypatch.setattr(local_standin, "REAL_SEEN", {})
    assert not local_standin.is_real("uye9")


def test_no_work_means_no_stand_in(monkeypatch):
    import db

    async def installed():
        return {"phi4-mini"}

    monkeypatch.setattr(db, "list_unassigned_planned_tasks", lambda: [])
    monkeypatch.setattr(db, "list_agents", lambda: [{"agent_id": "uye2", "model": "phi4-mini", "member_name": "Z"}])
    monkeypatch.setattr(db, "get_next_task_for_agent", lambda agent_id: None)
    monkeypatch.setattr(local_standin, "_installed", installed)
    assert asyncio.run(local_standin.step()) is False
    assert not local_standin.is_standin("uye2")


def test_the_agent_prompt_builder_is_reused():
    assert "SQLite" in local_standin._prompt_for({"type": "database", "title": "t", "description": "d", "details": {}})
