"""
VP Lines Strategy — POC Zone Builder
Matches Pine Script: Daily, Weekly & Monthly Footprint POC

For each trading day (analysis_date), computes:
  Daily POC zones   : each completed day in last 30 calendar days
  Weekly POC zones  : all completed weeks from data start (no drop-off)
  Monthly POC zones : all completed months from data start (no drop-off)

Bucketing (exact Pine Script match):
  price  = hlc3 = (high + low + close) / 3  per 1-min bar
  bucket = floor(hlc3 / row_size) * row_size + row_size/2
  POC    = bucket center with highest accumulated volume
  zone   = (poc - row_size/2 , poc + row_size/2)

Settings (matches Pine Script defaults):
  Daily   row_size = 28 pts   lookback = 30 calendar days
  Weekly  row_size = 10 pts   lookback = all from data start
  Monthly row_size = 20 pts   lookback = all from data start
"""

import pandas as pd
import numpy as np
from datetime import timedelta

# ── Settings (mirror Pine Script defaults) ────────────────────────────────────
ROW_SIZE_D  = 28
ROW_SIZE_W  = 10
ROW_SIZE_M  = 20
LOOKBACK_D  = 30   # calendar days


# ── Core bucketing (exact Pine Script logic) ──────────────────────────────────

def compute_poc(df_period: pd.DataFrame, row_size: float) -> float | None:
    """
    Compute POC for a given period's 1-min OHLCV bars.
    Uses hlc3 as price, buckets into row_size-wide bins, returns bucket center
    with highest volume.
    """
    if df_period.empty:
        return None

    hlc3 = (df_period["high"].values + df_period["low"].values + df_period["close"].values) / 3.0
    vol  = df_period["volume"].values.astype(np.float64)
    vol  = np.where(vol > 0, vol, 1.0)

    centers = np.floor(hlc3 / row_size) * row_size + row_size / 2.0

    unique_centers, inverse = np.unique(centers, return_inverse=True)
    accumulated = np.bincount(inverse, weights=vol)

    return float(round(unique_centers[int(np.argmax(accumulated))], 4))


def make_zone(poc: float, row_size: float) -> dict:
    """Return zone dict with poc, high and low of the band."""
    return {
        "poc"      : poc,
        "zone_high": round(poc + row_size / 2, 4),
        "zone_low" : round(poc - row_size / 2, 4),
    }


# ── Daily POC zones ───────────────────────────────────────────────────────────

def get_daily_pocs(df: pd.DataFrame, analysis_date: pd.Timestamp) -> list[dict]:
    """
    All completed daily POCs within the last 30 calendar days before analysis_date.
    Each day uses only that day's 1-min bars.
    """
    window_start = analysis_date - timedelta(days=LOOKBACK_D)
    zones = []

    # Group by date — only completed days strictly before analysis_date
    df["_date"] = df["timestamp"].dt.normalize()
    dates = sorted(df["_date"].unique())

    for d in dates:
        d_ts = pd.Timestamp(d)
        if d_ts >= analysis_date:
            continue                      # not completed yet
        if d_ts < window_start:
            continue                      # outside 30-day window

        day_df = df[df["_date"] == d]
        poc = compute_poc(day_df, ROW_SIZE_D)
        if poc is not None:
            z = make_zone(poc, ROW_SIZE_D)
            z["date"] = d_ts.date()
            z["period"] = "daily"
            zones.append(z)

    df.drop(columns=["_date"], inplace=True)
    return zones


# ── Weekly POC zones ──────────────────────────────────────────────────────────

def get_weekly_pocs(df: pd.DataFrame, analysis_date: pd.Timestamp) -> list[dict]:
    """
    All completed weekly POCs from data start up to analysis_date.
    Each week uses all 1-min bars in that ISO week.
    No drop-off — all weeks from contract start are included.
    """
    df["_week"] = df["timestamp"].dt.to_period("W")
    zones = []

    for week, week_df in df.groupby("_week"):
        week_end = week.end_time.normalize()
        if week_end >= analysis_date:
            continue                      # week not completed yet

        poc = compute_poc(week_df, ROW_SIZE_W)
        if poc is not None:
            z = make_zone(poc, ROW_SIZE_W)
            z["week"]   = str(week)
            z["period"] = "weekly"
            zones.append(z)

    df.drop(columns=["_week"], inplace=True)
    return zones


# ── Monthly POC zones ─────────────────────────────────────────────────────────

def get_monthly_pocs(df: pd.DataFrame, analysis_date: pd.Timestamp) -> list[dict]:
    """
    All completed monthly POCs from data start up to analysis_date.
    Each month uses all 1-min bars in that calendar month.
    No drop-off — all months from contract start are included.
    """
    df["_month"] = df["timestamp"].dt.to_period("M")
    zones = []

    for month, month_df in df.groupby("_month"):
        month_end = month.end_time.normalize()
        if month_end >= analysis_date:
            continue                      # month not completed yet

        poc = compute_poc(month_df, ROW_SIZE_M)
        if poc is not None:
            z = make_zone(poc, ROW_SIZE_M)
            z["month"]  = str(month)
            z["period"] = "monthly"
            zones.append(z)

    df.drop(columns=["_month"], inplace=True)
    return zones


# ── Master function ───────────────────────────────────────────────────────────

def get_all_zones(df: pd.DataFrame, analysis_date: str | pd.Timestamp) -> dict:
    """
    Returns all active POC zones for a given trading day.

    Args:
        df            : full contract 1-min OHLCV DataFrame
        analysis_date : the day you are trading (zones are built from data BEFORE this date)

    Returns:
        {
            "daily"  : [ {date, poc, zone_high, zone_low}, ... ],
            "weekly" : [ {week, poc, zone_high, zone_low}, ... ],
            "monthly": [ {month, poc, zone_high, zone_low}, ... ],
        }
    """
    analysis_date = pd.Timestamp(analysis_date).normalize()
    df = df.copy()

    return {
        "daily"  : get_daily_pocs(df, analysis_date),
        "weekly" : get_weekly_pocs(df, analysis_date),
        "monthly": get_monthly_pocs(df, analysis_date),
    }
