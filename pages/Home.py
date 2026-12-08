import streamlit as st

import config
from database.db import db
from modules import assistant, nav, ui
from modules.analytics import analytics

ui.inject()
ui.header(
    "Command Center",
    "Real-time overview of the fleet, loading points and dispatch operations.",
    "🚚",
    crumbs="Overview",
)

assistant.render_chat("Command Center")

kpis = analytics.fleet_kpis()
total = kpis["total_trucks"] or 0
active = kpis["active_trucks"] or 0
active_pct = round(active / total * 100) if total else 0

# One-line operational summary
if total:
    lead = f"{active} of {total} trucks are working"
    sub = (f"Fleet utilisation is {active_pct}%, with {kpis['available_shovels']} "
           f"loading point(s) free right now.")
else:
    lead = "No trucks are registered yet"
    sub = "Add trucks to the database to see fleet activity here."
st.markdown(
    ui.compact(
        f"""
        <div class="home-hero">
          <p class="lead">{ui.esc(lead)}</p>
          <div class="sub">{ui.esc(sub)}</div>
        </div>
        """
    ),
    unsafe_allow_html=True,
)
st.markdown('<div style="height:18px"></div>', unsafe_allow_html=True)

ui.kpi_row([
    {"label": "Total trucks", "value": total, "sub": "Registered fleet", "icon": "🚛", "tone": "info"},
    {"label": "Operating trucks", "value": active, "sub": f"{active_pct}% travelling, loading or dumping", "icon": "🟢", "tone": "ok"},
    {"label": "Average fuel", "value": f"{kpis['avg_fuel']}%", "sub": "Fleet fuel level", "icon": "⛽", "tone": "accent"},
    {"label": "Average speed", "value": f"{kpis['avg_speed']} km/h", "sub": "Fleet average", "icon": "⚡", "tone": "info"},
    {"label": "Free loading points", "value": kpis["available_shovels"], "sub": "Not loading a truck right now", "icon": "⛏️", "tone": "accent"},
])

left, right = st.columns([3, 2], gap="medium")

with left:
    ui.section("Pages", "Jump straight into any part of the system")

    modules = [
        ("Fleet Dashboard", nav.DASHBOARD, "Live truck and shovel status with fleet health at a glance."),
        ("Live Mine Map", nav.MAP, "Real-time positions of trucks across the pit, roads and assets."),
        ("Dispatch Recommendations", nav.DISPATCH, "Loading points ranked by estimated round-trip cycle time."),
        ("Analytics", nav.ANALYTICS, "Fuel trends, utilisation and movement from simulation history."),
        ("Trucks", nav.TRUCKS, "Searchable fleet directory with telemetry and fuel history."),
        ("Shovels", nav.SHOVELS, "Queue depth, loading rate and availability for every shovel."),
        ("AI Assistant", nav.ASSISTANT, "Ask questions about fleet status in plain language."),
    ]

    with st.container(border=True):
        for name, page, desc in modules:
            name_col, desc_col = st.columns([1.2, 3], gap="medium", vertical_alignment="center")
            with name_col:
                st.page_link(page, label=name)
            with desc_col:
                st.caption(desc)

with right:
    ui.section("System status", "Health of core services")

    try:
        db.fetchone("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False

    mistral_ok = bool(config.MISTRAL_API_KEY)

    status_rows = [
        ("Database", "SQLite fleet store", ui.badge("Connected", ui.COLORS["ok"]) if db_ok
         else ui.badge("Unavailable", ui.COLORS["danger"])),
        ("Simulation engine", "Truck movement and telemetry", ui.badge("Ready", ui.COLORS["ok"])),
        ("AI assistant", "Mistral language model",
         ui.badge("Configured", ui.COLORS["ok"]) if mistral_ok else ui.badge("Not configured", ui.COLORS["brand"])),
    ]
    rows_html = "".join(
        f'<div class="srow"><div><div class="l">{ui.esc(label)}</div>'
        f'<div class="s">{ui.esc(detail)}</div></div>{tag}</div>'
        for label, detail, tag in status_rows
    )
    with st.container(border=True):
        st.markdown(ui.compact(rows_html), unsafe_allow_html=True)

    ui.section("Fleet status mix", "Share of trucks by current activity")
    trucks = analytics.get_trucks()
    with st.container(border=True):
        if trucks.empty:
            st.caption("No trucks registered yet.")
        else:
            counts = trucks["status"].astype(str).str.title().value_counts().reset_index()
            counts.columns = ["Status", "Trucks"]
            color_map = {s: ui.status_color(s) for s in counts["Status"]}
            st.plotly_chart(
                ui.donut(counts, "Status", "Trucks", color_map, height=260),
                width="stretch",
                config=ui.CHART_CONFIG,
            )
