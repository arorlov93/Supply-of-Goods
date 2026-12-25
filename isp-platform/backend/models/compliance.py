"""Допуск компании к работе. Ворота перед всей остальной системой.

Этого раздела в исходном промпте нет, и это его главный пробел. Система,
которая находит и выигрывает контракты, которые компания не может ни
укомплектовать, ни застраховать, не приносит денег, а создаёт обязательства.

Поэтому любая возможность до оценки проходит через проверку допуска, и
результат проверки хранится вместе с возможностью, а не выводится заново.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date


class Blocker(str, enum.Enum):
    """Причины, по которым мы не можем принять работу, даже выиграв её."""

    NO_WORKERS_COMP = "NO_WORKERS_COMP"
    NO_CONTRACTOR_LICENSE = "NO_CONTRACTOR_LICENSE"
    NO_BOND = "NO_BOND"
    GL_LIMIT_TOO_LOW = "GL_LIMIT_TOO_LOW"
    NO_UMBRELLA = "NO_UMBRELLA"
    OUT_OF_TERRITORY = "OUT_OF_TERRITORY"
    EXCLUDED_SCOPE = "EXCLUDED_SCOPE"
    NO_CREW_CAPACITY = "NO_CREW_CAPACITY"
    NO_EPA_RRP = "NO_EPA_RRP"
    BELOW_MIN_VALUE = "BELOW_MIN_VALUE"
    ABOVE_MAX_VALUE = "ABOVE_MAX_VALUE"


#: Человеческое объяснение каждого блокиратора.
BLOCKER_TEXT: dict[Blocker, str] = {
    Blocker.NO_WORKERS_COMP: (
        "Полиса страхования работников нет. Большинство генподрядчиков требуют "
        "сертификат в течение 48 часов после выдачи договора."
    ),
    Blocker.NO_CONTRACTOR_LICENSE: (
        "Лицензии подрядчика во Флориде нет. Работаем только под разрешением "
        "генподрядчика или заказчика."
    ),
    Blocker.NO_BOND: "Payment and performance bond компания разместить не может.",
    Blocker.GL_LIMIT_TOO_LOW: "Требуемый лимит общей ответственности выше нашего.",
    Blocker.NO_UMBRELLA: "Зонтичного полиса нет.",
    Blocker.OUT_OF_TERRITORY: "Объект вне Майами-Дейд, Бровард и Палм-Бич.",
    Blocker.EXCLUDED_SCOPE: "Пакет содержит работы, которые мы не выполняем.",
    Blocker.NO_CREW_CAPACITY: "Нет свободной бригады на заявленный период.",
    Blocker.NO_EPA_RRP: "Нужна сертификация EPA RRP, её у компании нет.",
    Blocker.BELOW_MIN_VALUE: "Объект меньше минимальной суммы, которую мы берём.",
    Blocker.ABOVE_MAX_VALUE: "Объект больше суммы, которую владелец разрешил без него.",
}


@dataclass(frozen=True)
class CompanyCapability:
    """Что компания реально имеет на заданную дату.

    Ни одно поле не заполняется предположением. Пустое значение означает
    «нет подтверждения», и проверка трактует его как отсутствие.
    """

    as_of: date
    general_liability_each_occurrence: int | None = None
    general_liability_aggregate: int | None = None
    umbrella_limit: int | None = None
    workers_comp: bool = False
    florida_contractor_license: str | None = None
    epa_rrp_certified: bool = False
    bondable: bool = False
    counties: frozenset[str] = frozenset()
    trades: frozenset[str] = frozenset()
    crews_available: int = 0
    min_project_value: int | None = None
    max_project_value_without_owner: int | None = None


@dataclass
class EligibilityResult:
    """Итог проверки допуска по конкретной возможности."""

    eligible: bool
    blockers: list[Blocker] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def summary_ru(self) -> str:
        if self.eligible and not self.warnings:
            return "Допуск есть, ограничений не выявлено."
        parts: list[str] = []
        if self.blockers:
            parts.append("Блокираторы: " + "; ".join(BLOCKER_TEXT[b] for b in self.blockers))
        if self.warnings:
            parts.append("Предупреждения: " + "; ".join(self.warnings))
        return " ".join(parts)


def check_eligibility(
    capability: CompanyCapability,
    *,
    county: str | None,
    scope_text: str,
    requires_workers_comp: bool = True,
    requires_bond: bool = False,
    required_gl_each_occurrence: int | None = None,
    estimated_value: int | None = None,
    starts_within_days: int | None = None,
) -> EligibilityResult:
    """Проверить, можем ли мы принять эту работу, если выиграем её.

    Возвращает блокираторы отдельно от предупреждений. Блокиратор означает,
    что подаваться нельзя без решения владельца. Предупреждение означает,
    что подаваться можно, но владелец должен знать.
    """
    from .base import EXCLUDED_SCOPES, SERVICE_COUNTIES

    blockers: list[Blocker] = []
    warnings: list[str] = []

    if county and county not in (capability.counties or SERVICE_COUNTIES):
        blockers.append(Blocker.OUT_OF_TERRITORY)

    low = scope_text.lower()
    hit = [s for s in EXCLUDED_SCOPES if s in low]
    if hit:
        blockers.append(Blocker.EXCLUDED_SCOPE)
        warnings.append("Найдены чужие работы: " + ", ".join(sorted(hit)))

    if requires_workers_comp and not capability.workers_comp:
        blockers.append(Blocker.NO_WORKERS_COMP)

    if requires_bond and not capability.bondable:
        blockers.append(Blocker.NO_BOND)

    if required_gl_each_occurrence is not None:
        have = capability.general_liability_each_occurrence or 0
        if have < required_gl_each_occurrence:
            blockers.append(Blocker.GL_LIMIT_TOO_LOW)

    if estimated_value is not None:
        if capability.min_project_value and estimated_value < capability.min_project_value:
            blockers.append(Blocker.BELOW_MIN_VALUE)
        if (
            capability.max_project_value_without_owner
            and estimated_value > capability.max_project_value_without_owner
        ):
            blockers.append(Blocker.ABOVE_MAX_VALUE)

    if capability.crews_available <= 0:
        warnings.append("Свободных бригад в конфигурации не заявлено.")
    elif starts_within_days is not None and starts_within_days < 14:
        warnings.append(
            f"Выход на объект через {starts_within_days} дней, проверить занятость бригад."
        )

    if not capability.florida_contractor_license:
        warnings.append(
            "Лицензии подрядчика нет: в переписке и в заявке запрещены слова "
            "licensed, certified, bonded, general contractor."
        )

    return EligibilityResult(eligible=not blockers, blockers=blockers, warnings=warnings)
