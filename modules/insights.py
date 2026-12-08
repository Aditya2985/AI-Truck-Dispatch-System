"""Time-window queries, fuel and route metrics, anomaly checks and chatbot context.

Time windows are anchored to the latest recorded data point, not the wall clock,
so every window shows data even when the simulation has been stopped for a while.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config
from database.db import db

TS_FORMAT = "%Y-%m-%d %H:%M:%S"

# label -> (length of window, aggregation bucket for trend charts)
WINDOWS = {
    "15 min": (timedelta(minutes=15), "30s"),
    "1 h": (timedelta(hours=1), "1min"),
    "6 h": (timedelta(hours=6), "5min"),
    "24 h": (timedelta(hours=24), "15min"),
    "2 days": (timedelta(days=2), "1h"),
    "6 days": (timedelta(days=6), "3h"),
    "10 days": (timedelta(days=10), "6h"),
    "15 days": (timedelta(days=15), "12h"),
    "20 days": (timedelta(days=20), "12h"),
    "25 days": (timedelta(days=25), "1D"),
    "30 days": (timedelta(days=30), "1D"),
}
WINDOW_LABELS = list(WINDOWS)
DEFAULT_WINDOW = "6 h"

# Above this many rows in a window, history is sampled evenly to keep pages fast.
MAX_ROWS = 20000
EFFICIENCY_FLAG_RATIO = 1.25
LOW_FUEL_PCT = 25

HISTORY_COLUMNS = ["truck_id", "timestamp", "location_x", "location_y", "fuel", "status"]

try:
    db.execute("CREATE INDEX IF NOT EXISTS idx_truck_history_ts ON truck_history(timestamp)")
except Exception:
    pass


# ---------------------------------------------------------------------------
# Time windows
# ---------------------------------------------------------------------------
CUSTOM_LABEL = "Custom range"

# Preset label -> length of window. Presets end at the latest data point.
WINDOWS = {
    "15 min": timedelta(minutes=15),
    "1 h": timedelta(hours=1),
    "6 h": timedelta(hours=6),
    "24 h": timedelta(hours=24),
    "2 days": timedelta(days=2),
    "6 days": timedelta(days=6),
    "10 days": timedelta(days=10),
    "15 days": timedelta(days=15),
    "20 days": timedelta(days=20),
    "25 days": timedelta(days=25),
    "30 days": timedelta(days=30),
}
WINDOW_LABELS = list(WINDOWS)
DEFAULT_WINDOW = "6 h"

# (bucket size in seconds, pandas frequency). Picks ~80 buckets for any window length.
BUCKETS = [
    (10, "10s"), (30, "30s"), (60, "1min"), (300, "5min"), (900, "15min"),
    (1800, "30min"), (3600, "1h"), (10800, "3h"), (21600, "6h"), (43200, "12h"),
    (86400, "1D"), (604800, "7D"),
]


def bucket_for(span):
    target = span.total_seconds() / 80
    for seconds, freq in BUCKETS:
        if seconds >= target:
            return freq
    return "7D"


@dataclass(frozen=True)
class Window:
    """start and end are UTC (the database basis). offset_hours shifts them to the user's time zone."""
    label: str
    start: datetime
    end: datetime
    offset_hours: float = 0.0

    @property
    def bucket(self):
        return bucket_for(self.end - self.start)

    @property
    def local_start(self):
        return self.start + timedelta(hours=self.offset_hours)

    @property
    def local_end(self):
        return self.end + timedelta(hours=self.offset_hours)


def anchor_time():
    row = db.fetchone("SELECT MAX(timestamp) AS t FROM truck_history")
    if row is None or row["t"] is None:
        return None
    return datetime.strptime(row["t"], TS_FORMAT)


def preset_window(label, offset=0.0):
    """A preset window ending at the latest recorded data point."""
    end = anchor_time() or datetime.now()
    span = WINDOWS.get(label, WINDOWS[DEFAULT_WINDOW])
    return Window(label, end - span, end, offset)


def last_n_window(amount, unit, offset=0.0):
    """The last N minutes, hours or days, ending at the latest data point."""
    end = anchor_time() or datetime.now()
    span = timedelta(**{unit: amount})
    return Window(f"Last {amount} {unit}", end - span, end, offset)


def range_window(start_utc, end_utc, offset=0.0):
    """An explicit range given in UTC. Raises ValueError if end is not after start."""
    if end_utc <= start_utc:
        raise ValueError("End must be after start.")
    return Window(CUSTOM_LABEL, start_utc, end_utc, offset)


def data_span():
    """Earliest and latest recorded times (UTC), or (None, None) if there is no history."""
    row = db.fetchone("SELECT MIN(timestamp) AS a, MAX(timestamp) AS b FROM truck_history")
    if row is None or row["a"] is None:
        return None, None
    return datetime.strptime(row["a"], TS_FORMAT), datetime.strptime(row["b"], TS_FORMAT)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
def load_history(win, truck_id=None):
    """History rows inside the window. Sampled evenly if the window is very large."""
    start, end = win.start, win.end
    clause = "timestamp >= ? AND timestamp <= ?"
    params = [start.strftime(TS_FORMAT), end.strftime(TS_FORMAT)]
    if truck_id:
        clause += " AND truck_id = ?"
        params.append(truck_id)

    total = db.fetchone(f"SELECT COUNT(*) AS n FROM truck_history WHERE {clause}", params)["n"]
    step = max(1, math.ceil(total / MAX_ROWS))

    rows = db.fetchall(
        f"SELECT {', '.join(HISTORY_COLUMNS)} FROM truck_history "
        f"WHERE {clause} AND id % ? = 0 ORDER BY timestamp",
        params + [step],
    )
    df = pd.DataFrame([dict(r) for r in rows], columns=HISTORY_COLUMNS)
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"]) + pd.Timedelta(hours=win.offset_hours)
    df.attrs["sampled_every"] = step
    return df


def get_trucks():
    from modules.simulation import ensure_schema  # local import: simulation imports the database
    ensure_schema()
    return pd.DataFrame([dict(r) for r in db.fetchall("SELECT * FROM trucks ORDER BY truck_id")])


COMMITTED_STATES = ("to_loader", "queued", "loading")


def loading_points(trucks, shovels):
    """One row per loading point, with clearly defined counts:
    status_now: 'Busy' if a truck is being loaded there, otherwise 'Free'.
    waiting:    trucks in the queue at this point (arrived, not yet loading).
    committed:  trucks assigned here that are still driving in, queued or loading.
    """
    cols = ["shovel_id", "status_now", "serving", "waiting", "committed", "loading_rate", "location_x", "location_y"]
    rows = []
    for _, s in shovels.iterrows():
        sid = s["shovel_id"]
        mine = trucks[trucks["assigned_shovel"] == sid] if not trucks.empty else trucks
        loading_now = mine[mine["state"] == "loading"] if not mine.empty else mine
        serving = str(loading_now["truck_id"].iloc[0]) if len(loading_now) else ""
        rows.append({
            "shovel_id": sid,
            "status_now": "Busy" if serving else "Free",
            "serving": serving,
            "waiting": int((mine["state"] == "queued").sum()) if not mine.empty else 0,
            "committed": int(mine["state"].isin(COMMITTED_STATES).sum()) if not mine.empty else 0,
            "loading_rate": float(s["loading_rate"]),
            "location_x": float(s["location_x"]),
            "location_y": float(s["location_y"]),
        })
    return pd.DataFrame(rows, columns=cols)


def free_loading_points(trucks, shovels):
    """Loading points not currently loading a truck."""
    lp = loading_points(trucks, shovels)
    return int((lp["status_now"] == "Free").sum()) if not lp.empty else 0


def travel_counts(trucks):
    """Travelling trucks split by load: loaded (heading to a dump) or empty (heading to a loader or fuel)."""
    if trucks.empty:
        return {"loaded": 0, "empty": 0}
    st_ = trucks["state"].astype(str)
    return {
        "loaded": int((st_ == "to_dump").sum()),
        "empty": int(st_.isin(["to_loader", "to_fuel"]).sum()),
    }


def get_shovels():
    from modules.simulation import simulation  # local import: simulation imports the database
    simulation.sync_queues()
    return pd.DataFrame([dict(r) for r in db.fetchall("SELECT * FROM shovels ORDER BY shovel_id")])


def downsample(group, max_points=300):
    """Evenly thin a truck's path so it stays readable on the map."""
    if len(group) <= max_points:
        return group
    idx = np.linspace(0, len(group) - 1, max_points).astype(int)
    return group.iloc[idx]


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def fuel_series(df, win):
    """Average fuel and fuel used per bucket. Fuel used counts only decreases;
    refuelling jumps are ignored."""
    cols = ["timestamp", "avg_fuel", "used"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    freq = win.bucket
    d = df.sort_values(["truck_id", "timestamp"]).copy()
    step = int(df.attrs.get("sampled_every", 1) or 1)
    gap = d.groupby("truck_id")["timestamp"].diff().dt.total_seconds()
    continuous = gap <= config.TRACKING_GAP_SECONDS * step
    d["used"] = ((-d.groupby("truck_id")["fuel"].diff()).clip(lower=0)
                 .where(continuous, 0).fillna(0))

    series = (
        d.set_index("timestamp")
        .groupby(pd.Grouper(freq=freq))
        .agg(avg_fuel=("fuel", "mean"), used=("used", "sum"))
        .dropna(subset=["avg_fuel"])
        .reset_index()
    )
    return series[cols]


def truck_metrics(df, window_hours=None):
    """Per-truck distance, fuel used and efficiency, counted only across continuous telemetry.

    A pair of records further apart than config.TRACKING_GAP_SECONDS (for example, when the
    app was closed) is a gap: no distance or fuel is counted across it. tracked_hours is the
    time the truck had continuous data; coverage_pct compares that with window_hours.
    """
    cols = ["truck_id", "samples", "distance", "fuel_used", "tracked_hours",
            "coverage_pct", "efficiency", "approximate"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    step = int(df.attrs.get("sampled_every", 1) or 1)
    gap_limit = config.TRACKING_GAP_SECONDS * step

    rows = []
    for truck_id, g in df.sort_values("timestamp").groupby("truck_id"):
        dt = g["timestamp"].diff().dt.total_seconds()
        continuous = dt <= gap_limit          # NaN for the first record, so it is excluded
        seg_distance = np.sqrt(g["location_x"].diff() ** 2 + g["location_y"].diff() ** 2)
        seg_fuel = (-g["fuel"].diff()).clip(lower=0)

        distance = float(seg_distance[continuous].sum())
        fuel_used = float(seg_fuel[continuous].sum())
        tracked = float(dt[continuous].sum()) / 3600
        coverage = round(tracked / window_hours * 100, 1) if window_hours else None
        efficiency = round(fuel_used / distance * 100, 3) if distance > 0 else None

        rows.append({
            "truck_id": truck_id,
            "samples": len(g),
            "distance": round(distance, 1),
            "fuel_used": round(fuel_used, 2),
            "tracked_hours": round(tracked, 2),
            "coverage_pct": coverage,
            "efficiency": efficiency,
            "approximate": step > 1,
        })
    return pd.DataFrame(rows, columns=cols)


def utilisation(df):
    """Share of recorded time each truck spent in each status (%)."""
    if df.empty:
        return pd.DataFrame()
    counts = df.groupby(["truck_id", df["status"].astype(str).str.title()]).size().unstack(fill_value=0)
    return (counts.div(counts.sum(axis=1), axis=0) * 100).round(1)


def status_mix(df):
    if df.empty:
        return pd.DataFrame(columns=["Status", "Records"])
    counts = df["status"].astype(str).str.title().value_counts().reset_index()
    counts.columns = ["Status", "Records"]
    return counts


def anomalies(metrics, trucks_now):
    """Flag trucks with unusually high fuel use per distance, and low fuel now."""
    found = []
    valid = metrics.dropna(subset=["efficiency"]) if not metrics.empty else metrics
    if len(valid) >= 3:
        median = float(valid["efficiency"].median())
        for _, row in valid.iterrows():
            if median > 0 and row["efficiency"] > EFFICIENCY_FLAG_RATIO * median:
                found.append({
                    "truck_id": row["truck_id"],
                    "type": "High fuel use",
                    "detail": (f"{config.fuel_litres(row['efficiency']):.2f} L per 100 distance units, "
                               f"fleet median {config.fuel_litres(median):.2f} L"),
                })
    if not trucks_now.empty:
        for _, t in trucks_now.iterrows():
            if float(t["fuel"]) < LOW_FUEL_PCT:
                found.append({
                    "truck_id": t["truck_id"],
                    "type": "Low fuel",
                    "detail": f"{float(t['fuel']):.1f}% fuel remaining",
                })
    return found


# ---------------------------------------------------------------------------
# Context for the assistant
# ---------------------------------------------------------------------------
def build_context(win, page, focus=None):
    """Snapshot of what the user is looking at, as plain data."""
    trucks = get_trucks()
    shovels = get_shovels()
    hist = load_history(win)
    metrics = truck_metrics(hist, window_hours=(win.end - win.start).total_seconds() / 3600)
    series = fuel_series(hist, win)
    lp = loading_points(trucks, shovels)
    travel = travel_counts(trucks)

    total_used = float(metrics["fuel_used"].sum()) if not metrics.empty else 0.0
    total_distance = float(metrics["distance"].sum()) if not metrics.empty else 0.0
    operating = int(trucks["status"].astype(str).str.lower().isin(config.OPERATING_STATUSES).sum()) if not trucks.empty else 0

    truck_rows = []
    for _, t in trucks.iterrows():
        truck_rows.append({
            "truck_id": t["truck_id"], "status": t["status"], "state": t.get("state"),
            "fuel_pct": round(float(t["fuel"]), 1), "speed": round(float(t["speed"]), 1),
            "capacity": int(t["capacity"]), "assigned_shovel": t["assigned_shovel"],
            "task": t["target"],
            "position": [round(float(t["location_x"]), 1), round(float(t["location_y"]), 1)],
        })

    shovel_rows = [
        {
            "shovel_id": r["shovel_id"],
            "status_now": r["status_now"],
            "truck_being_loaded": r["serving"] or None,
            "trucks_waiting": int(r["waiting"]),
            "trucks_committed": int(r["committed"]),
            "loading_rate_t_per_h": float(r["loading_rate"]),
            "position": [r["location_x"], r["location_y"]],
        }
        for _, r in lp.iterrows()
    ]

    ops = operations(win)
    ops_summary = {k: v for k, v in ops.items() if k != "events"}
    ops_summary["recent_breakdowns"] = ops["events"][:5]

    ctx = {
        "page": page,
        "focus": focus or {},
        "time_window": {
            "label": win.label,
            "from": win.local_start.strftime(TS_FORMAT),
            "to": win.local_end.strftime(TS_FORMAT),
            "bucket": win.bucket,
            "timezone": f"UTC{win.offset_hours:+g}",
            "note": "Window ends at the latest recorded data point.",
            "sampled_every_n_rows": int(hist.attrs.get("sampled_every", 1)),
        },
        "fleet_now": {
            "total_trucks": len(trucks),
            "operating_trucks": operating,
            "travelling_loaded": travel["loaded"],
            "travelling_empty": travel["empty"],
            "loading_now": int((trucks["state"] == "loading").sum()) if not trucks.empty else 0,
            "dumping_now": int((trucks["state"] == "dumping").sum()) if not trucks.empty else 0,
            "trucks_waiting_in_queue": int(lp["waiting"].sum()) if not lp.empty else 0,
            "loading_points_busy": int((lp["status_now"] == "Busy").sum()) if not lp.empty else 0,
            "loading_points_free": int((lp["status_now"] == "Free").sum()) if not lp.empty else 0,
            "average_fuel_pct": round(float(trucks["fuel"].mean()), 1) if not trucks.empty else None,
            "fuel_tank_litres": config.FUEL_TANK_LITRES,
            "average_speed": round(float(trucks["speed"].mean()), 1) if not trucks.empty else None,
        },
        "trucks_now": truck_rows,
        "loading_points_now": shovel_rows,
        "window_summary": {
            "records": int(len(hist)),
            "fleet_distance_units": round(total_distance, 1),
            "fleet_fuel_used_litres": round(config.fuel_litres(total_used), 1),
            "average_fuel_pct": round(float(hist["fuel"].mean()), 1) if not hist.empty else None,
            "status_counts": status_mix(hist).set_index("Status")["Records"].to_dict() if not hist.empty else {},
        },
        "per_truck_in_window": metrics.to_dict("records") if not metrics.empty else [],
        "fuel_trend_points": [
            {"time": r["timestamp"].strftime(TS_FORMAT), "avg_fuel_pct": round(float(r["avg_fuel"]), 1),
             "fuel_used_litres": round(config.fuel_litres(float(r["used"])), 1)}
            for _, r in series.tail(40).iterrows()
        ],
        "anomalies": anomalies(metrics, trucks),
        "operations": ops_summary,
        "per_truck_performance": truck_performance(win),
    }
    return ctx


# ---------------------------------------------------------------------------
# Operations: production, measured cycle times and breakdowns
# ---------------------------------------------------------------------------
def truck_performance(win):
    """Per-truck production, measured cycles, breakdowns and utilisation inside the window."""
    from modules.simulation import ensure_schema

    ensure_schema()
    s, e = win.start.strftime(TS_FORMAT), win.end.strftime(TS_FORMAT)
    prod = {r["truck_id"]: r for r in db.fetchall(
        "SELECT truck_id, COUNT(*) AS loads, ROUND(SUM(tonnes), 0) AS tonnes FROM production "
        "WHERE timestamp BETWEEN ? AND ? GROUP BY truck_id", (s, e))}
    cyc = {r["truck_id"]: r for r in db.fetchall(
        "SELECT truck_id, ROUND(AVG(cycle_min), 1) AS avg_cycle_min FROM cycles "
        "WHERE timestamp BETWEEN ? AND ? GROUP BY truck_id", (s, e))}
    brk = {r["truck_id"]: r["n"] for r in db.fetchall(
        "SELECT truck_id, COUNT(*) AS n FROM events WHERE timestamp BETWEEN ? AND ? GROUP BY truck_id", (s, e))}
    util = utilisation(get_history_frame(win))

    rows = []
    for tid in sorted(set(prod) | set(cyc) | set(brk) | set(util.index if len(util) else [])):
        u = util.loc[tid] if len(util) and tid in util.index else None
        rows.append({
            "truck_id": tid,
            "tonnes_delivered": float(prod[tid]["tonnes"]) if tid in prod else 0.0,
            "loads_completed": int(prod[tid]["loads"]) if tid in prod else 0,
            "avg_measured_cycle_min": float(cyc[tid]["avg_cycle_min"]) if tid in cyc else None,
            "breakdowns": int(brk.get(tid, 0)),
            "share_time_operating_pct": (round(float(u.get("Travelling", 0)) + float(u.get("Loading", 0))
                                               + float(u.get("Dumping", 0)), 1) if u is not None else None),
        })
    return rows


def get_history_frame(win):
    """History rows for a window, as a DataFrame (used for utilisation)."""
    return load_history(win)


def operations(win):
    """Tonnes delivered, measured cycle times and breakdowns inside the window."""
    from modules.simulation import ensure_schema

    ensure_schema()
    s, e = win.start.strftime(TS_FORMAT), win.end.strftime(TS_FORMAT)

    prod = db.fetchone(
        "SELECT COALESCE(SUM(tonnes), 0) AS tonnes FROM production WHERE timestamp BETWEEN ? AND ?", (s, e)
    )
    cyc = db.fetchone(
        "SELECT COUNT(*) AS n, AVG(cycle_min) AS avg_cycle FROM cycles WHERE timestamp BETWEEN ? AND ?", (s, e)
    )
    by_shovel = db.fetchall(
        "SELECT shovel_id, COUNT(*) AS cycles, ROUND(AVG(cycle_min), 1) AS avg_cycle_min, "
        "ROUND(SUM(load_tonnes), 0) AS tonnes FROM cycles WHERE timestamp BETWEEN ? AND ? "
        "GROUP BY shovel_id ORDER BY shovel_id",
        (s, e),
    )
    events = db.fetchall(
        "SELECT truck_id, kind, reason, ROUND(minutes, 1) AS minutes, timestamp FROM events "
        "WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp DESC LIMIT 50",
        (s, e),
    )
    return {
        "tonnes_delivered": round(float(prod["tonnes"]), 0),
        "cycles_completed": int(cyc["n"] or 0),
        "avg_cycle_min": round(float(cyc["avg_cycle"]), 1) if cyc["avg_cycle"] is not None else None,
        "breakdowns": len(events),
        "by_shovel": [dict(r) for r in by_shovel],
        "events": [dict(r) for r in events],
    }
