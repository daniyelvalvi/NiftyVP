"""
Build POC zones for every trading day in the active period.

Output: Data/NIFTY_202603_ZONES.feather
  analysis_date | period | source | poc | zone_high | zone_low

Usage in backtest:
  zones = pd.read_feather("Data/NIFTY_202603_ZONES.feather")
  day_zones = zones[zones["analysis_date"] == pd.Timestamp("2026-03-10")]
"""

import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from poc_zones import get_all_zones

DATA_DIR      = os.path.join(os.path.dirname(__file__), "..", "Data")
CONTRACT_FILE = os.path.join(DATA_DIR, "NIFTY_202603_FUT_1min.feather")
OUTPUT_FILE   = os.path.join(DATA_DIR, "NIFTY_202603_ZONES.feather")

TRADE_START   = pd.Timestamp("2026-02-25")
TRADE_END     = pd.Timestamp("2026-03-30")


def main():
    df = pd.read_feather(CONTRACT_FILE)

    trading_days = sorted(
        d for d in df["timestamp"].dt.normalize().unique()
        if TRADE_START <= pd.Timestamp(d) <= TRADE_END
    )
    print(f"Computing zones for {len(trading_days)} trading days...")

    rows = []
    for day in trading_days:
        day_ts = pd.Timestamp(day)
        zones  = get_all_zones(df, day_ts)

        for z in zones["daily"]:
            rows.append({"analysis_date": day_ts, "period": "daily",
                         "source": str(z["date"]), "poc": z["poc"],
                         "zone_high": z["zone_high"], "zone_low": z["zone_low"]})

        for z in zones["weekly"]:
            rows.append({"analysis_date": day_ts, "period": "weekly",
                         "source": z["week"], "poc": z["poc"],
                         "zone_high": z["zone_high"], "zone_low": z["zone_low"]})

        for z in zones["monthly"]:
            rows.append({"analysis_date": day_ts, "period": "monthly",
                         "source": z["month"], "poc": z["poc"],
                         "zone_high": z["zone_high"], "zone_low": z["zone_low"]})

        print(f"  {day_ts.date()}  daily={len(zones['daily'])}  "
              f"weekly={len(zones['weekly'])}  monthly={len(zones['monthly'])}")

    result = pd.DataFrame(rows)
    result["poc"]       = result["poc"].astype("float32")
    result["zone_high"] = result["zone_high"].astype("float32")
    result["zone_low"]  = result["zone_low"].astype("float32")
    result = result.sort_values(["analysis_date", "period", "source"]).reset_index(drop=True)

    result.to_feather(OUTPUT_FILE)
    print(f"\nSaved: {OUTPUT_FILE}  ({len(result):,} rows)")


if __name__ == "__main__":
    main()
