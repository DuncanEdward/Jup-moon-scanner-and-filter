from __future__ import annotations
import io, os
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo
from flask import Flask, Response, render_template, request
from openpyxl import Workbook
from data_store import load_companies
from engine import find_snapshot_matches, zodiac_position

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-on-render")

TIME_OPTIONS = [f"{hour:02d}:{minute:02d}" for hour in range(24) for minute in (0, 30)]

def scan_values():
    selected_date = datetime.strptime(request.values.get("scan_date", date.today().isoformat()), "%Y-%m-%d").date()
    minimum_orb = min(5.0, max(0.0, float(request.values.get("min_orb", "0.0"))))
    maximum_orb = min(5.0, max(minimum_orb, float(request.values.get("orb", "4.5"))))
    selected_time = request.values.get("scan_time", "09:30")
    if selected_time not in TIME_OPTIONS:
        selected_time = "09:30"
    hour, minute = (int(part) for part in selected_time.split(":"))
    market_open = datetime.combine(selected_date, time(hour, minute), ZoneInfo("America/New_York"))
    ticker_query = request.values.get("ticker", "").strip().upper()
    return selected_date, minimum_orb, maximum_orb, market_open, ticker_query, selected_time

def selected_companies(ticker_query):
    companies = load_companies()
    if not ticker_query: return companies
    terms = {item.strip() for item in ticker_query.split(",") if item.strip()}
    return [row for row in companies if row["ticker"].upper() in terms]

def result_row(item):
    return {
        "ticker": item.ticker, "company": item.company, "natal_date": item.natal_date,
        "jupiter": zodiac_position(item.natal_jupiter), "moon": zodiac_position(item.moon_longitude),
        "orb": f"{item.orb:.4f}°", "phase": item.phase,
    }

@app.get("/health")
def health(): return {"status": "ok", "companies": len(load_companies())}

@app.route("/", methods=["GET", "POST"])
def index():
    companies = load_companies()
    selected_date, minimum_orb, maximum_orb, market_open, ticker_query, selected_time = scan_values()
    results = []
    scan_summary = None
    ticker_text = ""
    finviz_url = "https://finviz.com/screener.ashx?v=111"
    if request.method == "POST":
        matches = [item for item in find_snapshot_matches(
            selected_companies(ticker_query), market_open.astimezone(timezone.utc), maximum_orb
        ) if item.phase == "Applying" and item.orb >= minimum_orb]
        results = [result_row(item) for item in matches]
        ticker_text = ",".join(item.ticker for item in matches)
        if ticker_text:
            finviz_url = f"https://finviz.com/screener.ashx?v=111&t={ticker_text}"
        scan_summary = {"candidates": len(matches)}
    return render_template("index.html", company_count=len(companies), results=results,
                           selected_date=selected_date.isoformat(), min_orb=str(request.values.get("min_orb", "0.0")),
                           orb=str(request.values.get("orb", "4.5")),
                           selected_time=selected_time, time_options=TIME_OPTIONS,
                           ticker=ticker_query, market_open=market_open.strftime("%A %d %B %Y, %H:%M %Z"),
                           scan_summary=scan_summary, ticker_text=ticker_text, finviz_url=finviz_url)

@app.post("/export")
def export_daily():
    selected_date, minimum_orb, maximum_orb, market_open, ticker_query, selected_time = scan_values()
    matches = [item for item in find_snapshot_matches(
        selected_companies(ticker_query), market_open.astimezone(timezone.utc), maximum_orb
    ) if item.phase == "Applying" and item.orb >= minimum_orb]
    workbook = Workbook(); sheet = workbook.active; sheet.title = "Applying conjunctions"
    sheet.append(["Ticker", "Company", "Natal date", "Natal Jupiter", "Moon", "Orb", "Phase", "Snapshot"])
    for x in matches:
        sheet.append([x.ticker, x.company, str(x.natal_date), zodiac_position(x.natal_jupiter), zodiac_position(x.moon_longitude), x.orb, x.phase, market_open.isoformat()])
    sheet.freeze_panes = "A2"; sheet.auto_filter.ref = sheet.dimensions
    for column, width in {"A": 14, "B": 38, "C": 14, "D": 22, "E": 22, "F": 12, "G": 14, "H": 30}.items():
        sheet.column_dimensions[column].width = width
    output = io.BytesIO(); workbook.save(output); output.seek(0)
    return Response(output.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename=applying-moon-jupiter-{selected_date.isoformat()}.xlsx"})

if __name__ == "__main__": app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=True)
