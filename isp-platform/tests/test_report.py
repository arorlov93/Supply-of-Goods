import pathlib, sys, tempfile
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.tender_hunter.report import working_days_until, urgency, build, render_ru
from agents.tender_hunter.parsers import ParsedEmail
from backend.services.store import Store


def test_working_days_skip_weekend():
    """Пятница 25.12 -> вторник 29.12 это два рабочих дня, а не четыре."""
    assert working_days_until(date(2026, 12, 29), date(2026, 12, 25)) == 2
    assert working_days_until(date(2026, 12, 28), date(2026, 12, 25)) == 1
    assert working_days_until(date(2026, 12, 26), date(2026, 12, 25)) == 0  # суббота


def test_past_deadline_is_negative():
    assert working_days_until(date(2026, 12, 20), date(2026, 12, 25)) < 0
    assert urgency(-3) == "СРОК ПРОШЁЛ"


def test_report_sorted_by_deadline_not_by_discovery():
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        s.ingest(ParsedEmail(kind="invite", platform="bc", project="Поздний объект",
                             package="Flooring", location="Doral, FL",
                             bid_due=date(2027, 1, 21)), external_id="1")
        s.ingest(ParsedEmail(kind="invite", platform="bc", project="Срочный объект",
                             package="Flooring", location="Sunrise, FL",
                             bid_due=date(2026, 12, 29)), external_id="2")
        rep = build(s, today=date(2026, 12, 25))
        assert rep["lines"][0].project == "Срочный объект"
        txt = render_ru(rep)
        assert "ГОРИТ:" in txt
        assert "Срочный объект" in txt.split("ВСЕ ОБЪЕКТЫ")[0]
        s.close()


def test_review_queue_is_first_in_report():
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        s.ingest(ParsedEmail(kind="unknown", platform="unknown",
                             exception_reason="не разобрано"), external_id="x")
        txt = render_ru(build(s, today=date(2026, 12, 25)))
        assert txt.index("ТРЕБУЕТ ТВОЕГО РЕШЕНИЯ") < txt.index("ВСЕ ОБЪЕКТЫ")
        s.close()
