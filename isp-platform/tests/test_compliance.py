"""Проверка ворот допуска. Случаи взяты из реальных объектов декабря 2026."""
from datetime import date
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from backend.models.compliance import (
    Blocker, CompanyCapability, check_eligibility,
)

# Фактическое состояние компании на 25.12.2026. Ничего не придумано:
# GL на миллион подтверждён, полиса на работников нет, лицензии нет.
ISP_TODAY = CompanyCapability(
    as_of=date(2026, 12, 25),
    general_liability_each_occurrence=1_000_000,
    workers_comp=False,
    florida_contractor_license=None,
    bondable=False,
    counties=frozenset({"Miami-Dade", "Broward", "Palm Beach"}),
    crews_available=0,
)


def test_gucci_blocked_by_workers_comp():
    """Gucci Perm: Sachse требует сертификаты через myCOI за 48 часов."""
    r = check_eligibility(
        ISP_TODAY, county="Palm Beach",
        scope_text="Resilient flooring and acoustical ceilings",
        requires_workers_comp=True,
    )
    assert not r.eligible
    assert Blocker.NO_WORKERS_COMP in r.blockers
    assert Blocker.OUT_OF_TERRITORY not in r.blockers


def test_citibank_tampa_out_of_territory():
    """Citibank Tampa: вне наших округов, отказ без разбора."""
    r = check_eligibility(
        ISP_TODAY, county="Hillsborough",
        scope_text="Drywall and ceilings",
        requires_workers_comp=False,
    )
    assert Blocker.OUT_OF_TERRITORY in r.blockers


def test_vericon_eifs_excluded_scope():
    """Vericon звал на EIFS. Это не наша работа."""
    r = check_eligibility(
        ISP_TODAY, county="Broward",
        scope_text="EIFS and exterior stucco at bank branch",
        requires_workers_comp=False,
    )
    assert Blocker.EXCLUDED_SCOPE in r.blockers


def test_license_warning_always_present():
    """Пока лицензии нет, предупреждение о запрещённых словах обязано быть."""
    r = check_eligibility(
        ISP_TODAY, county="Miami-Dade",
        scope_text="Interior painting",
        requires_workers_comp=False,
    )
    assert any("licensed" in w for w in r.warnings)


def test_clean_pass_when_capability_filled():
    """Если полис появится и бригада будет, те же торги проходят."""
    future = CompanyCapability(
        as_of=date(2027, 1, 15),
        general_liability_each_occurrence=1_000_000,
        workers_comp=True,
        florida_contractor_license=None,
        counties=frozenset({"Miami-Dade", "Broward", "Palm Beach"}),
        crews_available=2,
    )
    r = check_eligibility(
        future, county="Broward",
        scope_text="Resilient flooring and carpet",
        requires_workers_comp=True, starts_within_days=30,
    )
    assert r.eligible
    assert not r.blockers
