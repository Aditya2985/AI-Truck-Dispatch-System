import pandas as pd
import plotly.express as px
import streamlit as st

from modules import assistant, insights, ui

ui.inject()

ui.header(
    "Trucks",
    "Fleet directory with status, fuel, assignment and telemetry history.",
    "🚛",
    crumbs="Operations / Trucks",
)

trucks_df = insights.get_trucks()

if trucks_df.empty:
    ui.empty_state("🚛", "No trucks registered", "Trucks you add to the database will be listed here.")
    st.stop()

win = ui.time_filter()

query = st.text_input("Search", placeholder="Filter by truck ID, status or assigned shovel")

if query:
    needle = query.strip().lower()
    mask = trucks_df[["truck_id", "status", "assigned_shovel"]].astype(str).apply(
        lambda col: col.str.lower().str.contains(needle, regex=False)
    ).any(axis=1)
    filtered = trucks_df[mask]
else:
    filtered = trucks_df

ui.section("Fleet directory", f"Showing {len(filtered)} of {len(trucks_df)} trucks")
with st.container(border=True):
    if filtered.empty:
        ui.empty_state("🔎", "No matches", "Try a different truck ID, status or shovel.")
    else:
        st.dataframe(
            filtered[[
                "truck_id", "status", "fuel", "speed", "capacity",
                "assigned_shovel", "target", "location_x", "location_y",
            ]],
            width="stretch",
            hide_index=True,
            column_config={
                "truck_id": st.column_config.TextColumn("Truck"),
                "status": st.column_config.TextColumn("Status"),
                "fuel": st.column_config.ProgressColumn("Fuel", min_value=0, max_value=100, format="%.1f%%"),
                "speed": st.column_config.NumberColumn("Speed (km/h)", format="%.0f"),
                "capacity": st.column_config.NumberColumn("Capacity", format="%d"),
                "assigned_shovel": st.column_config.TextColumn("Shovel"),
                "target": st.column_config.TextColumn("Task"),
                "location_x": st.column_config.NumberColumn("X", format="%.0f"),
                "location_y": st.column_config.NumberColumn("Y", format="%.0f"),
            },
        )

if filtered.empty:
    st.stop()

ui.section("Truck details", "Select a truck to see telemetry and fuel history")
selected = st.selectbox("Truck", filtered["truck_id"].tolist(), label_visibility="collapsed")
truck = trucks_df[trucks_df["truck_id"] == selected].iloc[0]

ui.kpi_row([
    {"label": "Status", "value": str(truck["status"]), "sub": f"Task: {truck['target']}", "icon": "🚦", "tone": "info"},
    {"label": "Fuel", "value": f"{float(truck['fuel']):.1f}%", "sub": "Current level", "icon": "⛽", "tone": "accent"},
    {"label": "Speed", "value": f"{float(truck['speed']):.0f} km/h", "sub": "Current speed", "icon": "⚡", "tone": "info"},
    {"label": "Capacity", "value": f"{int(truck['capacity'])}", "sub": "Payload capacity", "icon": "📦", "tone": "ok"},
    {"label": "Assigned shovel", "value": str(truck["assigned_shovel"]), "sub": "Current loading point", "icon": "⛏️", "tone": "accent"},
])

hist = insights.load_history(win, truck_id=selected)

with st.container(border=True):
    ui.section("Fuel history", f"{len(hist)} readings for {selected} in {win.label}")
    if hist.empty:
        st.caption("No telemetry recorded yet. Open the Live Mine Map to start the simulation.")
    else:
        fig = px.area(hist, x="timestamp", y="fuel")
        fig.update_traces(
            line=dict(color=ui.COLORS["brand"], width=2.5),
            fillcolor="rgba(217,115,13,0.14)",
            hovertemplate="%{y:.1f}%<extra></extra>",
        )
        fig.update_yaxes(title=None, ticksuffix="%", range=[0, 100])
        fig.update_xaxes(title=None)
        ui.style_fig(fig, height=300)
        st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

assistant.render_chat("Trucks", focus={"selected_truck": selected})
