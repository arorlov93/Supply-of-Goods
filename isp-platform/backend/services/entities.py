"""Разрешение сущностей: что считать одним объектом, а что разными.

Задача не в том, чтобы склеить похожее. Задача в том, чтобы **не склеить
разное**. Два магазина Sunglass Hut в разных городах это два объекта, и
если система их сольёт, мы подадим одну цену на два разных помещения.

Поэтому решение принимается в три полосы:

* совпадение уверенное      -> объединяем;
* совпадение сомнительное   -> отправляем человеку, ничего не трогаем;
* совпадения нет            -> заводим новый объект.

Середина не угадывается. Промпт требует именно этого: ambiguous matches
must be sent to human review instead of automatically merged.

Иерархия, которую нельзя путать:

    Project            объект, например Sunglass Hut в Санрайзе
      BidPackage       пакет работ, например Resilient Flooring
        Invitation     приглашение по пакету, одно письмо
    SourcePublication  письмо или страница, откуда мы это узнали
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

#: Выше этого считаем одним объектом без вопросов.
AUTO_MERGE = 0.92
#: Ниже этого считаем разными объектами.
DEFINITELY_DIFFERENT = 0.75

#: Слова, которые ничего не говорят об объекте и мешают сравнению.
_NOISE = {
    "project", "renovation", "remodel", "perm", "permanent", "phase",
    "the", "and", "at", "of", "in", "fl", "florida", "llc", "inc", "corp",
    "store", "suite", "ste",
}

_US_STATE = re.compile(r"\b[A-Z]{2}\b")


def normalize_name(name: str | None) -> str:
    """Привести название к сравнимому виду.

    Убираем разделители и регистр, но **не убираем город**: он и отличает
    один магазин сети от другого.
    """
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", name)
    s = s.lower()
    s = re.sub(r"[^a-z0-9#\s]+", " ", s)       # дефис, равно, запятая, точка
    s = re.sub(r"\s+", " ", s).strip()
    words = [w for w in s.split() if w not in _NOISE]
    return " ".join(words)


def normalize_package(name: str | None) -> str:
    """Пакеты называют по-разному: Resilient Flooring и Flooring - Resilient & Carpet."""
    s = normalize_name(name)
    s = s.replace("selective demolition", "demolition")
    s = s.replace("acoustical ceilings", "acoustical ceiling")
    s = s.replace("resilient carpet", "resilient")
    return s


def normalize_address(addr: str | None) -> str:
    if not addr:
        return ""
    s = addr.lower()
    s = re.sub(r"united states of america|usa|united states", "", s)
    s = re.sub(r"\b(street|st|avenue|ave|boulevard|blvd|road|rd|drive|dr|"
               r"northwest|nw|northeast|ne|southwest|sw|southeast|se|north|n|"
               r"south|s|east|e|west|w)\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _token_overlap(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


@dataclass
class MatchResult:
    """Чем закончилось сравнение двух объектов."""

    score: float
    verdict: str          # merge | review | different
    reason: str

    @property
    def should_merge(self) -> bool:
        return self.verdict == "merge"

    @property
    def needs_human(self) -> bool:
        return self.verdict == "review"


def match_projects(
    name_a: str | None, addr_a: str | None,
    name_b: str | None, addr_b: str | None,
) -> MatchResult:
    """Сравнить два объекта.

    Адрес сильнее названия. Если адреса совпали, объект один, как бы ни
    расходились названия. Если адреса разные и оба известны, объект разный,
    как бы ни совпадали названия.
    """
    na, nb = normalize_name(name_a), normalize_name(name_b)
    aa, ab = normalize_address(addr_a), normalize_address(addr_b)

    if aa and ab:
        addr_score = max(_ratio(aa, ab), _token_overlap(aa, ab))
        if addr_score >= AUTO_MERGE:
            return MatchResult(1.0, "merge", "адреса совпадают")
        if addr_score < DEFINITELY_DIFFERENT:
            return MatchResult(0.0, "different", "адреса разные")

    if not na or not nb:
        return MatchResult(0.0, "different", "нечего сравнивать")

    # Обрезанная тема письма: "MDSO HQ ... Renovation 3..." против полного
    if na.startswith(nb[:max(12, len(nb) - 6)]) or nb.startswith(na[:max(12, len(na) - 6)]):
        return MatchResult(0.95, "merge", "одно название, одно обрезано")

    score = max(_ratio(na, nb), _token_overlap(na, nb) * 0.95)
    if score >= AUTO_MERGE:
        return MatchResult(round(score, 3), "merge", "названия совпадают")
    if score >= DEFINITELY_DIFFERENT:
        return MatchResult(round(score, 3), "review",
                           "названия похожи, но не настолько, чтобы решать за человека")
    return MatchResult(round(score, 3), "different", "названия разные")


def match_packages(a: str | None, b: str | None) -> MatchResult:
    """Сравнить пакеты внутри одного объекта."""
    pa, pb = normalize_package(a), normalize_package(b)
    if not pa or not pb:
        return MatchResult(0.0, "different", "пакет не назван")
    if pa == pb:
        return MatchResult(1.0, "merge", "пакет тот же")
    score = max(_ratio(pa, pb), _token_overlap(pa, pb) * 0.95)
    if score >= AUTO_MERGE:
        return MatchResult(round(score, 3), "merge", "пакет тот же, назван иначе")
    if score >= DEFINITELY_DIFFERENT:
        return MatchResult(round(score, 3), "review", "пакеты похожи")
    return MatchResult(round(score, 3), "different", "разные пакеты")


def company_key(name: str | None) -> str:
    """Ключ генподрядчика. Sleiman Construction LLC и Sleiman Construction это одно."""
    return normalize_name(name)
