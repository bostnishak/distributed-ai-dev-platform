"""A limit that is reached is said; nothing is dropped or replaced without a word."""

import asyncio
import json

import pytest

import host_shell
import panel_builder
import service_builder

pytestmark = pytest.mark.integration


def test_ten_pages_are_all_planned():
    names = [f"Sayfa{n}" for n in range(1, 11)]
    spec = panel_builder.parse("Uygulama. Ekranlar: " + ", ".join(names))
    assert [name for name, _ in spec.screens] == names


def test_resources_beyond_the_limit_are_named():
    answer = json.dumps({"title": "Büyük", "resources": [{"name": f"tur{n}", "fields": {"ad": "string"}} for n in range(14)]})

    async def ask(_system, _user):
        return answer

    contract = asyncio.run(service_builder.plan_contract("büyük bir servis", ask))
    assert len(json.loads(contract.resources)) == 12 and "tur12, tur13" in contract.assumed


def test_a_long_command_plan_is_shown_whole_or_not_run_at_all(tmp_path):
    ten = "```\n" + "\n".join(f"mkdir k{n}" for n in range(10)) + "\n```"
    assert "mkdir k9" in host_shell.propose("uzun", ten, tmp_path)
    huge = "```\n" + "\n".join(f"mkdir b{n}" for n in range(40)) + "\n```"
    assert "hiçbirini çalıştırmadım" in host_shell.propose("cok-uzun", huge, tmp_path) and not host_shell.waiting("cok-uzun")
