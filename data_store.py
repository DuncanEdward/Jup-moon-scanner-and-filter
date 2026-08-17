from __future__ import annotations

import csv
import os
import re
from datetime import date, datetime
from pathlib import Path
from threading import RLock

from openpyxl import load_workbook

from engine import local_natal_datetime, natal_jupiter_longitude


DATA_PATH = Path(os.getenv("COMPANY_DATA_PATH", "data/companies.csv"))
NATAL_TIMEZONE = os.getenv("NATAL_TIMEZONE", "America/New_York")
_lock = RLock()


def parse_hhmm(value) -> int:
    if value is None:
        return 1200
    if isinstance(value, datetime):
        return value.hour * 100 + value.minute
    if hasattr(value, "hour") and hasattr(value, "minute"):
        return value.hour * 100 + value.minute
    digits = re.sub(r"[^0-9]", "", str(value).split(".")[0])
    if not digits:
        return 1200
    parsed = int(digits)
    hour, minute = divmod(parsed, 100)
    return parsed if 0 <= hour <= 23 and 0 <= minute <= 59 else 1200


def parse_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    fixes = {
        "04/24-2018": "04/24/2018",
        "06/10-2021": "06/10/2021",
        "03/24q/2023": "03/24/2023",
        "02/024/2022": "02/24/2022",
    }
    text = fixes.get(text, text)
    for pattern in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            pass
    return None


def import_workbook(path: str | Path, limit_to_primary: bool = True) -> list[dict]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook.active
    records: list[dict] = []
    seen: set[tuple[str, date]] = set()

    for row_number, row in enumerate(sheet.iter_rows(min_row=2, max_col=6, values_only=True), start=2):
        if limit_to_primary and row_number >= 6056:
            break
        ticker, company, place, date_value, time_value, commentary = row
        ticker = str(ticker or "").strip().upper()
        if not ticker or ticker in {"- -", "SYMBOL", "TICKER"}:
            continue
        natal_date = parse_date(date_value)
        if natal_date is None:
            continue
        key = (ticker, natal_date)
        if key in seen:
            continue
        seen.add(key)
        hhmm = parse_hhmm(time_value)
        moment = local_natal_datetime(natal_date, hhmm, NATAL_TIMEZONE)
        records.append({
            "ticker": ticker,
            "company": str(company or "").strip(),
            "place": str(place or "").strip(),
            "natal_date": natal_date.isoformat(),
            "natal_time": f"{hhmm:04d}",
            "natal_jupiter": round(natal_jupiter_longitude(moment), 8),
            "commentary": str(commentary or "").strip(),
        })
    return records


def save_companies(records: list[dict], path: Path = DATA_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["ticker", "company", "place", "natal_date", "natal_time", "natal_jupiter", "commentary"]
    temporary = path.with_suffix(".tmp")
    with _lock, temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    temporary.replace(path)


def load_companies(path: Path = DATA_PATH) -> list[dict]:
    if not path.exists():
        return []
    with _lock, path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))

