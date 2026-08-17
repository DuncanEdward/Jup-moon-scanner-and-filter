from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import swisseph as swe


ZODIAC_SIGNS = (
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
)


@dataclass(frozen=True)
class Conjunction:
    ticker: str
    company: str
    natal_date: str
    natal_jupiter: float
    exact_utc: datetime
    window_start_utc: datetime
    window_end_utc: datetime


@dataclass(frozen=True)
class SnapshotMatch:
    ticker: str
    company: str
    natal_date: str
    natal_jupiter: float
    moon_longitude: float
    orb: float
    phase: str


def normalise(angle: float) -> float:
    return angle % 360.0


def signed_angle_delta(a: float, b: float) -> float:
    """Shortest signed angle a-b in the interval [-180, 180)."""
    return (a - b + 180.0) % 360.0 - 180.0


def angular_distance(a: float, b: float) -> float:
    return abs(signed_angle_delta(a, b))


def zodiac_position(longitude: float) -> str:
    value = normalise(longitude)
    sign_index = int(value // 30)
    within = value % 30
    degrees = int(within)
    minutes = int(round((within - degrees) * 60))
    if minutes == 60:
        degrees += 1
        minutes = 0
    return f"{degrees:02d}° {minutes:02d}′ {ZODIAC_SIGNS[sign_index]}"


def datetime_to_jd(moment: datetime) -> float:
    utc = moment.astimezone(timezone.utc)
    hour = utc.hour + utc.minute / 60 + utc.second / 3600 + utc.microsecond / 3.6e9
    return swe.julday(utc.year, utc.month, utc.day, hour, swe.GREG_CAL)


@lru_cache(maxsize=200_000)
def planet_longitude(jd_rounded: float, planet: int) -> float:
    flags = swe.FLG_MOSEPH | swe.FLG_SPEED
    values, _ = swe.calc_ut(jd_rounded, planet, flags)
    return normalise(values[0])


def moon_longitude(moment: datetime) -> float:
    return planet_longitude(round(datetime_to_jd(moment), 9), swe.MOON)


def natal_jupiter_longitude(moment: datetime) -> float:
    return planet_longitude(round(datetime_to_jd(moment), 9), swe.JUPITER)


def local_natal_datetime(natal_date: date, hhmm: int | None, timezone_name: str) -> datetime:
    value = int(hhmm or 1200)
    hour, minute = divmod(value, 100)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        hour, minute = 12, 0
    return datetime.combine(natal_date, time(hour, minute), ZoneInfo(timezone_name))


def _unwrap_from(reference: float, value: float) -> float:
    return reference + signed_angle_delta(value, normalise(reference))


def _bisect_crossing(start: datetime, end: datetime, target_unwrapped: float, start_unwrapped: float) -> datetime:
    low, high = start, end
    low_lon = start_unwrapped
    for _ in range(32):
        mid = low + (high - low) / 2
        mid_lon = _unwrap_from(low_lon, moon_longitude(mid))
        if mid_lon < target_unwrapped:
            low, low_lon = mid, mid_lon
        else:
            high = mid
    return low + (high - low) / 2


def find_conjunctions(
    companies: list[dict],
    start_utc: datetime,
    end_utc: datetime,
    orb: float = 1.0,
) -> list[Conjunction]:
    if end_utc <= start_utc:
        return []

    step = timedelta(hours=3)
    samples: list[tuple[datetime, float]] = []
    cursor = start_utc
    raw = moon_longitude(cursor)
    unwrapped = raw
    samples.append((cursor, unwrapped))
    while cursor < end_utc:
        cursor = min(cursor + step, end_utc)
        next_raw = moon_longitude(cursor)
        unwrapped += signed_angle_delta(next_raw, normalise(unwrapped))
        samples.append((cursor, unwrapped))

    first_lon, last_lon = samples[0][1], samples[-1][1]
    results: list[Conjunction] = []
    for company in companies:
        natal = float(company["natal_jupiter"])
        first_cycle = int((first_lon - natal) // 360) - 1
        last_cycle = int((last_lon - natal) // 360) + 1
        for cycle in range(first_cycle, last_cycle + 1):
            target = natal + cycle * 360
            if not (first_lon <= target <= last_lon):
                continue
            for (t0, lon0), (t1, lon1) in zip(samples, samples[1:]):
                if lon0 <= target <= lon1:
                    exact = _bisect_crossing(t0, t1, target, lon0)
                    speed = max(0.35, (lon1 - lon0) / ((t1 - t0).total_seconds() / 86400))
                    half_window = timedelta(days=orb / speed)
                    results.append(Conjunction(
                        ticker=str(company["ticker"]),
                        company=str(company.get("company", "")),
                        natal_date=str(company.get("natal_date", "")),
                        natal_jupiter=natal,
                        exact_utc=exact,
                        window_start_utc=exact - half_window,
                        window_end_utc=exact + half_window,
                    ))
                    break

    return sorted(results, key=lambda item: (item.exact_utc, item.ticker))


def find_snapshot_matches(companies: list[dict], moment_utc: datetime, maximum_orb: float) -> list[SnapshotMatch]:
    """Return companies within the selected orb at one precise moment."""
    moon_now = moon_longitude(moment_utc)
    moon_later = moon_longitude(moment_utc + timedelta(minutes=10))
    results: list[SnapshotMatch] = []
    for company in companies:
        natal = float(company["natal_jupiter"])
        current_orb = angular_distance(moon_now, natal)
        if current_orb > maximum_orb:
            continue
        later_orb = angular_distance(moon_later, natal)
        phase = "Exact" if current_orb <= 0.01 else ("Applying" if later_orb < current_orb else "Separating")
        results.append(SnapshotMatch(
            ticker=str(company["ticker"]), company=str(company.get("company", "")),
            natal_date=str(company.get("natal_date", "")), natal_jupiter=natal,
            moon_longitude=moon_now, orb=current_orb, phase=phase,
        ))
    return sorted(results, key=lambda item: (item.orb, item.ticker))
