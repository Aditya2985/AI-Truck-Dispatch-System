from datetime import timedelta

import pandas as pd
import streamlit as st

import config
from modules import assistant, insights, ui

ui.inject()

from modules.mine_renderer import renderer
from modules.simulation import simulation

ui.header(
    "Live Mine Map",
    "Real-time truck positions, with trajectories for the selected time window.",
    "🗺️",
    crumbs="Operations / Live Mine Map",
    live=True,
)

win = ui.time_filter()
window_hours = (win.end - win.start).total_seconds() / 3600

truck_ids = insights.get_trucks()["truck_id"].tolist()
trail_ids = st.multiselect(
    "Trucks shown",
    truck_ids,
    default=truck_ids,
    key="trail_trucks",
    help="Choose which trucks the map trails and the figures below describe.",
)


def selection_kpis(metrics, trucks, selected_ids, label_window_hours):
    """All figures on this row describe the selected trucks only."""
    n = len(selected_ids)
    sel_trucks = trucks[trucks["truck_id"].isin(selected_ids)]
    sel_metrics = metrics[metrics["truck_id"].isin(selected_ids)] if not metrics.empty else metrics

    if n == 0:
        return None

    distance = float(sel_metrics["distance"].sum()) if not sel_metrics.empty else 0.0
    fuel_used = float(sel_metrics["fuel_used"].sum()) if not sel_metrics.empty else 0.0
    tracked = float(sel_metrics["tracked_hours"].sum()) if not sel_metrics.empty else 0.0
    possible = label_window_hours * n
    coverage = tracked / possible * 100 if possible else 0.0
    approximate = bool(sel_metrics["approximate"].any()) if not sel_metrics.empty else False
    operating = int(sel_trucks["status"].astype(str).str.lower().isin(config.OPERATING_STATUSES).sum())
    avg_fuel = float(sel_trucks["fuel"].mean()) if not sel_trucks.empty else 0.0

    return {
        "n": n,
        "distance": distance,
        "fuel_used": fuel_used,
        "tracked": tracked,
        "possible": possible,
        "coverage": coverage,
        "approximate": approximate,
        "operating": operating,
        "avg_fuel": avg_fuel,
    }


# Only this block refreshes every 2 seconds, so the scroll position is kept.
@st.fragment(run_every=2)
def live_map(win, trail_ids, window_hours):
    simulation.update_trucks()
    truck_df = insights.get_trucks()

    if truck_df.empty:
        ui.empty_state("🗺️", "No trucks on the map", "Trucks will appear here once they are registered.")
        return

    hist = insights.load_history(win)
    if hist.empty:
        first, last = insights.data_span()
        off = timedelta(hours=win.offset_hours)
        span_text = (f"Recorded data runs from {(first + off):%d %b %Y %H:%M} to {(last + off):%d %b %Y %H:%M} "
                     f"(UTC{win.offset_hours:+g})."
                     if first else "No telemetry has been recorded yet.")
        st.info(f"No telemetry in {win.label}. {span_text} Trucks shown below are their latest positions.")

    metrics = insights.truck_metrics(hist, window_hours=window_hours)
    trails = {
        tid: insights.downsample(g.sort_values("timestamp"))
        for tid, g in hist.groupby("truck_id")
        if tid in trail_ids
    } if not hist.empty else {}

    k = selection_kpis(metrics, truck_df, trail_ids, window_hours)

    ui.live_stamp()
    if k is None:
        st.info("Choose at least one truck in “Trucks shown” to see its figures.")
    else:
        scope = f"{k['n']} truck(s) selected · {win.label}"
        approx_note = " · approximate (sampled history)" if k["approximate"] else ""
        low_cover = k["coverage"] < 80
        ui.kpi_row([
            {"label": "Selected trucks", "value": k["n"], "sub": f"of {len(truck_df)} on the map", "icon": "🚛", "tone": "info"},
            {"label": "Operating now", "value": k["operating"], "sub": "Travelling, loading or dumping (selected)", "icon": "🟢", "tone": "ok"},
            {"label": "Distance covered", "value": f"{k['distance']:,.0f} units",
             "sub": f"≈ {k['distance'] * config.METERS_PER_UNIT / 1000:,.1f} km tracked{approx_note}",
             "icon": "🛣️", "tone": "info"},
            {"label": "Fuel used", "value": f"{config.fuel_litres(k['fuel_used']):,.0f} L",
             "sub": f"Tracked time only · {scope}", "icon": "⛽", "tone": "accent"},
            {"label": "Telemetry coverage", "value": f"{k['coverage']:.0f}%",
             "sub": f"{k['tracked']:.1f} of {k['possible']:.0f} truck-hours had data",
             "icon": "📡", "tone": "danger" if low_cover else "ok"},
            {"label": "Average fuel now", "value": f"{k['avg_fuel']:.1f}%", "sub": "Selected trucks, current", "icon": "🪫", "tone": "accent"},
        ])
        if low_cover:
            st.warning(
                f"Only {k['coverage']:.0f}% of the selected trucks' time in {win.label} has continuous data. "
                "Distance and fuel count only tracked time, so they are lower than the real totals. "
                "Gaps happen when the app or simulation is not running."
            )

    with st.container(border=True):
        st.plotly_chart(
            renderer.render(truck_df, trails=trails),
            width="stretch",
            config={"displayModeBar": False, "responsive": True},
        )
        ui.status_legend()

    with st.expander("Truck telemetry"):
        st.dataframe(
            truck_df,
            width="stretch",
            hide_index=True,
            column_config={
                "fuel": st.column_config.ProgressColumn("Fuel", min_value=0, max_value=100, format="%.1f%%"),
            },
        )


with st.container(key="live_map"):
    live_map(win, trail_ids, window_hours)

assistant.render_chat("Live Mine Map")
