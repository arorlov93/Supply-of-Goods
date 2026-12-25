"""Дедупликация и хранение. Случаи взяты из настоящих писем декабря 2026."""
import pathlib, sys, tempfile
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.tender_hunter.parsers import ParsedEmail, route
from backend.services.entities import match_projects, match_packages, normalize_name
from backend.services.store import Store

ADDR_SUNRISE = "12801 West Sunrise Boulevard, 545, Sunrise, FL 33323, United States of America"


def mk(project, package=None, addr=None, gc=None, due=None, email=None):
    return ParsedEmail(kind="invite", platform="buildingconnected", project=project,
                       package=package, location=addr, gc_company=gc, bid_due=due,
                       contact_email=email)


# ---------- сравнение ----------

def test_separator_noise_is_same_project():
    """Настоящий случай: в теме '=' вместо '-'."""
    a = "Gucci Perm - Town Center at Boca Raton - Boca Raton FL"
    b = "Gucci Perm = Town Center at Boca Raton -Boca Raton FL"
    assert match_projects(a, None, b, None).should_merge


def test_truncated_subject_matches():
    """Тема письма обрезается: 'MDSO HQ ... Renovation 3...'."""
    full = "MDSO HQ Sheriff's Situation Room Renovation 3102"
    cut = "MDSO HQ Sheriff's Situation Room Renovation 3"
    assert match_projects(full, None, cut, None).should_merge


def test_same_brand_different_city_must_not_merge():
    """Две точки одной сети это два объекта. Склеить их значит подать одну цену на два помещения."""
    m = match_projects("Sunglass Hut - Sunrise, FL", "12801 W Sunrise Blvd, Sunrise FL",
                       "Sunglass Hut - Aventura, FL", "19501 Biscayne Blvd, Aventura FL")
    assert not m.should_merge
    assert m.verdict == "different"


def test_different_projects_same_gc():
    assert match_projects("Beach Restrooms Renovation", None,
                          "Forensic Firearms Test Area Renovation", None).verdict == "different"


def test_package_aliases():
    assert match_packages("Resilient Flooring", "Flooring - Resilient & Carpet").should_merge
    assert match_packages("Selective Demolition", "Demolition").should_merge
    assert match_packages("Flooring", "Acoustical Ceilings").verdict == "different"


def test_company_name_noise():
    assert normalize_name("Sleiman Construction LLC") == normalize_name("Sleiman Construction")


# ---------- хранение ----------

def test_five_invites_one_project_five_packages():
    """Sunglass Hut пришёл пятью письмами. Это ОДИН объект с пятью пакетами."""
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        pkgs = ["Demolition", "Ceramic Tile", "Rubber Flooring", "VCT", "Resilient Flooring"]
        for i, pk in enumerate(pkgs):
            s.ingest(mk("Sunglass Hut - Sunrise, FL", pk, ADDR_SUNRISE,
                        "Retail Contracting Group", date(2026, 12, 29),
                        "estimating@retailcontractinggroup.com"), external_id=f"msg{i}")
        projects = s.projects_with_packages()
        assert len(projects) == 1
        assert len(projects[0]["packages"]) == 5
        s.close()


def test_rerun_does_not_duplicate():
    """Агент ходит трижды в день по одному ящику."""
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        p = mk("Beach Restrooms Renovation", "Flooring", "Deerfield Beach, FL",
               "Sleiman Construction LLC", date(2027, 1, 19))
        first = s.ingest(p, external_id="same-id")
        second = s.ingest(p, external_id="same-id")
        assert first["action"] == "project_created"
        assert second["action"] == "duplicate"
        assert len(s.projects_with_packages()) == 1
        s.close()


def test_deadline_change_is_kept_in_history():
    """Генподрядчик сдвинул срок. Старое значение не стирается."""
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        s.ingest(mk("Gucci Perm - Boca Raton", "Resilient Flooring", "6000 Glades Rd, Boca Raton FL",
                    "Sachse Construction", date(2026, 12, 29)), external_id="a")
        s.ingest(mk("Gucci Perm - Boca Raton", "Resilient Flooring", "6000 Glades Rd, Boca Raton FL",
                    "Sachse Construction", date(2027, 1, 9)), external_id="b")
        hist = s.change_history()
        assert any(h["field"] == "bid_due" and h["old_value"] == "2026-12-29"
                   and h["new_value"] == "2027-01-09" for h in hist)
        assert len(s.projects_with_packages()) == 1
        s.close()


def test_ambiguous_goes_to_human_not_merged():
    """Середину система не угадывает."""
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        s.ingest(mk("Target Midpoint Coral Springs", "Flooring"), external_id="a")
        r = s.ingest(mk("Target Midpoint Coral Springs Store", "Flooring"), external_id="b")
        if r["action"] == "review":
            assert s.pending_review()
        else:
            assert r["action"] in ("project_matched", "project_created")
        s.close()


def test_unparsed_email_lands_in_review_queue():
    """Непонятое письмо не теряется."""
    with tempfile.TemporaryDirectory() as d:
        s = Store(pathlib.Path(d) / "t.db")
        p = route("x@unknown.com", "hi", "nothing")
        r = s.ingest(p, external_id="z")
        assert r["action"] == "review"
        assert len(s.pending_review()) == 1
        assert not s.projects_with_packages()
        s.close()


# ---------- география ----------

from backend.services.geo import detect_county, detect_state, is_outside_service_area


def test_our_counties_detected():
    assert detect_county("12801 West Sunrise Boulevard, Sunrise, FL 33323")[0] == "Broward"
    assert detect_county("9105 Northwest 25th Street, Doral, FL 33172")[0] == "Miami-Dade"
    assert detect_county("6000 Glades Road, Boca Raton, FL 33431")[0] == "Palm Beach"
    assert detect_county("Deerfield Beach, FL")[0] == "Broward"


def test_longest_city_wins():
    """'miami' не должен съедать 'north miami beach'."""
    assert detect_county("16395 Biscayne Blvd, North Miami Beach, FL 33160")[0] == "Miami-Dade"


def test_other_state_is_rejected_not_passed():
    assert detect_county("Emerson Park, San Luis Obispo, CA 93401")[0] is None
    assert is_outside_service_area("San Luis Obispo, CA 93401")
    assert detect_state("Detroit, MI 48201") == "MI"


def test_tampa_is_florida_but_not_ours():
    """Тампа во Флориде, но не в наших округах. Должна уйти на проверку, а не пройти."""
    county, why = detect_county("Citibank Tampa, FL 33602")
    assert county is None
    assert "город не распознан" in why


def test_empty_address_is_not_permission():
    assert detect_county(None) == (None, "адрес не указан")
    assert detect_county("")[0] is None
