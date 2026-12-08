import pandas as pd
import plotly.express as px
import streamlit as st

import config
from modules import assistant, insights, ui

ui.inject()

from modules.simulation import simulation

ui.header(
    "Fleet Dashboard",
    "Live status of every truck and loading point on site, refreshed automatically.",
    "📊",
    crumbs="Operations / Fleet Dashboard",
    live=True,
)


def trend(now, before, unit="", digits=1):
    if before is None:
        return ("no change yet", "flat")
    diff = round(now - before, digits)
    if diff == 0:
        return ("no change", "flat")
    sign = "+" if diff > 0 else ""
    return (f"{sign}{diff}{unit} vs last update", "up" if diff > 0 else "down")


# Only this block refreshes every 7 seconds; scroll position is preserved.
@st.fragment(run_every=7)
def live_dashboard():
    simulation.update_trucks()
    trucks = insights.get_trucks()
    shovels = insights.get_shovels()

    if trucks.empty:
        ui.empty_state("🚚", "No trucks found", "Add trucks to the database to see fleet status here.")
        return

    ui.live_stamp()

    keys = trucks["status"].astype(str).str.lower()
    status = trucks["status"].astype(str).str.title()
    total = len(trucks)
    operating = int(keys.isin(config.OPERATING_STATUSES).sum())
    utilisation = round(operating / total * 100, 1)
    avg_fuel = trucks["fuel"].mean()
    low_fuel = int((trucks["fuel"] < 25).sum())

    lp = insights.loading_points(trucks, shovels)
    n_points = len(lp)
    busy_points = int((lp["status_now"] == "Busy").sum())
    waiting_total = int(lp["waiting"].sum())
    committed_total = int(lp["committed"].sum())
    travel = insights.travel_counts(trucks)

    # Compare with the previous simulation update.
    prev_util = prev_fuel = None
    history = insights.load_history(insights.preset_window("24 h"))
    if not history.empty:
        stamps = sorted(history["timestamp"].unique())
        if len(stamps) >= 2:
            prev = history[history["timestamp"] == stamps[-2]]
            prev_keys = prev["status"].astype(str).str.lower()
            prev_util = round(prev_keys.isin(config.OPERATING_STATUSES).sum() / len(prev) * 100, 1)
            prev_fuel = prev["fuel"].mean()

    ui.kpi_row([
        {"label": "Travelling", "value": int((keys == "travelling").sum()),
         "sub": f"{travel['loaded']} loaded to dump · {travel['empty']} empty returning",
         "icon": "🛣️", "tone": "info"},
        {"label": "Loading", "value": int((trucks["state"] == "loading").sum()),
         "sub": f"Being filled at {busy_points} loading point(s)", "icon": "⛏️", "tone": "accent"},
        {"label": "Dumping", "value": int((trucks["state"] == "dumping").sum()),
         "sub": "Tipping at a dump point", "icon": "📦", "tone": "ok"},
        {"label": "Waiting in queue", "value": waiting_total,
         "sub": f"{busy_points} of {n_points} loading points busy · {committed_total} committed",
         "icon": "⏳", "tone": "accent"},
        {"label": "Fleet utilisation", "value": f"{utilisation}%",
         "sub": f"{operating} of {total} operating (travel, load or dump)",
         "icon": "📶", "tone": "info", "delta": trend(utilisation, prev_util, "%")},
        {"label": "Average fuel", "value": f"{avg_fuel:.1f}%", "sub": "Fleet fuel level",
         "icon": "⛽", "tone": "accent", "delta": trend(avg_fuel, prev_fuel, "%")},
        {"label": "Low fuel trucks", "value": low_fuel, "sub": "Below 25% fuel",
         "icon": "🪫", "tone": "danger" if low_fuel else "ok"},
    ])

    ui.section("Operations overview", "Fleet mix, fuel levels and queues at a glance")
    c1, c2, c3 = st.columns([1, 1.4, 1.2], gap="medium")

    with c1:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Status mix</h3><p>Share of trucks by activity</p></div></div>', unsafe_allow_html=True)
            counts = status.value_counts().reset_index()
            counts.columns = ["Status", "Trucks"]
            color_map = {s: ui.status_color(s) for s in counts["Status"]}
            st.plotly_chart(ui.donut(counts, "Status", "Trucks", color_map, height=270),
                            width="stretch", config=ui.CHART_CONFIG)

    with c2:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Fuel by truck</h3><p>Coloured by level: healthy, low, critical</p></div></div>', unsafe_allow_html=True)
            fuel_df = trucks[["truck_id", "fuel"]].sort_values("fuel").copy()
            fuel_df["level"] = pd.cut(
                fuel_df["fuel"], bins=[-1, 25, 50, 101],
                labels=["Critical (<25%)", "Low (25–50%)", "Healthy (>50%)"],
            ).astype(str)
            level_colors = {
                "Critical (<25%)": ui.COLORS["danger"],
                "Low (25–50%)": ui.COLORS["brand"],
                "Healthy (>50%)": ui.COLORS["ok"],
            }
            fig = px.bar(fuel_df, x="fuel", y="truck_id", orientation="h",
                         color="level", color_discrete_map=level_colors)
            fig.update_traces(marker_line_width=0, hovertemplate="%{y}: %{x:.1f}%<extra></extra>")
            fig.update_xaxes(range=[0, 100], title=None, ticksuffix="%")
            fig.update_yaxes(title=None)
            fig.update_layout(legend=dict(orientation="h", y=-0.2, title=None))
            ui.style_fig(fig, height=270)
            st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

    with c3:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Waiting in queue</h3><p>Trucks waiting to be loaded at each loading point</p></div></div>', unsafe_allow_html=True)
            if not lp.empty:
                fig = px.bar(lp, x="shovel_id", y="waiting", text="waiting")
                fig.update_traces(
                    marker_color=[
                        ui.COLORS["ok"] if q <= 2 else ui.COLORS["brand"] if q <= 5 else ui.COLORS["danger"]
                        for q in lp["waiting"]
                    ],
                    marker_line_width=0, textposition="outside", cliponaxis=False,
                )
                fig.update_xaxes(title=None)
                fig.update_yaxes(title=None, rangemode="tozero", dtick=1)
                ui.style_fig(fig, height=270)
                st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

    ui.section("Truck fleet", "Live position, fuel and task for each truck")
    with st.container(border=True):
        st.dataframe(
            trucks[["truck_id", "status", "target", "fuel", "speed", "capacity",
                    "assigned_shovel", "location_x", "location_y"]],
            width="stretch",
            hide_index=True,
            column_config={
                "truck_id": st.column_config.TextColumn("Truck"),
                "status": st.column_config.TextColumn("Status"),
                "target": st.column_config.TextColumn("Task"),
                "fuel": st.column_config.ProgressColumn("Fuel", min_value=0, max_value=100, format="%.1f%%"),
                "speed": st.column_config.NumberColumn("Speed (km/h)", format="%.0f"),
                "capacity": st.column_config.NumberColumn("Capacity (t)", format="%d"),
                "assigned_shovel": st.column_config.TextColumn("Loading point"),
                "location_x": st.column_config.NumberColumn("X", format="%.0f"),
                "location_y": st.column_config.NumberColumn("Y", format="%.0f"),
            },
        )

    ui.section("Loading points", "Which truck is being loaded, the queue, and trucks still on the way")
    cards = lp.to_dict("records")
    for start in range(0, len(cards), 3):
        cols = st.columns(3, gap="medium")
        for col, card in zip(cols, cards[start:start + 3]):
            with col:
                st.markdown(ui.shovel_card(card), unsafe_allow_html=True)


with st.container(key="live_dashboard"):
    live_dashboard()

assistant.render_chat("Fleet Dashboard")
