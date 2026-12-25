"""Полный прогон агента A на настоящих письмах декабря 2026."""
import sys, pathlib, tempfile
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.tender_hunter.pipeline import run, qualify
from backend.services.store import Store
from backend.models.compliance import CompanyCapability

FIX = ROOT / "tests/fixtures/emails"
def b(n): return (FIX / n).read_text()

BC = "team@buildingconnected.com"
# Sunglass Hut пришёл пятью письмами по пакетам. Подменяем только строку пакета.
sun = b("bc_invite_sunglass.txt")
SUNGLASS = [
    (f"sun{i}", BC, "Bid Invite: Sunglass Hut - Sunrise, FL Project",
     sun.replace("Sunglass Hut - Sunrise, FL: Resilient Flooring",
                 f"Sunglass Hut - Sunrise, FL: {pk}"))
    for i, pk in enumerate(["Demolition", "Ceramic Tile", "Rubber Flooring",
                            "VCT", "Resilient Flooring"])
]

EMAILS = SUNGLASS + [
    ("sl1", BC, "Bid Invite: Forensic Firearms Test Area Renovation Project", b("bc_invite_sleiman.txt")),
    ("sl2", BC, "Bid Invite: Beach Restrooms Renovation Project",
     b("bc_invite_sleiman.txt").replace("Forensic Firearms Test Area Renovation", "Beach Restrooms Renovation")
                              .replace("9105 Northwest 25th Street, Doral, FL 33172", "Deerfield Beach, FL")
                              .replace("January 12, 2027", "January 19, 2027")),
    ("gu1", BC, "Gucci Perm = Town Center at Boca Raton -Boca Raton FL - S...", b("bc_message_gucci.txt")),
    ("gu2", BC, "Gucci Perm = Town Center at Boca Raton -Boca Raton FL - S...", b("bc_message_gucci.txt")),  # повтор
    ("cp1", "accounts@compass-app.com", "Bid Invitation: Citibank Tampa", b("compass_citibank.txt")),
    ("bn1", "noreply@bidnet.com", "New Solicitation", b("bidnet_solicitation.txt")),
    ("xx1", "stranger@nowhere.com", "Hi there", "random text with no meaning"),
]

ISP = CompanyCapability(as_of=date(2026,12,25), general_liability_each_occurrence=1_000_000,
                        workers_comp=False, florida_contractor_license=None,
                        counties=frozenset({"Miami-Dade","Broward","Palm Beach"}))

with tempfile.TemporaryDirectory() as d:
    store = Store(pathlib.Path(d)/"demo.db")
    st = run(EMAILS, store)
    print(f"ПРИНЯТО ПИСЕМ: {st.seen}")
    print(f"  новых объектов      : {st.created}")
    print(f"  легло к существующим: {st.matched}")
    print(f"  дубликатов отсеяно  : {st.duplicates}")
    print(f"  ушло человеку       : {st.review}")
    print()
    print("=" * 76)
    for row in qualify(store, ISP):
        p = row["project"]
        print(f"\n{p['name']}")
        print(f"  генподрядчик : {p['gc']}")
        print(f"  адрес        : {(p['address'] or '-')[:62]}")
        print(f"  округ        : {row['county'] or 'не определён'}")
        print(f"  пакетов      : {len(p['packages'])}")
        for pk in p["packages"]:
            print(f"      - {pk['name']:<24} закрытие {pk['bid_due'] or '-'}")
        print(f"  ВЕРДИКТ      : {row['verdict'][:110]}")
    print()
    print("=" * 76)
    q = store.pending_review()
    print(f"ОЧЕРЕДЬ НА РУЧНОЙ РАЗБОР: {len(q)}")
    for x in q:
        print(f"  #{x['id']} {x['reason'][:70]}")
    store.close()

# --- отчёт -----------------------------------------------------------------
from datetime import date as _d
from agents.tender_hunter.report import build, render_ru
with tempfile.TemporaryDirectory() as d2:
    st2 = Store(pathlib.Path(d2)/"r.db")
    run(EMAILS, st2)
    # имитируем сдвиг срока: Гэвин перенёс Gucci
    from agents.tender_hunter.parsers import ParsedEmail
    st2.ingest(ParsedEmail(kind="invite", platform="buildingconnected",
                           project="Gucci Perm - Town Center at Boca Raton - Boca Raton FL",
                           package="Resilient Flooring",
                           location="6000 Glades Road, Suite 1146, Boca Raton, FL 33431",
                           gc_company="Sachse Construction", bid_due=_d(2026,12,29)),
               external_id="gu3")
    st2.ingest(ParsedEmail(kind="invite", platform="buildingconnected",
                           project="Gucci Perm - Town Center at Boca Raton - Boca Raton FL",
                           package="Resilient Flooring",
                           location="6000 Glades Road, Suite 1146, Boca Raton, FL 33431",
                           gc_company="Sachse Construction", bid_due=_d(2027,1,9)),
               external_id="gu4")
    print()
    print(render_ru(build(st2, today=_d(2026,12,25))))
    st2.close()
