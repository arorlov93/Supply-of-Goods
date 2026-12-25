"""Хранение. SQLite сейчас, PostgreSQL когда появится сервер.

Два требования, из-за которых этот слой выглядит именно так.

**Повторный прогон не должен удваивать записи.** Агент запускается трижды
в день по одному и тому же ящику. Приём письма идёт по его идентификатору
Gmail: видели раньше, значит пропускаем.

**История не переписывается.** Если срок подачи сдвинули, старое значение
остаётся в журнале изменений. Генподрядчики двигают сроки, и доказать,
что было написано вчера, важнее, чем иметь чистую таблицу.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .entities import match_packages, match_projects, company_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    address       TEXT,
    county        TEXT,
    gc_company    TEXT,
    gc_key        TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bid_packages (
    id            INTEGER PRIMARY KEY,
    project_id    INTEGER NOT NULL REFERENCES projects(id),
    name          TEXT NOT NULL,
    bid_due       TEXT,
    status        TEXT NOT NULL DEFAULT 'DISCOVERED',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE (project_id, name)
);

CREATE TABLE IF NOT EXISTS contacts (
    id            INTEGER PRIMARY KEY,
    name          TEXT,
    email         TEXT UNIQUE,
    phone         TEXT,
    company       TEXT,
    created_at    TEXT NOT NULL
);

-- Письмо или страница, откуда мы что-то узнали. Первоисточник.
CREATE TABLE IF NOT EXISTS source_publications (
    id            INTEGER PRIMARY KEY,
    external_id   TEXT UNIQUE NOT NULL,   -- id письма Gmail
    platform      TEXT NOT NULL,
    kind          TEXT NOT NULL,
    subject       TEXT,
    url           TEXT,
    received_at   TEXT,
    project_id    INTEGER REFERENCES projects(id),
    package_id    INTEGER REFERENCES bid_packages(id),
    payload       TEXT NOT NULL,          -- разобранные поля целиком
    created_at    TEXT NOT NULL
);

-- Любое изменение значимого поля. Старое значение не теряется.
CREATE TABLE IF NOT EXISTS field_changes (
    id            INTEGER PRIMARY KEY,
    entity        TEXT NOT NULL,
    entity_id     INTEGER NOT NULL,
    field         TEXT NOT NULL,
    old_value     TEXT,
    new_value     TEXT,
    source_id     INTEGER REFERENCES source_publications(id),
    changed_at    TEXT NOT NULL
);

-- Всё, чего система не решила сама.
CREATE TABLE IF NOT EXISTS review_queue (
    id            INTEGER PRIMARY KEY,
    reason        TEXT NOT NULL,
    payload       TEXT NOT NULL,
    candidate_id  INTEGER,
    score         REAL,
    resolved      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_pkg_due ON bid_packages(bid_due);
CREATE INDEX IF NOT EXISTS ix_src_project ON source_publications(project_id);
"""


def _now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds")


def _json(obj: Any) -> str:
    def enc(o):
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        return str(o)
    return json.dumps(obj, default=enc, ensure_ascii=False)


class Store:
    """Тонкий слой над SQLite. Переезд на PostgreSQL меняет только connect."""

    def __init__(self, path: str | Path = "isp.db") -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- поиск объекта -----------------------------------------------------

    def find_project(self, name: str | None, address: str | None):
        """Найти объект. Вернуть (строка, результат сравнения) или (None, None)."""
        best = (None, None)
        for row in self.conn.execute("SELECT * FROM projects"):
            m = match_projects(name, address, row["name"], row["address"])
            if m.verdict == "different":
                continue
            if best[1] is None or m.score > best[1].score:
                best = (row, m)
        return best

    # -- приём разобранного письма ----------------------------------------

    def ingest(self, parsed, external_id: str, subject: str | None = None) -> dict:
        """Положить одно разобранное письмо. Идемпотентно по external_id.

        Возвращает словарь с тем, что произошло: создан объект, добавлен
        пакет, отправлено человеку, пропущено как дубликат.
        """
        cur = self.conn.cursor()
        seen = cur.execute(
            "SELECT id FROM source_publications WHERE external_id = ?", (external_id,)
        ).fetchone()
        if seen:
            return {"action": "duplicate", "source_id": seen["id"]}

        # Непонятое письмо не приземляется в объекты, а идёт человеку.
        if parsed.needs_review and not parsed.project:
            cur.execute(
                "INSERT INTO review_queue (reason, payload, created_at) VALUES (?,?,?)",
                (parsed.exception_reason, _json(asdict(parsed)), _now()),
            )
            self.conn.commit()
            return {"action": "review", "reason": parsed.exception_reason}

        row, m = self.find_project(parsed.project, parsed.location)

        if m is not None and m.needs_human:
            cur.execute(
                "INSERT INTO review_queue (reason, payload, candidate_id, score, created_at)"
                " VALUES (?,?,?,?,?)",
                (f"Похоже на «{row['name']}», но не уверен: {m.reason}",
                 _json(asdict(parsed)), row["id"], m.score, _now()),
            )
            self.conn.commit()
            return {"action": "review", "reason": m.reason, "score": m.score}

        if row is None:
            cur.execute(
                "INSERT INTO projects (name, address, gc_company, gc_key, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?)",
                (parsed.project, parsed.location, parsed.gc_company,
                 company_key(parsed.gc_company), _now(), _now()),
            )
            project_id = cur.lastrowid
            outcome = "project_created"
        else:
            project_id = row["id"]
            outcome = "project_matched"
            # Адрес мог прийти только со вторым письмом.
            if parsed.location and not row["address"]:
                self._change(cur, "projects", project_id, "address",
                             row["address"], parsed.location, None)
                cur.execute("UPDATE projects SET address=?, updated_at=? WHERE id=?",
                            (parsed.location, _now(), project_id))

        package_id = None
        if parsed.package:
            package_id = self._upsert_package(cur, project_id, parsed)

        cur.execute(
            "INSERT INTO source_publications"
            " (external_id, platform, kind, subject, url, received_at,"
            "  project_id, package_id, payload, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (external_id, parsed.platform, parsed.kind, subject, parsed.rfp_url,
             parsed.received_at.isoformat() if parsed.received_at else None,
             project_id, package_id, _json(asdict(parsed)), _now()),
        )
        source_id = cur.lastrowid

        if parsed.contact_email:
            cur.execute(
                "INSERT OR IGNORE INTO contacts (name, email, phone, company, created_at)"
                " VALUES (?,?,?,?,?)",
                (parsed.contact_name, parsed.contact_email, parsed.contact_phone,
                 parsed.gc_company, _now()),
            )

        self.conn.commit()
        return {"action": outcome, "project_id": project_id,
                "package_id": package_id, "source_id": source_id}

    # -- пакеты ------------------------------------------------------------

    def _upsert_package(self, cur, project_id: int, parsed) -> int:
        existing = cur.execute(
            "SELECT * FROM bid_packages WHERE project_id = ?", (project_id,)
        ).fetchall()
        for row in existing:
            if match_packages(parsed.package, row["name"]).should_merge:
                due = parsed.bid_due.isoformat() if parsed.bid_due else None
                if due and row["bid_due"] != due:
                    self._change(cur, "bid_packages", row["id"], "bid_due",
                                 row["bid_due"], due, None)
                    cur.execute("UPDATE bid_packages SET bid_due=?, updated_at=? WHERE id=?",
                                (due, _now(), row["id"]))
                return row["id"]
        cur.execute(
            "INSERT INTO bid_packages (project_id, name, bid_due, created_at, updated_at)"
            " VALUES (?,?,?,?,?)",
            (project_id, parsed.package,
             parsed.bid_due.isoformat() if parsed.bid_due else None, _now(), _now()),
        )
        return cur.lastrowid

    def _change(self, cur, entity, entity_id, field, old, new, source_id) -> None:
        cur.execute(
            "INSERT INTO field_changes (entity, entity_id, field, old_value, new_value,"
            " source_id, changed_at) VALUES (?,?,?,?,?,?,?)",
            (entity, entity_id, field, old, new, source_id, _now()),
        )

    # -- выборки для отчёта ------------------------------------------------

    def projects_with_packages(self) -> list[dict]:
        out = []
        for p in self.conn.execute("SELECT * FROM projects ORDER BY id"):
            pkgs = self.conn.execute(
                "SELECT name, bid_due, status FROM bid_packages"
                " WHERE project_id=? ORDER BY name", (p["id"],)
            ).fetchall()
            out.append({
                "id": p["id"], "name": p["name"], "address": p["address"],
                "gc": p["gc_company"],
                "packages": [dict(x) for x in pkgs],
            })
        return out

    def pending_review(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT id, reason, score, created_at FROM review_queue"
            " WHERE resolved = 0 ORDER BY id")]

    def change_history(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM field_changes ORDER BY id")]
