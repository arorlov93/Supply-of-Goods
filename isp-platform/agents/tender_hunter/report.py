"""Отчёт агента A.

Отчёт существует, чтобы по нему принимали решения, а не чтобы отчитаться.
Отсюда три правила.

Сортировка по сроку, а не по дате находки. Торги с закрытием послезавтра
важнее находки, сделанной минуту назад.

Остаток считается в **рабочих** днях. «Осталось 3 дня» в пятницу и во
вторник это разные вещи, и в пятницу это значит «один день».

То, чего система не решила, стоит в отчёте первым, а не теряется в конце.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from backend.services.geo import detect_county
from backend.services.store import Store


def working_days_until(target: date, today: date | None = None) -> int:
    """Рабочих дней между сегодня и датой. Отрицательное значит срок прошёл."""
    today = today or date.today()
    if target < today:
        return -working_days_until(today, target)
    days, cur = 0, today
    while cur < target:
        cur += timedelta(days=1)
        if cur.weekday() < 5:
            days += 1
    return days


def urgency(days: int | None) -> str:
    if days is None:
        return "срок неизвестен"
    if days < 0:
        return "СРОК ПРОШЁЛ"
    if days == 0:
        return "СЕГОДНЯ"
    if days == 1:
        return "ЗАВТРА"
    if days <= 3:
        return f"{days} раб. дня"
    return f"{days} раб. дней"


@dataclass
class ReportLine:
    project: str
    gc: str | None
    county: str | None
    packages: list[str]
    due: date | None
    days_left: int | None

    @property
    def sort_key(self):
        return (self.days_left if self.days_left is not None else 9999, self.project)


def build(store: Store, today: date | None = None) -> dict:
    today = today or date.today()
    lines: list[ReportLine] = []
    for p in store.projects_with_packages():
        due = None
        for pk in p["packages"]:
            if pk["bid_due"]:
                d = date.fromisoformat(pk["bid_due"])
                due = d if due is None or d < due else due
        county, _ = detect_county(p["address"])
        lines.append(ReportLine(
            project=p["name"], gc=p["gc"], county=county,
            packages=[x["name"] for x in p["packages"]],
            due=due,
            days_left=working_days_until(due, today) if due else None,
        ))
    lines.sort(key=lambda x: x.sort_key)
    return {
        "today": today,
        "lines": lines,
        "review": store.pending_review(),
        "changes": store.change_history(),
    }


def render_ru(rep: dict) -> str:
    """Текстовый отчёт по-русски."""
    out: list[str] = []
    today = rep["today"]
    out.append(f"ОТЧЁТ АГЕНТА A на {today.strftime('%d.%m.%Y')}")
    out.append("")

    if rep["review"]:
        out.append(f"ТРЕБУЕТ ТВОЕГО РЕШЕНИЯ: {len(rep['review'])}")
        for r in rep["review"]:
            out.append(f"  #{r['id']}  {r['reason']}")
        out.append("")

    if rep["changes"]:
        out.append("ИЗМЕНЕНИЯ С ПРОШЛОГО ПРОГОНА:")
        for c in rep["changes"]:
            out.append(f"  {c['entity']} #{c['entity_id']}: {c['field']} "
                       f"было {c['old_value']} стало {c['new_value']}")
        out.append("")

    hot = [l for l in rep["lines"] if l.days_left is not None and 0 <= l.days_left <= 3]
    if hot:
        out.append("ГОРИТ:")
        for l in hot:
            out.append(f"  {urgency(l.days_left):<12} {l.project}  ({l.due})")
        out.append("")

    out.append("ВСЕ ОБЪЕКТЫ ПО СРОКУ:")
    for l in rep["lines"]:
        due = l.due.strftime("%d.%m") if l.due else "    -"
        out.append(f"  {due}  {urgency(l.days_left):<13} {l.project[:44]}")
        out.append(f"              {l.gc or '-'} | {l.county or 'округ не определён'} "
                   f"| пакетов {len(l.packages)}")
    return "\n".join(out)
