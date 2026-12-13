"""Durable per-page persistence: deduplicated SQLite store + append-only CSV."""
from __future__ import annotations

import csv
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from .models import COMPANY_FIELDS, Company

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key TEXT NOT NULL UNIQUE,
    {", ".join(f"{f} TEXT" for f in COMPANY_FIELDS)}
);
CREATE TABLE IF NOT EXISTS crawl_state (
    source_organization TEXT PRIMARY KEY,
    next_url TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Storage:
    """Persist each page transactionally to SQLite and append newly seen rows to CSV."""

    def __init__(
        self,
        output_dir: Path | str = "outputs",
        db_name: str = "chambers.db",
        csv_path: Path | str | None = None,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = Path(csv_path) if csv_path else (self.output_dir / f"chambers_{datetime.now():%Y%m%d}.csv")
        self._db = sqlite3.connect(self.output_dir / db_name)
        self._db.executescript(_SCHEMA)

    def __enter__(self) -> Storage:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._db.close()

    def save(self, companies: Iterable[Company]) -> int:
        new_rows: list[dict] = []
        with self._db:
            for company in companies:
                row = company.as_row()
                cur = self._db.execute(
                    f"INSERT OR IGNORE INTO companies (dedupe_key, {', '.join(COMPANY_FIELDS)}) "
                    f"VALUES (?, {', '.join('?' for _ in COMPANY_FIELDS)})",
                    (company.dedupe_key, *(row[f] for f in COMPANY_FIELDS)),
                )
                if cur.rowcount:
                    new_rows.append(row)
        self._append_csv(new_rows)
        return len(new_rows)

    def _append_csv(self, rows: list[dict]) -> None:
        if not rows:
            return
        is_new = not self.csv_path.exists()
        with self.csv_path.open("a", newline="", encoding="utf-8-sig" if is_new else "utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=COMPANY_FIELDS)
            if is_new:
                writer.writeheader()
            writer.writerows(rows)

    def get_resume_url(self, source: str) -> str | None:
        row = self._db.execute(
            "SELECT next_url FROM crawl_state WHERE source_organization = ?",
            (source,),
        ).fetchone()
        return row[0] if row else None

    def set_resume_url(self, source: str, url: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO crawl_state VALUES (?, ?, ?) ON CONFLICT(source_organization) "
                "DO UPDATE SET next_url = excluded.next_url, updated_at = excluded.updated_at",
                (source, url, datetime.now().isoformat(timespec="seconds")),
            )

    def clear_resume_url(self, source: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM crawl_state WHERE source_organization = ?", (source,))
