"""
Compute and store POC zones for ALL contracts.

For each contract:
  - Active trading period = day after previous contract's expiry → this contract's expiry
  - Zones computed only from this contract's own data
  - Saved to: Data/Zones/NIFTY_YYYYMM_ZONES.feather

Output columns: analysis_date | period | source | poc | zone_high | zone_low
"""

import os
import sys
import re
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from poc_zones import get_all_zones

DATA_DIR  = os.path.join(os.path.dirname(__file__), "..", "Data")
ZONES_DIR = os.path.join(DATA_DIR, "Zones")


def get_contract_files() -> list[tuple[str, str]]:
    """Return sorted list of (yyyymm, filepath) for all contract feather files."""
    pattern = re.compile(r"NIFTY_(\d{6})_FUT_1min\.feather$")
    files = []
    for fname in os.listdir(DATA_DIR):
        m = pattern.match(fname)
        if m:
            files.append((m.group(1), os.path.join(DATA_DIR, fname)))
    return sorted(files, key=lambda x: x[0])


def get_trading_days(df: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> list[pd.Timestamp]:
    dates = df["timestamp"].dt.normalize().drop_duplicates().sort_values()
    return [d for d in dates if start <= pd.Timestamp(d) <= end]


def flatten_zones(analysis_date: pd.Timestamp, zones: dict) -> list[dict]:
    rows = []
    for z in zones["daily"]:
        rows.append({"analysis_date": analysis_date, "period": "daily",
                     "source": str(z["date"]), "poc": z["poc"],
                     "zone_high": z["zone_high"], "zone_low": z["zone_low"]})
    for z in zones["weekly"]:
        rows.append({"analysis_date": analysis_date, "period": "weekly",
                     "source": z["week"], "poc": z["poc"],
                     "zone_high": z["zone_high"], "zone_low": z["zone_low"]})
    for z in zones["monthly"]:
        rows.append({"analysis_date": analysis_date, "period": "monthly",
                     "source": z["month"], "poc": z["poc"],
                     "zone_high": z["zone_high"], "zone_low": z["zone_low"]})
    return rows


def build_zones_for_contract(yyyymm: str, df: pd.DataFrame,
                              active_start: pd.Timestamp, active_end: pd.Timestamp):
    out_path = os.path.join(ZONES_DIR, f"NIFTY_{yyyymm}_ZONES.feather")

    if os.path.exists(out_path):
        print(f"  [SKIP] {yyyymm} already exists")
        return

    trading_days = get_trading_days(df, active_start, active_end)
    if not trading_days:
        print(f"  [WARN] {yyyymm} — no trading days in active period")
        return

    rows = []
    for day in trading_days:
        day_ts = pd.Timestamp(day)
        zones  = get_all_zones(df, day_ts)
        rows.extend(flatten_zones(day_ts, zones))

    if not rows:
        print(f"  [WARN] {yyyymm} — no zones computed")
        return

    result = pd.DataFrame(rows)
    result["poc"]       = result["poc"].astype("float32")
    result["zone_high"] = result["zone_high"].astype("float32")
    result["zone_low"]  = result["zone_low"].astype("float32")
    result = result.sort_values(["analysis_date", "period", "source"]).reset_index(drop=True)
    result.to_feather(out_path)

    print(f"  Saved {yyyymm}  |  {len(trading_days)} days  |  {len(result):,} zone rows  "
          f"|  {active_start.date()} → {active_end.date()}")


def main():
    os.makedirs(ZONES_DIR, exist_ok=True)

    contracts = get_contract_files()
    print(f"Found {len(contracts)} contracts\n")

    prev_last_date = None

    for i, (yyyymm, fpath) in enumerate(contracts):
        print(f"[{i+1:2}/{len(contracts)}] {yyyymm}")

        df = pd.read_feather(fpath)
        all_dates = sorted(df["timestamp"].dt.normalize().unique())

        last_date  = pd.Timestamp(all_dates[-1])
        first_date = pd.Timestamp(all_dates[0])

        # Active start = first trading day after previous contract's expiry
        if prev_last_date is None:
            # First contract — no previous, use first date in file
            active_start = first_date
        else:
            # First trading day strictly after previous contract's last date
            after = [d for d in all_dates if pd.Timestamp(d) > prev_last_date]
            if not after:
                print(f"  [WARN] {yyyymm} — no days after prev expiry, skipping")
                prev_last_date = last_date
                continue
            active_start = pd.Timestamp(after[0])

        active_end     = last_date
        prev_last_date = last_date

        build_zones_for_contract(yyyymm, df, active_start, active_end)

    print(f"\nDone. Zones saved in: {ZONES_DIR}")


if __name__ == "__main__":
    main()
