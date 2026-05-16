"""
Volume Profile builder — pure Python, no C++ dependency.

Core logic ported from index_server/utils/ib_fallback.py (_poc_from_ohlcv).
Extended with VAH / VAL (70% value area) computation.

Functions
---------
build_profile(df, tick_size)        → (bins, prices) numpy arrays
compute_poc(bins, prices)           → float
compute_value_area(bins, prices, pct=0.70) → (vah, val)
compute_vp(df, tick_size, va_pct)   → dict with poc, vah, val, bins, prices
"""

import numpy as np
import pandas as pd


def build_profile(df: pd.DataFrame, tick_size: float = 0.05) -> tuple[np.ndarray, np.ndarray]:
    """
    Build a volume profile histogram from 1-min OHLCV bars.
    Each bar's volume is distributed uniformly across its high-low range.

    Returns
    -------
    bins   : volume at each price level
    prices : price at each bin (mid-point)
    """
    if df.empty:
        return np.array([]), np.array([])

    low_min  = float(df["low"].min())
    high_max = float(df["high"].max())

    if high_max <= low_min:
        return np.array([]), np.array([])

    num_bins = int((high_max - low_min) / tick_size) + 1
    num_bins = min(num_bins, 10_000)   # safety cap
    bins = np.zeros(num_bins, dtype=np.float64)

    for _, row in df.iterrows():
        lo  = float(row["low"])
        hi  = float(row["high"])
        vol = float(row["volume"])
        if vol <= 0:
            vol = 1.0

        lo_bin = max(0, int((lo - low_min) / tick_size))
        hi_bin = min(num_bins - 1, int((hi - low_min) / tick_size))
        n = hi_bin - lo_bin + 1
        if n <= 0:
            continue
        bins[lo_bin: hi_bin + 1] += vol / n

    prices = np.array([round(low_min + i * tick_size, 2) for i in range(num_bins)])
    return bins, prices


def compute_poc(bins: np.ndarray, prices: np.ndarray) -> float:
    """Return the Price of Control (price bin with highest volume)."""
    if bins.size == 0:
        return 0.0
    return float(prices[int(np.argmax(bins))])


def compute_value_area(
    bins: np.ndarray,
    prices: np.ndarray,
    va_pct: float = 0.70,
) -> tuple[float, float]:
    """
    Compute Value Area High (VAH) and Value Area Low (VAL).
    Starts at POC and expands outward until va_pct of total volume is enclosed.

    Returns (vah, val).
    """
    if bins.size == 0:
        return 0.0, 0.0

    total_vol   = bins.sum()
    target_vol  = total_vol * va_pct
    poc_idx     = int(np.argmax(bins))

    lo_idx = poc_idx
    hi_idx = poc_idx
    enclosed   = bins[poc_idx]

    while enclosed < target_vol:
        can_go_up   = hi_idx + 1 < len(bins)
        can_go_down = lo_idx - 1 >= 0

        if not can_go_up and not can_go_down:
            break

        up_vol   = bins[hi_idx + 1] if can_go_up   else -1
        down_vol = bins[lo_idx - 1] if can_go_down else -1

        if up_vol >= down_vol:
            hi_idx  += 1
            enclosed += bins[hi_idx]
        else:
            lo_idx  -= 1
            enclosed += bins[lo_idx]

    return float(prices[hi_idx]), float(prices[lo_idx])


def compute_vp(
    df: pd.DataFrame,
    tick_size: float = 0.05,
    va_pct: float = 0.70,
) -> dict:
    """
    Full volume profile for a given OHLCV DataFrame.

    Returns
    -------
    {
        poc   : float,
        vah   : float,
        val   : float,
        bins  : np.ndarray,   # volume per price level
        prices: np.ndarray,   # price at each bin
        total_volume: float,
    }
    """
    bins, prices = build_profile(df, tick_size)

    if bins.size == 0:
        return {"poc": 0.0, "vah": 0.0, "val": 0.0,
                "bins": bins, "prices": prices, "total_volume": 0.0}

    poc        = compute_poc(bins, prices)
    vah, val   = compute_value_area(bins, prices, va_pct)

    return {
        "poc"          : poc,
        "vah"          : vah,
        "val"          : val,
        "bins"         : bins,
        "prices"       : prices,
        "total_volume" : float(bins.sum()),
    }
