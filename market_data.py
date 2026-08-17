from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from threading import RLock

import requests


BASE_URL = "https://financialmodelingprep.com/stable"
EPS_GROWTH_MIN = 0.25
SALES_GROWTH_MIN = 0.25
DEBT_EQUITY_MAX = 0.10
RSI_MIN = 50.0
AVERAGE_VOLUME_MIN = 400_000
CACHE_SECONDS = 6 * 60 * 60
_cache: dict[tuple, tuple[float, object]] = {}
_lock = RLock()


@dataclass(frozen=True)
class MarketResult:
    ticker: str
    passed: bool
    eps_growth: float | None = None
    sales_growth: float | None = None
    debt_equity: float | None = None
    rsi: float | None = None
    average_volume: float | None = None
    reason: str = ""


def configured() -> bool:
    return bool(os.getenv("FMP_API_KEY", "").strip())


def _get(endpoint: str, symbol: str, **params):
    key = os.getenv("FMP_API_KEY", "").strip()
    if not key:
        raise RuntimeError("FMP_API_KEY has not been configured in Render.")
    cache_key = (endpoint, symbol, tuple(sorted(params.items())))
    now = time.time()
    with _lock:
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < CACHE_SECONDS:
            return cached[1]
    request_params = {"symbol": symbol, "apikey": key, **params}
    response = requests.get(f"{BASE_URL}/{endpoint}", params=request_params, timeout=20)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and (payload.get("Error Message") or payload.get("error")):
        raise RuntimeError(payload.get("Error Message") or payload.get("error"))
    with _lock:
        _cache[cache_key] = (now, payload)
    return payload


def _rows(payload) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("historical", "data", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    return []


def _number(row: dict, *names: str) -> float | None:
    for name in names:
        value = row.get(name)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            pass
    return None


def _rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    changes = [current - previous for previous, current in zip(closes, closes[1:])]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        average_gain = (average_gain * (period - 1) + gain) / period
        average_loss = (average_loss * (period - 1) + loss) / period
    if average_loss == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + average_gain / average_loss)


def screen_ticker(ticker: str) -> MarketResult:
    try:
        # The light endpoint is faster and available on more FMP plans.  It
        # contains the closing price and volume needed for RSI and liquidity.
        prices = _rows(_get("historical-price-eod/light", ticker))
        prices = sorted(prices, key=lambda row: str(row.get("date", "")))[-100:]
        closes = [_number(row, "adjClose", "close", "price") for row in prices]
        closes = [value for value in closes if value is not None]
        volumes = [_number(row, "volume") for row in prices[-60:]]
        volumes = [value for value in volumes if value is not None]
        rsi = _rsi(closes)
        average_volume = sum(volumes) / len(volumes) if volumes else None
        if rsi is None or average_volume is None:
            return MarketResult(ticker, False, reason="Insufficient price history")
        if average_volume <= AVERAGE_VOLUME_MIN:
            return MarketResult(ticker, False, rsi=rsi, average_volume=average_volume, reason="Average volume ≤400K")
        if rsi <= RSI_MIN:
            return MarketResult(ticker, False, rsi=rsi, average_volume=average_volume, reason="RSI ≤50")

        annual = _rows(_get("income-statement-growth", ticker, period="annual", limit=1))
        quarterly = _rows(_get("income-statement-growth", ticker, period="quarter", limit=1))
        balance = _rows(_get("balance-sheet-statement", ticker, period="quarter", limit=1))
        eps_growth = _number(annual[0], "growthEPS", "epsGrowth") if annual else None
        sales_growth = _number(quarterly[0], "growthRevenue", "revenueGrowth") if quarterly else None
        debt = _number(balance[0], "longTermDebt", "longTermDebtNoncurrent") if balance else None
        equity = _number(balance[0], "totalStockholdersEquity", "totalEquity") if balance else None
        debt_equity = debt / equity if debt is not None and equity and equity > 0 else None

        metrics = dict(eps_growth=eps_growth, sales_growth=sales_growth, debt_equity=debt_equity,
                       rsi=rsi, average_volume=average_volume)
        if eps_growth is None or sales_growth is None or debt_equity is None:
            return MarketResult(ticker, False, **metrics, reason="Missing fundamental data")
        if eps_growth <= EPS_GROWTH_MIN:
            return MarketResult(ticker, False, **metrics, reason="EPS growth ≤25%")
        if sales_growth <= SALES_GROWTH_MIN:
            return MarketResult(ticker, False, **metrics, reason="Sales growth ≤25%")
        if debt_equity >= DEBT_EQUITY_MAX:
            return MarketResult(ticker, False, **metrics, reason="LT debt/equity ≥0.10")
        return MarketResult(ticker, True, **metrics, reason="Passed all filters")
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        detail = ""
        if exc.response is not None:
            try:
                payload = exc.response.json()
                if isinstance(payload, dict):
                    detail = str(payload.get("Error Message") or payload.get("error") or payload.get("message") or "")
            except ValueError:
                detail = ""
        suffix = f": {detail[:90]}" if detail else ""
        return MarketResult(ticker, False, reason=f"FMP HTTP {status}{suffix}")
    except Exception as exc:
        return MarketResult(ticker, False, reason=f"Data unavailable: {type(exc).__name__}")


def screen_tickers(tickers: list[str], workers: int = 5) -> dict[str, MarketResult]:
    unique = list(dict.fromkeys(tickers))
    results: dict[str, MarketResult] = {}
    with ThreadPoolExecutor(max_workers=min(workers, max(1, len(unique)))) as pool:
        future_map = {pool.submit(screen_ticker, ticker): ticker for ticker in unique}
        for future in as_completed(future_map):
            result = future.result()
            results[result.ticker] = result
    return results
