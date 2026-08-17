from pathlib import Path

from data_store import DATA_PATH, import_workbook, save_companies


source = Path("data/First trades.xlsx")
if not DATA_PATH.exists():
    if not source.exists():
        raise SystemExit("Missing data/First trades.xlsx")
    records = import_workbook(source, limit_to_primary=True)
    save_companies(records)
    print(f"Prepared {len(records):,} natal company records in {DATA_PATH}")
else:
    print(f"Using existing {DATA_PATH}")
