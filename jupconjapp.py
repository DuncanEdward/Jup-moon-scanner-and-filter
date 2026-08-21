from __future__ import annotations
import csv, io, os
from collections import Counter
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo
from flask import Flask, Response, render_template, request
from data_store import load_companies
from engine import find_snapshot_matches, zodiac_position
from market_data import configured as market_data_configured, screen_tickers

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-on-render")

TIME_OPTIONS = [f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in (0, 30)]

def scan_values():
    selected_date = datetime.strptime(request.values.get("scan_date", date.today().isoformat()), "%Y-%m-%d").date()
    maximum_orb = min(5.0, max(0.0, float(request.values.get("orb", "4.5"))))
    selected_time = request.values.get("scan_time", "09:30")
    if selected_time not in TIME_OPTIONS:
        selected_time = "09:30"
    hour, minute = (int(part) for part in selected_time.split(":"))
    market_open = datetime.combine(selected_date, time(hour, minute), ZoneInfo("America/New_York"))
    ticker_query = request.values.get("ticker", "").strip().upper()
    return selected_date, maximum_orb, market_open, ticker_query, selected_time

def selected_companies(ticker_query):
    companies = load_companies()
    if not ticker_query: return companies
    terms = {item.strip() for item in ticker_query.split(",") if item.strip()}
    return [row for row in companies if row["ticker"].upper() in terms]

def market_value(value, style):
    if value is None:
        return "—"
    return style.format(value)

def result_row(item, market):
    return {
        "ticker": item.ticker, "company": item.company, "natal_date": item.natal_date,
        "jupiter": zodiac_position(item.natal_jupiter), "moon": zodiac_position(item.moon_longitude),
        "orb": f"{item.orb:.4f}°", "phase": item.phase,
        "eps_growth": market_value(market.eps_growth, "{:.1%}") if market else "—",
        "sales_growth": market_value(market.sales_growth, "{:.1%}") if market else "—",
        "debt_equity": market_value(market.debt_equity, "{:.3f}") if market else "—",
        "rsi": market_value(market.rsi, "{:.1f}") if market else "—",
        "average_volume": market_value(market.average_volume, "{:,.0f}") if market else "—",
        "reason": market.reason if market else "Market data unavailable",
    }

@app.get("/health")
def health(): return {"status": "ok", "companies": len(load_companies())}

@app.route("/", methods=["GET", "POST"])
def index():
    companies = load_companies()
    selected_date, maximum_orb, market_open, ticker_query, selected_time = scan_values()
    results = []
    rejected_results = []
    scan_summary = None
    if request.method == "POST":
        matches = [item for item in find_snapshot_matches(
            selected_companies(ticker_query), market_open.astimezone(timezone.utc), maximum_orb
        ) if item.phase == "Applying"]
        candidate_count = len(matches)
        if market_data_configured():
            screens = screen_tickers([item.ticker for item in matches])
            passed_matches = [item for item in matches if screens.get(item.ticker) and screens[item.ticker].passed]
            rejected_matches = [item for item in matches if not screens.get(item.ticker) or not screens[item.ticker].passed]
            reasons = Counter(result.reason for result in screens.values() if not result.passed)
            scan_summary = {"candidates": candidate_count, "checked": len(screens),
                            "passed": len(passed_matches), "reasons": reasons.most_common(5)}
        else:
            screens = {}
            passed_matches = []
            rejected_matches = matches
            scan_summary = {"candidates": candidate_count, "checked": 0, "passed": 0,
                            "reasons": [("FMP_API_KEY is not configured", candidate_count)]}
        results = [result_row(item, screens.get(item.ticker)) for item in passed_matches]
        rejected_results = [result_row(item, screens.get(item.ticker)) for item in rejected_matches]
    return render_template("index.html", company_count=len(companies), results=results,
                           selected_date=selected_date.isoformat(), orb=str(request.values.get("orb", "4.5")),
                           selected_time=selected_time, time_options=TIME_OPTIONS,
                           ticker=ticker_query, market_open=market_open.strftime("%A %d %B %Y, %H:%M %Z"),
                           market_data_ready=market_data_configured(), scan_summary=scan_summary,
                           rejected_results=rejected_results)

@app.post("/export")
def export_daily():
    selected_date, maximum_orb, market_open, ticker_query, selected_time = scan_values()
    matches = [item for item in find_snapshot_matches(
        selected_companies(ticker_query), market_open.astimezone(timezone.utc), maximum_orb
    ) if item.phase == "Applying"]
    screens = screen_tickers([item.ticker for item in matches]) if market_data_configured() else {}
    matches = [item for item in matches if screens.get(item.ticker) and screens[item.ticker].passed]
    output = io.StringIO(); writer = csv.writer(output)
    writer.writerow(["Ticker", "Company", "Natal date", "Natal Jupiter", "Moon", "Orb", "Phase", "EPS growth", "Sales growth", "LT debt/equity", "RSI(14)", "Average volume", "Snapshot"])
    for x in matches:
        market = screens[x.ticker]
        writer.writerow([x.ticker, x.company, x.natal_date, zodiac_position(x.natal_jupiter), zodiac_position(x.moon_longitude), f"{x.orb:.6f}", x.phase, market.eps_growth, market.sales_growth, market.debt_equity, market.rsi, market.average_volume, market_open.isoformat()])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=daily-moon-jupiter-{selected_date.isoformat()}.csv"})

if __name__ == "__main__": app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)
