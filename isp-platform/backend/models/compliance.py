"""Допуск компании к работе.

Решение владельца от 25.12.2026, положено в основу этого модуля:
**компания проходит везде, кроме объектов, где лицензию требуют от самого
субподрядчика.** Страховка, сертификаты и бонд это не препятствия, а то,
что предоставляется по требованию до подписания договора.

Поэтому модуль делит требования на две разные вещи:

* BLOCKER   - подаваться нельзя, мы не пройдём;
* PRE_AWARD - подаваться можно, но к подписанию это должно быть готово.

Страховые позиции живут во второй группе и в отчётах не выпячиваются.
Они попадают в чек-лист перед подписанием, а не в причину отказа.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from datetime import date


class Blocker(str, enum.Enum):
    """Причины не подаваться вообще. Их мало, и это намеренно."""

    LICENSE_REQUIRED_OF_SUB = "LICENSE_REQUIRED_OF_SUB"
    OUT_OF_TERRITORY = "OUT_OF_TERRITORY"
    EXCLUDED_SCOPE = "EXCLUDED_SCOPE"
    BELOW_MIN_VALUE = "BELOW_MIN_VALUE"
    ABOVE_MAX_VALUE = "ABOVE_MAX_VALUE"


BLOCKER_TEXT: dict[Blocker, str] = {
    Blocker.LICENSE_REQUIRED_OF_SUB: (
        "Объект требует лицензию подрядчика от самого субподрядчика, "
        "а не работу под разрешением генподрядчика."
    ),
    Blocker.OUT_OF_TERRITORY: "Объект вне Майами-Дейд, Бровард и Палм-Бич.",
    Blocker.EXCLUDED_SCOPE: "Пакет состоит из работ, которые мы не выполняем.",
    Blocker.BELOW_MIN_VALUE: "Объект меньше минимальной суммы, которую мы берём.",
    Blocker.ABOVE_MAX_VALUE: "Объект больше суммы, которую владелец разрешил без него.",
}


class PreAwardItem(str, enum.Enum):
    """Что подготовить к подписанию. Подаче не мешает."""

    WORKERS_COMP = "WORKERS_COMP"
    COI_ADDITIONAL_INSURED = "COI_ADDITIONAL_INSURED"
    UMBRELLA = "UMBRELLA"
    PAYMENT_PERFORMANCE_BOND = "PAYMENT_PERFORMANCE_BOND"
    PREQUALIFICATION_FORM = "PREQUALIFICATION_FORM"
    W9 = "W9"


PRE_AWARD_TEXT: dict[PreAwardItem, str] = {
    PreAwardItem.WORKERS_COMP: "Полис страхования работников",
    PreAwardItem.COI_ADDITIONAL_INSURED: (
        "Сертификат страхования с additional insured, primary and "
        "non-contributory и отказом от суброгации"
    ),
    PreAwardItem.UMBRELLA: "Зонтичный полис",
    PreAwardItem.PAYMENT_PERFORMANCE_BOND: "Payment and performance bond",
    PreAwardItem.PREQUALIFICATION_FORM: "Анкета преквалификации генподрядчика",
    PreAwardItem.W9: "W-9",
}


#: Формулировки, по которым лицензию требуют именно от субподрядчика.
#: Работа под разрешением генподрядчика такими словами не описывается.
_LICENSE_OF_SUB = (
    r"subcontractor\s+must\s+(be\s+)?licens",
    r"must\s+hold\s+a\s+(valid\s+)?(state\s+)?(certified\s+|registered\s+)?contractor'?s?\s+licen",
    r"licensed\s+in\s+the\s+state\s+of\s+florida",
    r"(cbc|cgc|crc)\s*#",
    r"proof\s+of\s+(contractor'?s?\s+)?licen[sc]e\s+required",
    r"dbpr\s+licen",
    r"certificate\s+of\s+competency",
    r"specialty\s+(contractor\s+)?licen[sc]e\s+required",
)

#: Формулировки, которые наоборот подтверждают, что лицензия не нужна.
_UNDER_GC_PERMIT = (
    r"under\s+(the\s+)?(general\s+contractor'?s?|gc'?s?|our)\s+permit",
    r"permit\s+by\s+(the\s+)?(gc|general\s+contractor|owner)",
    r"no\s+licen[sc]e\s+required",
)


def license_required_of_sub(text: str) -> bool:
    """Требует ли документ лицензию от нас, а не от генподрядчика.

    Проверка намеренно консервативна в обе стороны: явное упоминание работы
    под разрешением генподрядчика перевешивает общие слова про лицензии,
    потому что в приглашениях такие слова часто стоят шаблонно.
    """
    low = text.lower()
    if any(re.search(p, low) for p in _UNDER_GC_PERMIT):
        return False
    return any(re.search(p, low) for p in _LICENSE_OF_SUB)


@dataclass(frozen=True)
class CompanyCapability:
    """Что компания имеет на заданную дату. Пустое поле значит «нет данных»."""

    as_of: date
    general_liability_each_occurrence: int | None = None
    umbrella_limit: int | None = None
    workers_comp: bool = False
    florida_contractor_license: str | None = None
    counties: frozenset[str] = frozenset()
    crews_available: int = 0
    min_project_value: int | None = None
    max_project_value_without_owner: int | None = None


@dataclass
class EligibilityResult:
    """Итог проверки. Блокираторы отдельно, подготовка к подписанию отдельно."""

    eligible: bool
    blockers: list[Blocker] = field(default_factory=list)
    pre_award: list[PreAwardItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def summary_ru(self) -> str:
        if not self.eligible:
            return "Не подаёмся: " + "; ".join(BLOCKER_TEXT[b] for b in self.blockers)
        if self.pre_award:
            return "Подаёмся. К подписанию подготовить: " + ", ".join(
                PRE_AWARD_TEXT[i] for i in self.pre_award
            )
        return "Подаёмся, подготовки не требуется."


def check_eligibility(
    capability: CompanyCapability,
    *,
    county: str | None,
    scope_text: str,
    document_text: str = "",
    requires_workers_comp: bool = True,
    requires_bond: bool = False,
    requires_prequalification: bool = False,
    required_gl_each_occurrence: int | None = None,
    estimated_value: int | None = None,
) -> EligibilityResult:
    """Решить, подаёмся ли, и что подготовить к подписанию."""
    from .base import EXCLUDED_SCOPES, SERVICE_COUNTIES

    blockers: list[Blocker] = []
    pre_award: list[PreAwardItem] = []
    notes: list[str] = []

    if county and county not in (capability.counties or SERVICE_COUNTIES):
        blockers.append(Blocker.OUT_OF_TERRITORY)

    low = scope_text.lower()
    hit = sorted(s for s in EXCLUDED_SCOPES if s in low)
    if hit:
        blockers.append(Blocker.EXCLUDED_SCOPE)
        notes.append("Чужие работы в пакете: " + ", ".join(hit))

    haystack = f"{scope_text}\n{document_text}"
    if not capability.florida_contractor_license and license_required_of_sub(haystack):
        blockers.append(Blocker.LICENSE_REQUIRED_OF_SUB)

    if estimated_value is not None:
        if capability.min_project_value and estimated_value < capability.min_project_value:
            blockers.append(Blocker.BELOW_MIN_VALUE)
        if (
            capability.max_project_value_without_owner
            and estimated_value > capability.max_project_value_without_owner
        ):
            blockers.append(Blocker.ABOVE_MAX_VALUE)

    # Подготовка к подписанию. На решение подаваться не влияет.
    if requires_workers_comp and not capability.workers_comp:
        pre_award.append(PreAwardItem.WORKERS_COMP)
    if required_gl_each_occurrence and (
        (capability.general_liability_each_occurrence or 0) < required_gl_each_occurrence
    ):
        pre_award.append(PreAwardItem.UMBRELLA)
    pre_award.append(PreAwardItem.COI_ADDITIONAL_INSURED)
    if requires_bond:
        pre_award.append(PreAwardItem.PAYMENT_PERFORMANCE_BOND)
    if requires_prequalification:
        pre_award.append(PreAwardItem.PREQUALIFICATION_FORM)

    if not capability.florida_contractor_license:
        notes.append(
            "Лицензии нет: в переписке и заявке не использовать слова "
            "licensed, certified, bonded, general contractor."
        )

    return EligibilityResult(
        eligible=not blockers, blockers=blockers, pre_award=pre_award, notes=notes
    )
