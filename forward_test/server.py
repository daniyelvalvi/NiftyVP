"""
Forward Test Server — All NIFTY Futures Contracts
Loads data on demand per selected contract.

Run:  python server.py
Open: http://localhost:5050
"""

import os
import re
import json
import calendar as cal
import pandas as pd
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)

BASE_DIR    = os.path.join(os.path.dirname(__file__), "..")
DATA_DIR    = os.path.join(BASE_DIR, "Data")
ZONES_DIR   = os.path.join(DATA_DIR, "Zones")
HISTORY_DAYS = 5


def to_unix(ts):
    return cal.timegm(ts.timetuple())


def bars_from_df(df):
    df = df.dropna(subset=["open", "high", "low", "close"])
    return [{"time" : to_unix(r.timestamp),
              "open" : round(float(r.open),  2),
              "high" : round(float(r.high),  2),
              "low"  : round(float(r.low),   2),
              "close": round(float(r.close), 2)}
             for r in df.itertuples()]


def agg_5min(df):
    return (df.set_index("timestamp")
              .resample("5min")
              .agg(open=("open","first"), high=("high","max"),
                   low=("low","min"), close=("close","last"))
              .dropna().reset_index())


# ── Scan all available contracts at startup ───────────────────────────────────

def scan_contracts():
    pattern = re.compile(r"NIFTY_(\d{6})_ZONES\.feather$")
    contracts = []
    for fname in sorted(os.listdir(ZONES_DIR)):
        m = pattern.match(fname)
        if not m:
            continue
        yyyymm   = m.group(1)
        fut_file = os.path.join(DATA_DIR, f"NIFTY_{yyyymm}_FUT_1min.feather")
        if not os.path.exists(fut_file):
            continue

        # Read only analysis_date column for speed
        zdf          = pd.read_feather(os.path.join(ZONES_DIR, fname), columns=["analysis_date"])
        active_start = zdf["analysis_date"].min().date()
        active_end   = zdf["analysis_date"].max().date()

        year  = int(yyyymm[:4])
        month = int(yyyymm[4:])
        month_name = cal.month_abbr[month].upper()

        contracts.append({
            "yyyymm"      : yyyymm,
            "label"       : f"{month_name} {year}",
            "active_start": str(active_start),
            "active_end"  : str(active_end),
        })

    return contracts


print("Scanning contracts...")
CONTRACTS = scan_contracts()
print(f"  Found {len(CONTRACTS)} contracts")


# ── Load candles + zones for a specific contract (on demand) ──────────────────

def load_contract(yyyymm):
    active_start = next(c["active_start"] for c in CONTRACTS if c["yyyymm"] == yyyymm)
    active_end   = next(c["active_end"]   for c in CONTRACTS if c["yyyymm"] == yyyymm)

    t_start = pd.Timestamp(active_start)
    t_end   = pd.Timestamp(active_end)

    df = pd.read_feather(os.path.join(DATA_DIR, f"NIFTY_{yyyymm}_FUT_1min.feather"))

    # History: last N trading days before active start
    hist_df    = df[df["timestamp"] < t_start].copy()
    hist_dates = sorted(hist_df["timestamp"].dt.date.unique())[-HISTORY_DAYS:]
    hist_df    = hist_df[hist_df["timestamp"].dt.date.isin(hist_dates)]
    history_1min = bars_from_df(hist_df)
    history_5min = bars_from_df(agg_5min(hist_df))

    # Replay: active period grouped by date
    rep_df = df[(df["timestamp"] >= t_start) &
                (df["timestamp"] <= t_end + pd.Timedelta(hours=23))].copy()

    replay_1min, replay_5min = {}, {}
    for d, grp in rep_df.groupby(rep_df["timestamp"].dt.date):
        key = str(d)
        replay_1min[key] = bars_from_df(grp)
        replay_5min[key] = bars_from_df(agg_5min(grp))

    # Zones
    zones_df = pd.read_feather(os.path.join(ZONES_DIR, f"NIFTY_{yyyymm}_ZONES.feather"))
    zones_by_date = {}
    for d, grp in zones_df.groupby(zones_df["analysis_date"].dt.date):
        zones_by_date[str(d)] = [
            {"period"   : r.period,
             "source"   : r.source,
             "poc"      : round(float(r.poc),       2),
             "zone_high": round(float(r.zone_high), 2),
             "zone_low" : round(float(r.zone_low),  2)}
            for r in grp.itertuples()
        ]

    return {
        "history_1min": history_1min,
        "history_5min": history_5min,
        "replay_1min" : replay_1min,
        "replay_5min" : replay_5min,
        "zones"       : zones_by_date,
        "trading_days": sorted(replay_1min.keys()),
    }


# ── HTML template ─────────────────────────────────────────────────────────────

TEMPLATE = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Forward Test — NIFTY Futures</title>
<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>
<script>
const INITIAL_YYYYMM = "{{ default_yyyymm }}";
const INITIAL_DATA   = {{ initial_data|safe }};
</script>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  background: #131722; color: #d1d4dc;
  font-family: 'Courier New', monospace;
  height: 100vh; display: flex; flex-direction: column; overflow: hidden;
}
#toolbar {
  padding: 7px 14px; background: #1e222d; border-bottom: 1px solid #2a2e39;
  display: flex; align-items: center; gap: 12px; flex-shrink: 0; flex-wrap: wrap;
}
.label { font-size: 13px; font-weight: bold; color: #fff; letter-spacing: 1px; }
.sep   { color: #2a2e39; font-size: 18px; }

select#contractSelect {
  background: #131722; color: #d1d4dc; border: 1px solid #2a2e39;
  padding: 4px 8px; border-radius: 3px; font-family: inherit; font-size: 12px;
  cursor: pointer; outline: none;
}
select#contractSelect:hover { border-color: #787b86; }

.tf-btn {
  padding: 4px 11px; border-radius: 3px; border: 1px solid #2a2e39;
  background: transparent; color: #787b86; cursor: pointer;
  font-family: inherit; font-size: 12px;
}
.tf-btn.active { background: #2962ff; border-color: #2962ff; color: #fff; }
.tf-btn:hover:not(.active) { border-color: #787b86; color: #d1d4dc; }

.ctrl-btn {
  padding: 5px 13px; border-radius: 3px; border: none; cursor: pointer;
  font-family: inherit; font-size: 12px; font-weight: bold;
}
#btnNext    { background: #2962ff; color: #fff; }
#btnNextDay { background: #363a45; color: #d1d4dc; }
#btnPlay    { background: #26a69a; color: #fff; min-width: 80px; }
#btnReset   { background: #ef5350; color: #fff; }
.ctrl-btn:disabled { opacity: 0.4; cursor: not-allowed; }

#dateinfo .dval { color: #2962ff; font-weight: bold; font-size: 12px; }
#dateinfo .tval { color: #26a69a; font-weight: bold; font-size: 12px; }

.speed-wrap { display: flex; align-items: center; gap: 6px; font-size: 11px; color: #787b86; }
#speed { width: 70px; accent-color: #2962ff; cursor: pointer; }

.ztoggle { display: flex; align-items: center; gap: 5px; font-size: 11px; cursor: pointer; user-select: none; }
.zdot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

#loadingOverlay {
  position: absolute; inset: 0; background: rgba(19,23,34,0.85);
  display: none; align-items: center; justify-content: center;
  font-size: 16px; color: #d1d4dc; z-index: 10; letter-spacing: 2px;
}
#loadingOverlay.show { display: flex; }

#chart { flex: 1; min-height: 0; position: relative; }

#statusbar {
  padding: 4px 14px; background: #1e222d; border-top: 1px solid #2a2e39;
  font-size: 11px; color: #787b86; display: flex; gap: 24px; flex-shrink: 0;
}
#statusbar b { color: #d1d4dc; }
</style>
</head>
<body>

<div id="toolbar">
  <span class="label">NIFTY FUT</span>
  <span class="sep">|</span>

  <select id="contractSelect" onchange="loadContract(this.value)">
    {% for c in contracts_list %}
    <option value="{{ c.yyyymm }}"
      {% if loop.last %}selected{% endif %}>
      {{ c.label }} &nbsp;({{ c.active_start }} → {{ c.active_end }})
    </option>
    {% endfor %}
  </select>

  <span class="sep">|</span>

  <button class="tf-btn active" id="btn1min" onclick="setTimeframe('1min')">1min</button>
  <button class="tf-btn"        id="btn5min" onclick="setTimeframe('5min')">5min</button>

  <span class="sep">|</span>

  <div id="dateinfo">
    📅 <span class="dval" id="infoDate">--</span>
    &nbsp;⏰ <span class="tval" id="infoTime">--</span>
  </div>

  <span class="sep">|</span>

  <button class="ctrl-btn" id="btnNext"    onclick="nextBar()">▶ Next</button>
  <button class="ctrl-btn" id="btnNextDay" onclick="nextDay()">⏭ Next Day</button>
  <button class="ctrl-btn" id="btnPlay"    onclick="togglePlay()">▶▶ Play</button>
  <button class="ctrl-btn" id="btnReset"   onclick="reset()">↺ Reset</button>

  <span class="sep">|</span>

  <div class="speed-wrap">Speed
    <input type="range" id="speed" min="1" max="9" value="5">
  </div>

  <span class="sep">|</span>

  <label class="ztoggle"><input type="checkbox" id="chkDaily"   checked onchange="toggleZone('daily')">  <span class="zdot" style="background:#2196F3"></span> Daily</label>
  <label class="ztoggle"><input type="checkbox" id="chkWeekly"  checked onchange="toggleZone('weekly')"> <span class="zdot" style="background:#FF9800"></span> Weekly</label>
  <label class="ztoggle"><input type="checkbox" id="chkMonthly" checked onchange="toggleZone('monthly')"><span class="zdot" style="background:#9C27B0"></span> Monthly</label>
</div>

<div id="chart">
  <div id="loadingOverlay">Loading contract data...</div>
</div>

<div id="statusbar">
  <span>Day <b id="sbDay">-</b> / <b id="sbTotal">-</b></span>
  <span>Bar <b id="sbBar">0</b> / <b id="sbTotalBars">-</b></span>
  <span>Daily: <b id="sbD">-</b> &nbsp; Weekly: <b id="sbW">-</b> &nbsp; Monthly: <b id="sbM">-</b></span>
  <span style="margin-left:auto; color:#363a45">Grey = pre-expiry history</span>
</div>

<script>
const CONTRACTS = {{ contracts|safe }};

const ZONE_COLORS = { daily:'#2196F3', weekly:'#FF9800', monthly:'#9C27B0' };
const ZONE_WIDTH  = { daily:1, weekly:1, monthly:2 };
const SPEEDS      = [800,500,300,200,120,80,50,30,16];

// ── Chart setup (created once, reused across contract loads) ──────────────────
const chart = LightweightCharts.createChart(document.getElementById('chart'), {
  autoSize : true,
  layout   : { background:{ color:'#131722' }, textColor:'#d1d4dc' },
  grid     : { vertLines:{ color:'#1e222d' }, horzLines:{ color:'#1e222d' } },
  crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
  timeScale: { timeVisible:true, secondsVisible:false, borderColor:'#2a2e39', rightOffset:12 },
  rightPriceScale: { borderColor:'#2a2e39' },
});

const histSeries = chart.addCandlestickSeries({
  upColor:'#3d4d5c', downColor:'#3d4d5c',
  borderUpColor:'#4a5d6e', borderDownColor:'#4a5d6e',
  wickUpColor:'#4a5d6e', wickDownColor:'#4a5d6e',
});

const candleSeries = chart.addCandlestickSeries({
  upColor:'#26a69a', downColor:'#ef5350',
  borderUpColor:'#26a69a', borderDownColor:'#ef5350',
  wickUpColor:'#26a69a', wickDownColor:'#ef5350',
});

// ── State ─────────────────────────────────────────────────────────────────────
let HISTORY_1MIN = [], HISTORY_5MIN = [];
let REPLAY_1MIN  = {}, REPLAY_5MIN  = {};
let ZONES_BY_DATE= {};
let TRADING_DAYS = [];
let CHART_T0     = 0, CHART_T1 = 0;

let timeframe = '1min';
let dayIdx    = 0;
let barIdx    = 0;
let isPlaying = false;
let playTimer = null;

let zoneLines   = { daily:[], weekly:[], monthly:[] };
let zoneVisible = { daily:true, weekly:true, monthly:true };

function getReplay()  { return timeframe === '1min' ? REPLAY_1MIN  : REPLAY_5MIN; }
function getHistory() { return timeframe === '1min' ? HISTORY_1MIN : HISTORY_5MIN; }
function currentDay() { return TRADING_DAYS[dayIdx]; }
function dayBars()    { return (getReplay()[currentDay()] || []); }

// ── Zone management (LineSeries — stays visible at any zoom) ──────────────────
function makeZoneSeries(z) {
  const s = chart.addLineSeries({
    color                  : ZONE_COLORS[z.period],
    lineWidth              : ZONE_WIDTH[z.period],
    lineStyle              : LightweightCharts.LineStyle.Solid,
    priceLineVisible       : false,
    lastValueVisible       : z.period !== 'daily',
    crosshairMarkerVisible : false,
    title                  : z.period !== 'daily' ? z.period[0].toUpperCase()+' '+z.source : '',
    autoscaleInfoProvider  : () => null,
  });
  s.setData([{ time: CHART_T0, value: z.poc }, { time: CHART_T1, value: z.poc }]);
  return s;
}

function clearZones(period) {
  (period ? [period] : ['daily','weekly','monthly']).forEach(p => {
    zoneLines[p].forEach(s => chart.removeSeries(s));
    zoneLines[p] = [];
  });
}

function drawZones(day) {
  clearZones();
  const zones = ZONES_BY_DATE[day] || [];
  zones.forEach(z => {
    if (!zoneVisible[z.period]) return;
    zoneLines[z.period].push(makeZoneSeries(z));
  });
  document.getElementById('sbD').textContent = zones.filter(z=>z.period==='daily').length;
  document.getElementById('sbW').textContent = zones.filter(z=>z.period==='weekly').length;
  document.getElementById('sbM').textContent = zones.filter(z=>z.period==='monthly').length;
}

function toggleZone(period) {
  zoneVisible[period] = !zoneVisible[period];
  clearZones(period);
  if (zoneVisible[period]) {
    (ZONES_BY_DATE[currentDay()] || [])
      .filter(z => z.period === period)
      .forEach(z => zoneLines[period].push(makeZoneSeries(z)));
  }
}

// ── Info update ───────────────────────────────────────────────────────────────
function tsToTime(unix) {
  const d = new Date(unix * 1000);
  return String(d.getUTCHours()).padStart(2,'0') + ':' + String(d.getUTCMinutes()).padStart(2,'0');
}

function updateInfo() {
  const bars    = dayBars();
  const lastBar = barIdx > 0 ? bars[barIdx - 1] : null;
  document.getElementById('infoDate').textContent    = currentDay() || '--';
  document.getElementById('infoTime').textContent    = lastBar ? tsToTime(lastBar.time) : '09:14';
  document.getElementById('sbDay').textContent       = dayIdx + 1;
  document.getElementById('sbTotal').textContent     = TRADING_DAYS.length;
  document.getElementById('sbBar').textContent       = barIdx;
  document.getElementById('sbTotalBars').textContent = bars.length;
}

// ── Controls ──────────────────────────────────────────────────────────────────
function nextBar() {
  const bars = dayBars();
  if (barIdx < bars.length) {
    candleSeries.update(bars[barIdx]);
    barIdx++;
    updateInfo();
    chart.timeScale().scrollToRealTime();
  } else {
    if (dayIdx < TRADING_DAYS.length - 1) {
      dayIdx++;
      barIdx = 0;
      drawZones(currentDay());
      updateInfo();
    } else {
      stopPlay();
    }
  }
}

function nextDay() {
  const bars = dayBars();
  // Batch complete current day
  if (barIdx < bars.length) {
    const allSoFar = [
      ...TRADING_DAYS.slice(0, dayIdx).flatMap(d => getReplay()[d] || []),
      ...bars,
    ];
    candleSeries.setData(allSoFar);
    barIdx = bars.length;
    updateInfo();
  }
  if (dayIdx < TRADING_DAYS.length - 1) {
    dayIdx++;
    barIdx = 0;
    drawZones(currentDay());
    updateInfo();
    chart.timeScale().scrollToRealTime();
  }
}

function reset() {
  stopPlay();
  dayIdx = 0;
  barIdx = 0;
  candleSeries.setData([]);
  histSeries.setData(getHistory());
  drawZones(currentDay());
  updateInfo();
  chart.timeScale().scrollToRealTime();
}

function setTimeframe(tf) {
  const prevLastTime = barIdx > 0 ? (dayBars()[barIdx-1]||{}).time : null;
  timeframe = tf;
  document.getElementById('btn1min').classList.toggle('active', tf==='1min');
  document.getElementById('btn5min').classList.toggle('active', tf==='5min');

  const allShown = [
    ...TRADING_DAYS.slice(0, dayIdx).flatMap(d => getReplay()[d] || []),
    ...(prevLastTime ? (getReplay()[currentDay()]||[]).filter(b => b.time<=prevLastTime) : []),
  ];
  barIdx = (getReplay()[currentDay()]||[]).filter(b => prevLastTime ? b.time<=prevLastTime : false).length;
  histSeries.setData(getHistory());
  candleSeries.setData(allShown);
  drawZones(currentDay());
  updateInfo();
}

function togglePlay() {
  if (isPlaying) { stopPlay(); return; }
  isPlaying = true;
  document.getElementById('btnPlay').textContent = '⏸ Pause';
  document.getElementById('btnPlay').style.background = '#FF9800';
  tick();
}

function stopPlay() {
  isPlaying = false;
  clearTimeout(playTimer);
  document.getElementById('btnPlay').textContent = '▶▶ Play';
  document.getElementById('btnPlay').style.background = '#26a69a';
}

function tick() {
  if (!isPlaying) return;
  nextBar();
  playTimer = setTimeout(tick, SPEEDS[parseInt(document.getElementById('speed').value)-1] || 200);
}

function setControlsDisabled(disabled) {
  ['btnNext','btnNextDay','btnPlay','btnReset','btn1min','btn5min'].forEach(id => {
    document.getElementById(id).disabled = disabled;
  });
}

// ── Contract loader ───────────────────────────────────────────────────────────
async function loadContract(yyyymm) {
  stopPlay();
  setControlsDisabled(true);
  document.getElementById('loadingOverlay').classList.add('show');

  try {
    const resp = await fetch(`/api/data/${yyyymm}`);
    const data = await resp.json();
    applyData(data);
  } catch(e) {
    console.error('Failed to load contract:', e);
  } finally {
    document.getElementById('loadingOverlay').classList.remove('show');
    setControlsDisabled(false);
  }
}

// ── Init: apply inline data directly (no fetch needed on first load) ──────────
function applyData(data) {
  HISTORY_1MIN  = data.history_1min;
  HISTORY_5MIN  = data.history_5min;
  REPLAY_1MIN   = data.replay_1min;
  REPLAY_5MIN   = data.replay_5min;
  ZONES_BY_DATE = data.zones;
  TRADING_DAYS  = data.trading_days;

  CHART_T0 = HISTORY_1MIN.length ? HISTORY_1MIN[0].time : 0;
  const lastDay  = TRADING_DAYS[TRADING_DAYS.length - 1];
  const lastBars = REPLAY_1MIN[lastDay] || [];
  CHART_T1 = lastBars.length ? lastBars[lastBars.length-1].time : CHART_T0;

  dayIdx = 0; barIdx = 0;
  clearZones();
  histSeries.setData(HISTORY_1MIN);
  candleSeries.setData([]);
  drawZones(currentDay());
  updateInfo();
  chart.timeScale().scrollToRealTime();
}

document.getElementById('contractSelect').value = INITIAL_YYYYMM;
applyData(INITIAL_DATA);
</script>
</body>
</html>"""


@app.route("/")
def index():
    import jinja2
    default_yyyymm = CONTRACTS[-1]["yyyymm"]
    initial_data   = load_contract(default_yyyymm)
    tmpl = jinja2.Environment().from_string(TEMPLATE)
    return tmpl.render(
        contracts_list=CONTRACTS,
        contracts=json.dumps(CONTRACTS),
        default_yyyymm=default_yyyymm,
        initial_data=json.dumps(initial_data),
    )


@app.route("/api/data/<yyyymm>")
def api_data(yyyymm):
    if not re.match(r"^\d{6}$", yyyymm):
        return jsonify({"error": "invalid"}), 400
    try:
        return jsonify(load_contract(yyyymm))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print(f"Starting server at http://localhost:5050  ({len(CONTRACTS)} contracts available)")
    app.run(host="0.0.0.0", port=5050, debug=False)
