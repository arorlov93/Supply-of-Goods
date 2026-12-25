"""Конвейер агента A: письмо -> разбор -> дедупликация -> база -> отчёт."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from backend.models.compliance import CompanyCapability, check_eligibility
from backend.services.geo import detect_county, is_outside_service_area
from backend.services.store import Store
from .parsers import route


@dataclass
class IngestStats:
    seen: int = 0
    created: int = 0
    matched: int = 0
    duplicates: int = 0
    review: int = 0


def run(emails, store: Store, capability: CompanyCapability | None = None) -> IngestStats:
    """emails: последовательность (external_id, sender, subject, body)."""
    st = IngestStats()
    for external_id, sender, subject, body in emails:
        st.seen += 1
        parsed = route(sender, subject, body)
        res = store.ingest(parsed, external_id=external_id, subject=subject)
        a = res["action"]
        if a == "project_created":
            st.created += 1
        elif a == "project_matched":
            st.matched += 1
        elif a == "duplicate":
            st.duplicates += 1
        elif a == "review":
            st.review += 1
    return st


def qualify(store: Store, capability: CompanyCapability) -> list[dict]:
    """Прогнать объекты через ворота допуска."""
    out = []
    for p in store.projects_with_packages():
        scope = " ".join(x["name"] for x in p["packages"])
        county, why = detect_county(p["address"])
        if county is None:
            # География не установлена. Это причина спросить, а не разрешение.
            out.append({
                "project": p, "county": None, "geo_reason": why,
                "eligibility": None,
                "verdict": f"НА ПРОВЕРКУ: география не подтверждена ({why})",
            })
            continue
        r = check_eligibility(capability, county=county, scope_text=scope,
                              requires_workers_comp=True)
        out.append({"project": p, "county": county, "geo_reason": why,
                    "eligibility": r, "verdict": r.summary_ru})
    return out
