"""Разборщики писем. Образцы это настоящие письма из ящика за декабрь 2026."""
import pathlib, sys
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.tender_hunter.parsers import route, parse_long_date

FIX = ROOT / "tests/fixtures/emails"
def body(n): return (FIX / n).read_text()


def test_bc_invite_full_extraction():
    p = route("team@buildingconnected.com", "Bid Invite: Sunglass Hut", body("bc_invite_sunglass.txt"))
    assert p.platform == "buildingconnected" and p.kind == "invite"
    assert p.project == "Sunglass Hut - Sunrise, FL"
    assert p.package == "Resilient Flooring"
    assert p.gc_company == "Retail Contracting Group"
    assert p.contact_email == "estimating@retailcontractinggroup.com"
    assert p.bid_due == date(2026, 12, 29)
    assert p.rfp_url.startswith("https://app.buildingconnected.com/goto/")
    assert p.confidence == 1.0
    assert not p.needs_review


def test_bc_invite_phone_with_extension():
    p = route("team@buildingconnected.com", "Bid Invite", body("bc_invite_sleiman.txt"))
    assert p.contact_email == "ujwal@sleimanc.com"
    assert "ext. 101" in p.contact_phone
    assert p.bid_due == date(2027, 1, 12)


def test_bc_message_numeric_date_and_attachments():
    """Сообщение, а не приглашение. Срок в формате 12/29/2026, два вложения."""
    p = route("team@buildingconnected.com", "Scope Sheets", body("bc_message_gucci.txt"))
    assert p.kind == "message"
    assert p.gc_company == "Sachse Construction"
    assert p.contact_email == "gbrown@sachse.net"
    assert p.bid_due == date(2026, 12, 29)
    assert len(p.attachments) == 2
    assert "Boca Raton" in p.location


def test_compass_invite():
    p = route("accounts@compass-app.com", "Bid Invitation", body("compass_citibank.txt"))
    assert p.platform == "compass"
    assert p.package == "Drywall & Ceilings"
    assert p.gc_company.startswith("Shimizu")


def test_bidnet_solicitation_org():
    p = route("noreply@bidnet.com", "New Solicitation", body("bidnet_solicitation.txt"))
    assert p.platform == "bidnet" and p.kind == "solicitation"
    assert p.project == "Emerson Park Amenity Upgrades"
    assert p.package == "Solicitation 2000514"
    assert p.gc_company == "City of San Luis Obispo"


def test_unknown_goes_to_review_not_to_bin():
    """Главное правило: непонятое письмо не теряется."""
    p = route("someone@unknown.com", "Hello", "nothing useful here")
    assert p.kind == "unknown"
    assert p.needs_review
    assert p.exception_reason


def test_direct_estimator_email_is_caught():
    txt = "Invitation to bid on our project. Bid due January 20, 2027. Scope sheet attached."
    p = route("bob@somegc.com", "ITB: Office fit-out", txt)
    assert p.platform == "direct"
    assert p.bid_due == date(2027, 1, 20)
    assert p.needs_review  # прямые письма всегда просим проверить глазами


def test_date_parser_both_formats():
    assert parse_long_date("bids are due December 29, 2026") == date(2026, 12, 29)
    assert parse_long_date("bids are due 12/29/2026 at 10:00 AM") == date(2026, 12, 29)
    assert parse_long_date("no date here") is None
