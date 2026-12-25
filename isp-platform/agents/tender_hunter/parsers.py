"""Разборщики писем с площадок закупок.

Устройство. Каждый разборщик объявляет, берётся ли он за письмо
(`matches`), и если берётся, вынимает поля (`parse`). Маршрутизатор
перебирает их по порядку и отдаёт первому, кто согласился.

Главное правило: **непонятое письмо не выбрасывается.** Если ни один
разборщик не взялся или разбор дал слишком мало полей, письмо уходит в
очередь на ручной разбор со своей причиной. Молча потерянное приглашение
это пропущенные торги, то есть ровно то, ради чего всё это пишется.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol


# --------------------------------------------------------------------------
# Результат разбора
# --------------------------------------------------------------------------


@dataclass
class ParsedEmail:
    """Что удалось вынуть из одного письма."""

    kind: str                      # invite | message | addendum | solicitation | status | unknown
    platform: str                  # buildingconnected | compass | bidnet | planhub | direct
    project: str | None = None
    package: str | None = None
    gc_company: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    location: str | None = None
    bid_due: date | None = None
    rfp_url: str | None = None
    message_subject: str | None = None
    message_body: str | None = None
    attachments: list[str] = field(default_factory=list)
    raw_message_id: str | None = None
    raw_thread_id: str | None = None
    received_at: datetime | None = None
    #: Чего не хватило. Пустой список значит разбор полный.
    missing: list[str] = field(default_factory=list)
    #: Почему письмо ушло в ручную очередь, если ушло.
    exception_reason: str | None = None

    @property
    def needs_review(self) -> bool:
        return self.exception_reason is not None

    @property
    def confidence(self) -> float:
        """Доля ключевых полей, которые удалось вынуть."""
        key = [self.project, self.gc_company, self.bid_due, self.contact_email]
        return round(sum(1 for v in key if v) / len(key), 2)


class Parser(Protocol):
    platform: str

    def matches(self, sender: str, subject: str, body: str) -> bool: ...
    def parse(self, sender: str, subject: str, body: str) -> ParsedEmail: ...


# --------------------------------------------------------------------------
# Вспомогательное
# --------------------------------------------------------------------------

_MONTHS = (
    "January|February|March|April|May|June|July|"
    "August|September|October|November|December"
)
_DATE_RE = re.compile(rf"\b({_MONTHS})\s+(\d{{1,2}}),\s*(\d{{4}})\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?1?[\s\-.]?\(?\d{3}\)?[\s\-.]\d{3}[\s\-.]\d{4}(?:\s*(?:ext\.?|x)\s*\d+)?")


_NUM_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def parse_long_date(text: str) -> date | None:
    """Дата из текста. Сначала словесная, потом числовая MM/DD/YYYY."""
    m = _DATE_RE.search(text or "")
    if not m:
        n = _NUM_DATE_RE.search(text or "")
        if n:
            try:
                return date(int(n.group(3)), int(n.group(1)), int(n.group(2)))
            except ValueError:
                return None
        return None
    month = (
        "January February March April May June July August "
        "September October November December"
    ).split().index(m.group(1)) + 1
    try:
        return date(int(m.group(3)), month, int(m.group(2)))
    except ValueError:
        return None


def _clean(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"\s+", " ", s).strip(" \t\r\n-–—:")
    return s or None


def _section(body: str, header: str, stop_at: tuple[str, ...] = ()) -> str:
    """Вернуть текст после заголовка вида `Project Details\n------` до следующего."""
    i = body.find(header)
    if i < 0:
        return ""
    chunk = body[i + len(header):]
    for s in stop_at:
        j = chunk.find(s)
        if j > 0:
            chunk = chunk[:j]
    return chunk


# --------------------------------------------------------------------------
# BuildingConnected
# --------------------------------------------------------------------------


class BuildingConnectedParser:
    """Три шаблона: приглашение, сообщение по проекту, смена статуса."""

    platform = "buildingconnected"

    def matches(self, sender: str, subject: str, body: str) -> bool:
        return "buildingconnected.com" in (sender or "").lower()

    def parse(self, sender: str, subject: str, body: str) -> ParsedEmail:
        if "has invited" in body and "bid on" in body:
            return self._invite(subject, body)
        if "sent your company a message" in body:
            return self._message(subject, body)
        if "no longer bidding" in (subject or "").lower():
            return ParsedEmail(kind="status", platform=self.platform,
                               project=_clean((subject or "").split("-", 1)[-1]))
        return ParsedEmail(kind="unknown", platform=self.platform,
                           exception_reason="Шаблон BuildingConnected не опознан")

    # -- приглашение --------------------------------------------------------

    def _invite(self, subject: str, body: str) -> ParsedEmail:
        p = ParsedEmail(kind="invite", platform=self.platform)

        # "<Имя> from\n<Компания> has invited\nyou to\nbid on\n\n<Проект>: <Пакет>"
        m = re.search(
            r"(?P<who>[^\n]{2,80})\s+from\s*\n\s*(?P<company>[^\n]{2,120})\s+has invited",
            body,
        )
        if m:
            p.contact_name = _clean(m.group("who"))
            p.gc_company = _clean(m.group("company"))

        m = re.search(r"bid on\s*\n+\s*(?P<title>[^\n]+)\n-{5,}", body)
        if m:
            title = _clean(m.group("title")) or ""
            # Пакет отделён последним двоеточием: "Проект: Пакет"
            if ":" in title:
                proj, pkg = title.rsplit(":", 1)
                p.project, p.package = _clean(proj), _clean(pkg)
            else:
                p.project = title

        m = re.search(r"View this RFP \(\s*(?P<url>https?://[^\s)]+)", body)
        if m:
            p.rfp_url = m.group("url")

        details = _section(body, "Project Details", ("Client Details", "Sender Details"))
        m = re.search(r"Location:\s*\n(?P<loc>[^\n]+)", details)
        if m:
            p.location = _clean(m.group("loc"))
        m = re.search(r"Bid Due:\s*\n(?P<due>[^\n]+)", details)
        if m:
            p.bid_due = parse_long_date(m.group("due"))

        client = _section(body, "Client Details", ("www.buildingconnected.com",))
        em = _EMAIL_RE.search(client)
        if em and "buildingconnected" not in em.group(0):
            p.contact_email = em.group(0)
        ph = _PHONE_RE.search(client)
        if ph:
            p.contact_phone = _clean(ph.group(0))
        if not p.gc_company:
            m = re.search(r"company\s*\n\s*(?P<c>[^\n]+)", client)
            if m:
                p.gc_company = _clean(m.group("c"))

        p.missing = [k for k, v in (
            ("project", p.project), ("gc_company", p.gc_company),
            ("bid_due", p.bid_due), ("contact_email", p.contact_email),
        ) if not v]
        if p.project is None or p.bid_due is None:
            p.exception_reason = "Приглашение без проекта или без срока подачи"
        return p

    # -- сообщение по проекту ----------------------------------------------

    def _message(self, subject: str, body: str) -> ParsedEmail:
        p = ParsedEmail(kind="message", platform=self.platform)
        m = re.search(
            r"(?P<who>[^\n]{2,80})\s+of\s*\n?\s*(?P<company>[^\n]{2,120})\s*\n?\s*"
            r"sent your company a message\s*\n?\s*about\s*\n+\s*(?P<title>[^\n]+)",
            body,
        )
        if m:
            p.contact_name = _clean(m.group("who"))
            p.gc_company = _clean(m.group("company"))
            title = _clean(m.group("title")) or ""
            if ":" in title:
                proj, pkg = title.rsplit(":", 1)
                p.project, p.package = _clean(proj), _clean(pkg)
            else:
                p.project = title
        p.message_subject = _clean(subject)

        sender_block = _section(body, "Sender Details", ("www.buildingconnected.com",))
        em = _EMAIL_RE.search(sender_block)
        if em and "buildingconnected" not in em.group(0):
            p.contact_email = em.group(0)
        ph = _PHONE_RE.search(sender_block)
        if ph:
            p.contact_phone = _clean(ph.group(0))

        details = _section(body, "Project Details", ("Sender Details", "Client Details"))
        m = re.search(r"Location:\s*\n(?P<loc>[^\n]+)", details)
        if m:
            p.location = _clean(m.group("loc"))

        p.attachments = re.findall(r"^([^\n(]+\.pdf)\s*\(", body, re.MULTILINE)
        p.bid_due = parse_long_date(body)
        if not p.project:
            p.exception_reason = "Сообщение без привязки к проекту"
        return p


# --------------------------------------------------------------------------
# COMPASS
# --------------------------------------------------------------------------


class CompassParser:
    platform = "compass"

    def matches(self, sender: str, subject: str, body: str) -> bool:
        return "compass-app.com" in (sender or "").lower()

    def parse(self, sender: str, subject: str, body: str) -> ParsedEmail:
        p = ParsedEmail(kind="invite", platform=self.platform)
        m = re.search(
            r"(?P<company>[^\n]{2,120})\s+has invited you to bid on\s+(?P<title>[^!\n]+)",
            body,
        )
        if m:
            p.gc_company = _clean(m.group("company"))
            title = _clean(m.group("title")) or ""
            if ":" in title:
                proj, pkg = title.rsplit(":", 1)
                p.project, p.package = _clean(proj), _clean(pkg)
            else:
                p.project = title
        if not p.project:
            p.project = _clean(re.sub(r"^Bid Invitation:\s*", "", subject or ""))
        p.bid_due = parse_long_date(body)
        em = _EMAIL_RE.search(body)
        if em and "compass-app" not in em.group(0):
            p.contact_email = em.group(0)
        p.missing = [k for k, v in (("bid_due", p.bid_due),
                                    ("contact_email", p.contact_email)) if not v]
        if not p.project:
            p.exception_reason = "COMPASS: проект не распознан"
        return p


# --------------------------------------------------------------------------
# BidNet Direct
# --------------------------------------------------------------------------


class BidNetParser:
    platform = "bidnet"

    def matches(self, sender: str, subject: str, body: str) -> bool:
        return "bidnet.com" in (sender or "").lower()

    def parse(self, sender: str, subject: str, body: str) -> ParsedEmail:
        s = subject or ""
        if "addendum" in s.lower():
            kind = "addendum"
        elif "answers published" in s.lower():
            kind = "qa"
        else:
            kind = "solicitation"
        p = ParsedEmail(kind=kind, platform=self.platform)

        m = re.search(r"Solicitation Number:\s*(?P<n>[^\n]+)", body)
        number = _clean(m.group("n")) if m else None
        m = re.search(r"Solicitation Title:\s*(?P<t>[^\n]+)", body)
        p.project = _clean(m.group("t")) if m else _clean(s)
        if number:
            p.package = f"Solicitation {number}"

        m = re.search(
            r"^\s*((?:City|County|Town|Village|State) of [^\n]+|[A-Z][\w .&\-]+ "
            r"(?:County|District|Authority|Agency))\s*$",
            body, re.MULTILINE,
        )
        if m:
            p.gc_company = _clean(m.group(1))
        p.bid_due = parse_long_date(body)
        p.message_subject = _clean(s)
        return p


# --------------------------------------------------------------------------
# Письмо сметчика напрямую, без площадки
# --------------------------------------------------------------------------


class DirectEstimatorParser:
    """Последний в очереди. Берёт письмо, если в нём виден язык торгов."""

    platform = "direct"
    _SIGNALS = (
        "invitation to bid", "invite you to bid", "bid due", "bids are due",
        "request for quote", "rfq", "itb", "scope sheet", "bid package",
        "please submit your proposal", "quote request",
    )

    def matches(self, sender: str, subject: str, body: str) -> bool:
        low = f"{subject}\n{body}".lower()
        return sum(1 for s in self._SIGNALS if s in low) >= 2

    def parse(self, sender: str, subject: str, body: str) -> ParsedEmail:
        p = ParsedEmail(kind="invite", platform=self.platform)
        p.project = _clean(subject)
        p.contact_email = sender
        p.bid_due = parse_long_date(body)
        p.message_body = (body or "")[:2000]
        p.missing = [k for k, v in (("gc_company", p.gc_company),
                                    ("bid_due", p.bid_due)) if not v]
        p.exception_reason = (
            "Прямое письмо: проект и пакет вынуты из темы, проверить руками"
        )
        return p


# --------------------------------------------------------------------------
# Маршрутизатор
# --------------------------------------------------------------------------

PARSERS: tuple[Parser, ...] = (
    BuildingConnectedParser(),
    CompassParser(),
    BidNetParser(),
    DirectEstimatorParser(),
)


def route(sender: str, subject: str, body: str) -> ParsedEmail:
    """Отдать письмо первому согласному разборщику.

    Неопознанное письмо возвращается со статусом unknown и причиной, а не
    теряется.
    """
    for parser in PARSERS:
        try:
            if parser.matches(sender, subject, body):
                return parser.parse(sender, subject, body)
        except Exception as exc:  # разборщик не должен ронять прогон
            return ParsedEmail(
                kind="unknown", platform=parser.platform,
                exception_reason=f"Ошибка разборщика {parser.platform}: {exc}",
            )
    return ParsedEmail(
        kind="unknown", platform="unknown",
        exception_reason="Ни один разборщик не взялся за письмо",
    )
