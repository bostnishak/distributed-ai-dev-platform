"""The analysis finds what is planted in the data, and does not find what is not there."""

import pytest

import data_report
import data_stats as ds

pytestmark = pytest.mark.integration


def _sales() -> str:
    rows = ["ay,sube,satis,reklam"]
    for i in range(12):
        for branch, base in (("Merkez", 400), ("Kampus", 250)):
            ads = 100 + 10 * i + (i % 3) * 4
            sold = base + 3 * ads + (i % 2) * 5 - (200 if (branch, i) == ("Kampus", 6) else 0)
            rows.append(f"2026-{i + 1:02d},{branch},{sold},{ads}")
    return "\n".join(rows)


def test_trend_difference_relation_and_outlier_are_found(tmp_path, monkeypatch):
    monkeypatch.setattr(data_report, "_save", lambda svg: "/m/x.svg" if svg.startswith("<svg") else pytest.fail("svg değil"))
    report, facts = data_report.measure(_sales(), "bu satış verisini analiz et, reklamın etkisini bul")
    assert "Merkez" in facts and "en düşük Kampus" in facts and "tesadüfle açıklanması zor" in facts
    assert "reklam ile satis" in facts or "satis ile reklam" in facts
    assert "2026-07 Kampus" in facts and "### Sınırlar" in report and report.count("![") == 2


def test_pure_noise_is_not_called_a_difference():
    assert ds.difference_p([10, 12, 11, 13, 9, 10], [11, 10, 12, 9, 13, 10]) > 0.5
    assert ds.difference_p([100, 101, 99, 102, 100], [10, 11, 9, 12, 10]) < 0.05
    steady = [(i, 100 + 5 * i + (i % 3)) for i in range(10)]
    assert ds.outliers(steady) == []


def test_a_relation_that_is_only_time_is_unmasked():
    time = [float(i) for i in range(20)]
    first = [2 * t + (1 if int(t) % 2 else -1) for t in time]
    second = [3 * t + (1 if int(t) % 4 < 2 else -1) for t in time]
    assert ds.fit(first, second)[2] > 0.98 and abs(ds.partial_correlation(first, second, time)) < 0.4


def test_numbers_dates_and_columns_are_read():
    assert ds.number("1.234,5") == 1234.5 and ds.number("x") is None
    assert ds.period("07.03.2026") == (2026, 3, 7) and ds.period("2026-3") == (2026, 3, 1)
    table = ds.describe([{"id": "1", "tarih": "2026-01", "sehir": "A", "tutar": "5"}, {"id": "2", "tarih": "2026-02", "sehir": "B", "tutar": "7"}])
    assert table.numeric == ["tutar"] and table.time == "tarih" and table.categories == ["sehir"]


def test_an_interpretation_with_an_invented_number_is_dropped():
    facts = "satis: 100 → 150 (%50 artış)."
    assert data_report.grounded("Satış %50 arttı, 100 düzeyinden 150 düzeyine.", facts)
    assert not data_report.grounded("Satış gelecek yıl 400 olur.", facts)


def test_only_analysis_requests_with_a_table_are_taken():
    assert data_report.wants("bu veriyi analiz et ve sonuca var", "a.csv")
    assert not data_report.wants("bar grafik çiz", "a.csv") and not data_report.wants("analiz et", "a.pdf")
    assert not data_report.wants("satışı tahmin et ve analiz et", "a.csv")


def test_the_cause_is_the_column_the_request_names():
    columns = ["satis_adedi", "ciro", "reklam_gideri", "sicaklik"]
    assert data_report.named_causes("reklamın satışa etkisini bul", columns) == ["reklam_gideri"]
    assert data_report.named_causes("sicaklikin etkisi ne", columns) == ["sicaklik"]
    assert data_report.named_causes("veriyi analiz et", columns) == []


def test_a_rounded_measurement_is_accepted_and_an_invented_number_is_not():
    facts = "Toplam %53,13 artış; Kampus %69,77; ciro 86.284"
    assert data_report.grounded("Satış %53 arttı, Kampus %69,8; ciro 86.284.", facts)
    assert not data_report.grounded("Satış %61 arttı.", facts) and not data_report.grounded("ciro 90.000 oldu", facts)
