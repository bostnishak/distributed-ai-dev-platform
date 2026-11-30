"""A question in a flow diagram must lead two different ways."""

import pytest

import flowchart_studio as fs

pytestmark = pytest.mark.integration


def _flow(edges):
    steps = [{"id": i, "type": "process", "label": label} for i, label in (("a", "Başla"), ("q", "Kitap var mı?"), ("b", "Ver"), ("c", "Bildir"))]
    return {"steps": steps, "edges": [{"from": source, "to": target, "label": answer} for source, target, answer in edges]}


def test_one_way_and_same_target_questions_are_found():
    assert fs.broken_decisions(_flow([("a", "q", ""), ("q", "b", "Hayır")])) == ["Kitap var mı?"]
    assert fs.broken_decisions(_flow([("q", "b", "Evet"), ("q", "b", "Hayır")])) == ["Kitap var mı?"]
    assert fs.broken_decisions(_flow([("q", "b", "Evet"), ("q", "c", "Evet")])) == ["Kitap var mı?"]
    assert fs.broken_decisions(_flow([("q", "b", "Evet"), ("q", "c", "Hayır")])) == []
