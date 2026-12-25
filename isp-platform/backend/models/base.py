"""Общие типы и перечисления модели данных ISP.

Принцип, на котором держится вся схема: ни одно утверждение о цене, объёме
или факте не хранится без источника и без отметки о достоверности. Модель
обязана отличать то, что мы видели своими глазами, от того, что предположил
языковой модель.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Базовый класс всех таблиц."""


class TimestampMixin:
    """Когда запись создана и когда её последний раз трогали."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Verification(str, enum.Enum):
    """Достоверность любого утверждения в базе.

    Разделение не косметическое. VERIFIED_ACTUAL это то, за что мы сами
    заплатили или получили счёт. AI_INFERENCE это догадка модели. Смешивать
    их в одном отчёте нельзя, и запрос по умолчанию обязан уметь отсечь всё
    ниже заданного уровня.
    """

    VERIFIED_ACTUAL = "VERIFIED_ACTUAL"          # наш собственный счёт или акт
    VERIFIED_AWARDED = "VERIFIED_AWARDED"        # опубликованный результат торгов
    VERIFIED_SUPPLIER_QUOTE = "VERIFIED_SUPPLIER_QUOTE"  # письменная котировка
    PUBLIC_ADVERTISED = "PUBLIC_ADVERTISED"      # опубликованный прайс
    MARKET_ESTIMATE = "MARKET_ESTIMATE"          # обзор рынка, статья
    AI_INFERENCE = "AI_INFERENCE"                # вывод модели
    UNVERIFIED = "UNVERIFIED"                    # источник не установлен


#: Уровни, которым разрешено попадать в коммерческое предложение.
PRICING_GRADE_ALLOWED = {
    Verification.VERIFIED_ACTUAL,
    Verification.VERIFIED_AWARDED,
    Verification.VERIFIED_SUPPLIER_QUOTE,
}


class OpportunityStatus(str, enum.Enum):
    """Состояние возможности, от находки до результата."""

    DISCOVERED = "DISCOVERED"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    VERIFIED_ACTIVE = "VERIFIED_ACTIVE"
    DISQUALIFIED = "DISQUALIFIED"
    ACKNOWLEDGED = "ACKNOWLEDGED"      # ответ уровня 1 отправлен
    DOCS_REQUESTED = "DOCS_REQUESTED"
    TAKEOFF_DONE = "TAKEOFF_DONE"
    PRICED = "PRICED"
    SUBMITTED = "SUBMITTED"
    WON = "WON"
    LOST = "LOST"
    NO_DECISION = "NO_DECISION"
    EXPIRED_CLOSED = "EXPIRED_CLOSED"


class AgentName(str, enum.Enum):
    TENDER_HUNTER = "TENDER_HUNTER"
    COMMUNITY_HUNTER = "COMMUNITY_HUNTER"
    LIVE_HUNTER = "LIVE_HUNTER"


class PriceBasis(str, enum.Enum):
    """Из чего состоит цена. Путаница здесь стоит дороже всего остального."""

    LABOR_ONLY = "LABOR_ONLY"
    MATERIAL_ONLY = "MATERIAL_ONLY"
    INSTALLED = "INSTALLED"           # труд и материал вместе
    EQUIPMENT = "EQUIPMENT"
    SUBCONTRACT = "SUBCONTRACT"


class MarketSegment(str, enum.Enum):
    """Розничная ставка жилого ремонта не равна коммерческой субподрядной."""

    RESIDENTIAL = "RESIDENTIAL"
    COMMERCIAL = "COMMERCIAL"
    HOSPITALITY = "HOSPITALITY"
    MULTIFAMILY = "MULTIFAMILY"
    HIGH_RISE = "HIGH_RISE"
    RENOVATION = "RENOVATION"
    NEW_CONSTRUCTION = "NEW_CONSTRUCTION"


class Trade(str, enum.Enum):
    """Работы, которые ISP Group выполняет сама."""

    FLOOR_SCREED = "FLOOR_SCREED"
    SELF_LEVELING = "SELF_LEVELING"
    FLOORING = "FLOORING"
    TILE = "TILE"
    LVT_VINYL = "LVT_VINYL"
    CARPET = "CARPET"
    DRYWALL_INSTALL = "DRYWALL_INSTALL"
    DRYWALL_FINISH = "DRYWALL_FINISH"
    METAL_FRAMING = "METAL_FRAMING"
    ACOUSTICAL_CEILING = "ACOUSTICAL_CEILING"
    PLASTER = "PLASTER"
    MICROCEMENT = "MICROCEMENT"
    DECORATIVE_FINISH = "DECORATIVE_FINISH"
    PAINTING = "PAINTING"
    WALLCOVERING = "WALLCOVERING"
    SELECTIVE_DEMOLITION = "SELECTIVE_DEMOLITION"


#: Работы, которые ISP Group не берёт. Проверяется на этапе квалификации.
EXCLUDED_SCOPES = frozenset(
    {
        "electrical",
        "plumbing",
        "hvac",
        "roofing",
        "structural",
        "load-bearing",
        "stucco",
        "facade",
        "eifs",
        "wall panels",
        "asbestos",
        "general contracting",
    }
)

#: Округа, за пределы которых не выходим без решения владельца.
SERVICE_COUNTIES = frozenset({"Miami-Dade", "Broward", "Palm Beach"})
