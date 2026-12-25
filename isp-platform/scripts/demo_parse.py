"""Показ разбора: прогнать разборщики по настоящим письмам и вывести поля."""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.tender_hunter.parsers import route

CASES = [
    ("team@buildingconnected.com", "Bid Invite: Sunglass Hut - Sunrise, FL Project", "bc_invite_sunglass.txt"),
    ("team@buildingconnected.com", "Bid Invite: Forensic Firearms Test Area Renovation Project", "bc_invite_sleiman.txt"),
    ("team@buildingconnected.com", "Gucci Perm = Town Center at Boca Raton -Boca Raton FL - S...", "bc_message_gucci.txt"),
    ("accounts@compass-app.com", "Bid Invitation: Citibank Tampa - Chiller Replacement", "compass_citibank.txt"),
    ("noreply@bidnet.com", "City of San Luis Obispo Has Published a New Solicitation", "bidnet_solicitation.txt"),
    ("someone@unknown-gc.com", "Привет", "NONE"),
]

for sender, subject, fname in CASES:
    body = "" if fname == "NONE" else (ROOT/"tests/fixtures/emails"/fname).read_text()
    p = route(sender, subject, body)
    print("=" * 74)
    print(f"ИСТОЧНИК : {p.platform:18} ТИП: {p.kind:12} полнота: {p.confidence}")
    print(f"ПРОЕКТ   : {p.project}")
    print(f"ПАКЕТ    : {p.package}")
    print(f"ГЕНПОДР. : {p.gc_company}")
    print(f"КОНТАКТ  : {p.contact_name} | {p.contact_email} | {p.contact_phone}")
    print(f"АДРЕС    : {p.location}")
    print(f"ЗАКРЫТИЕ : {p.bid_due}")
    if p.rfp_url:     print(f"RFP      : {p.rfp_url[:60]}...")
    if p.attachments: print(f"ФАЙЛЫ    : {len(p.attachments)} шт.")
    if p.missing:     print(f"НЕ НАЙДЕНО: {', '.join(p.missing)}")
    if p.needs_review:print(f"НА РУЧНОЙ РАЗБОР: {p.exception_reason}")
