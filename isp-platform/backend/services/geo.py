"""Определение округа по адресу.

Отдельный модуль, потому что ошибка здесь дороже всего остального: объект
вне наших округов, прошедший как «подаёмся», отправляет нас считать работу
в другом штате.

Правило: **неизвестная география это не разрешение, а причина спросить.**
Если округ не определён, функция возвращает None, и вызывающий обязан
трактовать это как «проверить руками», а не как «всё в порядке».
"""

from __future__ import annotations

import re

COUNTY_BY_CITY: dict[str, str] = {}

_MIAMI_DADE = (
    "miami", "miami beach", "north miami", "north miami beach", "doral",
    "hialeah", "hialeah gardens", "aventura", "coral gables", "kendall",
    "homestead", "medley", "opa-locka", "miami gardens", "miami lakes",
    "sunny isles", "key biscayne", "pinecrest", "cutler bay", "sweetwater",
    "west miami", "palmetto bay", "south miami", "bal harbour", "surfside",
)
_BROWARD = (
    "fort lauderdale", "hollywood", "pembroke pines", "coral springs",
    "miramar", "sunrise", "plantation", "davie", "weston", "deerfield beach",
    "pompano beach", "tamarac", "lauderhill", "margate", "coconut creek",
    "oakland park", "hallandale", "dania beach", "cooper city", "parkland",
)
_PALM_BEACH = (
    "west palm beach", "palm beach", "boca raton", "boynton beach",
    "delray beach", "jupiter", "wellington", "royal palm beach",
    "palm beach gardens", "lake worth", "greenacres", "riviera beach",
)

for _c in _MIAMI_DADE:
    COUNTY_BY_CITY[_c] = "Miami-Dade"
for _c in _BROWARD:
    COUNTY_BY_CITY[_c] = "Broward"
for _c in _PALM_BEACH:
    COUNTY_BY_CITY[_c] = "Palm Beach"

_STATE_RE = re.compile(r",\s*([A-Z]{2})\b|\b([A-Z]{2})\s+\d{5}")


def detect_state(address: str | None) -> str | None:
    """Код штата из адреса, если он там есть."""
    if not address:
        return None
    m = _STATE_RE.search(address)
    if not m:
        return None
    return m.group(1) or m.group(2)


def detect_county(address: str | None) -> tuple[str | None, str]:
    """Вернуть (округ, объяснение).

    Округ None означает «не определён». Это не то же самое, что «не наш».
    """
    if not address:
        return None, "адрес не указан"

    low = address.lower()
    state = detect_state(address)

    if state and state != "FL":
        return None, f"штат {state}, не Флорида"

    # Сначала длинные названия, иначе "miami" съест "north miami beach"
    for city in sorted(COUNTY_BY_CITY, key=len, reverse=True):
        if re.search(rf"\b{re.escape(city)}\b", low):
            return COUNTY_BY_CITY[city], f"город {city}"

    for county in ("miami-dade", "broward", "palm beach"):
        if county in low:
            return county.title().replace("Miami-Dade", "Miami-Dade"), "округ в адресе"

    if state == "FL":
        return None, "Флорида, но город не распознан"
    return None, "география не распознана"


def is_outside_service_area(address: str | None) -> bool:
    """Твёрдое «не наш округ»: штат известен и это не Флорида."""
    state = detect_state(address)
    return bool(state and state != "FL")
