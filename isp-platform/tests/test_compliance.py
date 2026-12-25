"""Ворота допуска. Правило владельца: проходим везде, кроме объектов,
где лицензию требуют от самого субподрядчика."""
from datetime import date
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend.models.compliance import (
    Blocker, PreAwardItem, CompanyCapability, check_eligibility,
    license_required_of_sub,
)

ISP = CompanyCapability(
    as_of=date(2026, 12, 25),
    general_liability_each_occurrence=1_000_000,
    workers_comp=False,
    florida_contractor_license=None,
    counties=frozenset({"Miami-Dade", "Broward", "Palm Beach"}),
)


def test_gucci_passes_insurance_goes_to_checklist():
    """Gucci: страховка не мешает подаче, попадает в список к подписанию."""
    r = check_eligibility(
        ISP, county="Palm Beach",
        scope_text="Resilient flooring and acoustical ceilings",
        document_text="Trade Partner shall provide certificate of insurance via myCOI",
        requires_workers_comp=True, requires_prequalification=True,
    )
    assert r.eligible
    assert not r.blockers
    assert PreAwardItem.WORKERS_COMP in r.pre_award
    assert PreAwardItem.PREQUALIFICATION_FORM in r.pre_award


def test_license_demanded_of_sub_blocks():
    """Если лицензию требуют от нас, это единственный настоящий блокиратор."""
    r = check_eligibility(
        ISP, county="Miami-Dade", scope_text="Interior painting",
        document_text="Subcontractor must be licensed in the State of Florida. DBPR license required.",
    )
    assert not r.eligible
    assert Blocker.LICENSE_REQUIRED_OF_SUB in r.blockers


def test_work_under_gc_permit_does_not_block():
    """Шаблонные слова про лицензии не блокируют, если работаем под их разрешением."""
    r = check_eligibility(
        ISP, county="Broward", scope_text="Drywall and Level 5 finish",
        document_text="All work performed under the general contractor's permit. "
                      "Licensed trades where required by code.",
    )
    assert r.eligible


def test_out_of_territory_blocks():
    r = check_eligibility(ISP, county="Hillsborough", scope_text="Drywall and ceilings")
    assert Blocker.OUT_OF_TERRITORY in r.blockers


def test_excluded_scope_blocks():
    r = check_eligibility(ISP, county="Broward", scope_text="EIFS and exterior stucco")
    assert Blocker.EXCLUDED_SCOPE in r.blockers


def test_license_detector_both_directions():
    assert license_required_of_sub("Bidder must hold a valid contractor's license")
    assert license_required_of_sub("Certificate of Competency required")
    assert not license_required_of_sub("Work proceeds under the GC's permit")
    assert not license_required_of_sub("Install resilient flooring per plans")


def test_summary_is_readable():
    r = check_eligibility(ISP, county="Palm Beach", scope_text="Carpet installation",
                          requires_workers_comp=True)
    assert r.summary_ru.startswith("Подаёмся")
