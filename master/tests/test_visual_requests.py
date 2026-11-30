"""Visual requests keep the user's words: the brand, the event, the numbers and the dimensions."""

import pytest

import chat_contracts
import flowchart_studio
import logo_revise
import plate_draw
import poster_studio

pytestmark = pytest.mark.integration


def test_the_named_brand_and_event_are_used():
    assert poster_studio.brand_named("Mavi Dalga adlı bir sörf okulu için logo çiz") == "Mavi Dalga"
    assert poster_studio.event_name("bahar şenliği afişi tasarla: 12 Nisan, saat 14:00") == "bahar şenliği"
    found = poster_studio.pattern_fields("bahar şenliği afişi: 12 Nisan, saat 14:00, merkez kampüs")
    assert "14:00" in found["date"] and "Nisan" in found["date"]


def test_a_column_chart_request_with_numbers_is_a_chart():
    said = "ocak 120, şubat 95, mart 180, nisan 160 satış verisinin sütun grafiğini çiz"
    assert chat_contracts.is_chart_generation_request(said, False)
    assert [v for _, v in chat_contracts.parse_chart_points(said)] == [120, 95, 180, 160]


def test_a_dimensioned_plate_is_drawn_from_its_numbers():
    plate = plate_draw.parse("80x50 mm, 6 mm kalınlığında, dört köşesinde 5 mm delik olan bir montaj plakası çiz")
    assert (plate["width"], plate["height"], plate["thickness"], plate["hole"], len(plate["holes"])) == (80, 50, 6, 5, 4)
    assert plate_draw.svg(plate).count("<circle") == 4 and plate_draw.dxf(plate).count("CIRCLE") == 4 and plate["assumed"]
    assert plate_draw.parse("80x50 piksel bir resim") is None


def test_a_logo_change_keeps_the_design(monkeypatch, tmp_path):
    monkeypatch.setattr(logo_revise, "_path", lambda file_id: tmp_path / f"{file_id}.json")
    spec = {"brand_name": "MAVİ DALGA", "archetype": "wave_pulse", "layout": "badge_showcase", "palette": "midnight_cyan"}
    logo_revise.save("img-gen-1", spec)
    history = [{"role": "assistant", "text": "![x](/api/assistant/media/img-gen-1.svg)"}]
    changed = logo_revise.revision("yazıyı büyüt", history, ["midnight_cyan"])
    assert changed == {**spec, "text_scale": 1.25} and logo_revise.revision("başka bir logo yap", history, []) is None
    assert 'font-size="100"' in logo_revise.scaled('<text x="1" font-size="80">A</text>', changed)


def test_a_flow_cannot_end_on_a_question():
    flow = {"steps": [{"id": "a", "type": "start", "label": "Başla"}, {"id": "b", "type": "end", "label": "Ödeme başarılı mı?"}], "edges": [{"from": "a", "to": "b"}]}
    assert flowchart_studio.question_ends(flow) == ["Ödeme başarılı mı?"]


def test_an_er_diagram_uses_the_named_tables_and_certain_relations():
    import er_diagram

    names = er_diagram.wanted("kullanıcı, sipariş, ürün ve ödeme tabloları için veritabanı ER diyagramı çiz")
    assert names == ["Kullanıcı", "Sipariş", "Ürün", "Ödeme"]
    relations = er_diagram.known_relations(names)
    assert ("Kullanıcı", "Sipariş", "1-N") in relations and ("Sipariş", "Ödeme", "1-N") in relations and ("Sipariş", "Ürün", "N-N") in relations
    drawn = er_diagram.svg({n: ["id"] for n in names}, relations)
    assert all(n in drawn for n in names) and "Ürününler" not in drawn
