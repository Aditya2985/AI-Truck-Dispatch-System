import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import config
from modules import assistant, insights, ui

ui.inject()

ui.header(
    "Analytics",
    "Fuel trends, fuel efficiency, status and movement for the selected time window.",
    "📈",
    crumbs="Intelligence / Analytics",
    live=True,
)

win = ui.time_filter()


@st.fragment(run_every=3)
def live_analytics(win):
    trucks = insights.get_trucks()
    hist = insights.load_history(win)

    if hist.empty:
        ui.empty_state(
            "📈", "No data in this window",
            "Pick a longer time window or custom range, or open the Live Mine Map to record new telemetry.",
        )
        return

    window_hours = (win.end - win.start).total_seconds() / 3600
    metrics = insights.truck_metrics(hist, window_hours=window_hours)
    series = insights.fuel_series(hist, win)
    found = insights.anomalies(metrics, trucks)

    ui.live_stamp()
    ui.kpi_row([
        {"label": "Average fuel", "value": f"{hist['fuel'].mean():.1f}%", "sub": f"Across {win.label}", "icon": "⛽", "tone": "accent"},
        {"label": "Fuel used", "value": f"{config.fuel_litres(metrics['fuel_used'].sum()):,.0f} L", "sub": f"Fleet total, tracked time only · tank = {config.FUEL_TANK_LITRES:,} L", "icon": "📉", "tone": "danger" if found else "ok"},
        {"label": "Distance", "value": f"{metrics['distance'].sum():,.0f} units", "sub": f"≈ {metrics['distance'].sum() * config.METERS_PER_UNIT / 1000:,.1f} km, tracked time only" + (" · approximate" if metrics['approximate'].any() else ""), "icon": "🛣️", "tone": "info"},
        {"label": "Anomalies", "value": len(found), "sub": "High use or low fuel", "icon": "⚠️", "tone": "danger" if found else "ok"},
        {"label": "Operating trucks", "value": int(trucks["status"].astype(str).str.lower().isin(config.OPERATING_STATUSES).sum()), "sub": "Travelling, loading or dumping", "icon": "🟢", "tone": "ok"},
    ])

    ui.section("Fuel trend", f"Average fuel (line) and fuel used (bars), bucketed for {win.label}")
    with st.container(border=True):
        if series.empty:
            st.caption("Not enough data to draw a trend.")
        else:
            fig = make_subplots(specs=[[{"secondary_y": True}]])
            fig.add_trace(
                go.Bar(
                    x=series["timestamp"], y=config.fuel_litres(series["used"]), name="Fuel used (L)",
                    marker=dict(color=ui.COLORS["danger"], line=dict(width=0)), opacity=0.5,
                    hovertemplate="%{y:.2f} L used<extra></extra>",
                ),
                secondary_y=True,
            )
            fig.add_trace(
                go.Scatter(
                    x=series["timestamp"], y=series["avg_fuel"], name="Average fuel (%)",
                    mode="lines", line=dict(color=ui.COLORS["brand"], width=2.5),
                    hovertemplate="%{y:.1f}%<extra></extra>",
                ),
                secondary_y=False,
            )
            fig.update_yaxes(title_text="Average fuel (%)", range=[0, 100], secondary_y=False)
            fig.update_yaxes(title_text="Fuel used (L)", showgrid=False, secondary_y=True)
            fig.update_xaxes(title=None)
            fig.update_layout(legend=dict(orientation="h", y=1.12, x=0))
            ui.style_fig(fig, height=320)
            st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

    ui.section("Fleet health", f"Status mix and utilisation over {win.label}")
    left, right = st.columns(2, gap="medium")
    with left:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Status distribution</h3><p>Share of recorded truck states</p></div></div>', unsafe_allow_html=True)
            mix = insights.status_mix(hist)
            if not mix.empty:
                color_map = {s: ui.status_color(s) for s in mix["Status"]}
                st.plotly_chart(ui.donut(mix, "Status", "Records", color_map, height=300),
                                width="stretch", config=ui.CHART_CONFIG)
    with right:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Utilisation by truck</h3><p>Share of recorded time in each status (%)</p></div></div>', unsafe_allow_html=True)
            util = insights.utilisation(hist)
            if not util.empty:
                st.dataframe(util.style.format("{:.1f}%"), width="stretch")

    ui.section("Operations", "Tonnes delivered, measured cycle times and breakdowns in this window")
    ops = insights.operations(win)
    ui.kpi_row([
        {"label": "Tonnes delivered", "value": f"{ops['tonnes_delivered']:,.0f} t", "sub": f"{ops['cycles_completed']} cycles completed", "icon": "🪨", "tone": "ok"},
        {"label": "Avg cycle (measured)", "value": f"{ops['avg_cycle_min']} min" if ops["avg_cycle_min"] is not None else "–", "sub": "Leaving a dump to tipping again", "icon": "⏱️", "tone": "accent"},
        {"label": "Breakdowns", "value": ops["breakdowns"], "sub": "Logged in this window", "icon": "🔧", "tone": "danger" if ops["breakdowns"] else "ok"},
    ])
    left, right = st.columns([3, 2], gap="medium")
    with left:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>By loading point</h3><p>Cycles, measured cycle time and tonnes</p></div></div>', unsafe_allow_html=True)
            if ops["by_shovel"]:
                st.dataframe(pd.DataFrame(ops["by_shovel"]), width="stretch", hide_index=True, column_config={
                    "shovel_id": st.column_config.TextColumn("Loading point"),
                    "cycles": st.column_config.NumberColumn("Cycles", format="%d"),
                    "avg_cycle_min": st.column_config.NumberColumn("Avg cycle (min)", format="%.1f"),
                    "tonnes": st.column_config.NumberColumn("Tonnes", format="%.0f"),
                })
            else:
                st.caption("No completed cycles in this window yet.")
    with right:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Recent breakdowns</h3><p>Reason and length of each stop</p></div></div>', unsafe_allow_html=True)
            if ops["events"]:
                st.dataframe(pd.DataFrame(ops["events"]), width="stretch", hide_index=True, column_config={
                    "truck_id": st.column_config.TextColumn("Truck"),
                    "reason": st.column_config.TextColumn("Reason"),
                    "minutes": st.column_config.NumberColumn("Minutes", format="%.1f"),
                    "timestamp": st.column_config.TextColumn("When (UTC)"),
                    "kind": None,
                })
            else:
                st.caption("No breakdowns in this window.")

    ui.section("Route and fuel efficiency", "Distance, fuel use and anomaly flags per truck")
    with st.container(border=True):
        flags = {}
        for a in found:
            flags.setdefault(a["truck_id"], []).append(a["type"])
        table = metrics.copy()
        table["fuel_used"] = table["fuel_used"].apply(config.fuel_litres)
        table["efficiency"] = table["efficiency"].apply(lambda e: config.fuel_litres(e) if e is not None and e == e else None)
        if not table.empty:
            table["flag"] = table["truck_id"].map(lambda t: ", ".join(flags.get(t, [])) or "OK")
            st.dataframe(
                table[["truck_id", "distance", "fuel_used", "efficiency", "flag"]],
                width="stretch",
                hide_index=True,
                column_config={
                    "truck_id": st.column_config.TextColumn("Truck"),
                    "distance": st.column_config.NumberColumn("Distance (units)", format="%.1f"),
                    "fuel_used": st.column_config.NumberColumn("Fuel used (L)", format="%.1f"),
                    "efficiency": st.column_config.NumberColumn("Litres per 100 units", format="%.2f",
                                                                help="Lower is more efficient"),
                    "flag": st.column_config.TextColumn("Flag"),
                },
            )
        for a in found:
            st.caption(f"⚠️ {a['truck_id']}: {a['type']} — {a['detail']}")

    with st.container(border=True):
        st.markdown('<div class="sec"><div><h3>Truck movement</h3><p>Recorded path for the selected truck</p></div></div>', unsafe_allow_html=True)
        if not hist.empty:
            selected = st.selectbox("Truck", sorted(hist["truck_id"].unique()), key="movement_truck")
            path = insights.downsample(hist[hist["truck_id"] == selected].sort_values("timestamp"), 400)
            fig = go.Figure(go.Scatter(
                x=path["location_x"], y=path["location_y"], mode="lines+markers",
                line=dict(color=ui.COLORS["info"], width=2), marker=dict(size=4),
                hovertemplate="(%{x:.1f}, %{y:.1f})<extra></extra>",
            ))
            fig.update_xaxes(title="X position", range=[0, 100])
            fig.update_yaxes(title="Y position", range=[0, 100])
            ui.style_fig(fig, height=320)
            st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

    ui.section("Current fleet status", "Latest state of every truck")
    with st.container(border=True):
        st.dataframe(
            trucks,
            width="stretch",
            hide_index=True,
            column_config={
                "fuel": st.column_config.ProgressColumn("Fuel", min_value=0, max_value=100, format="%.1f%%"),
            },
        )


with st.container(key="live_analytics"):
    live_analytics(win)

assistant.render_chat("Analytics")
