import pandas as pd
import streamlit as st

from modules import assistant, ui

ui.inject()

from database.db import db
from modules.recommendation import engine

ui.header(
    "Dispatch Recommendations",
    "Ranks loading points by estimated round-trip cycle time: travel, queue, loading, haul, tip and return.",
    "🎯",
    crumbs="Intelligence / Dispatch",
)

trucks = [dict(t) for t in db.fetchall("SELECT * FROM trucks")]

if not trucks:
    ui.empty_state("🎯", "No trucks to dispatch", "Register trucks to receive shovel recommendations.")
    st.stop()

by_id = {t["truck_id"]: t for t in trucks}

with st.container(border=True):
    col_sel, col_info = st.columns([1, 2], gap="large")

    with col_sel:
        st.markdown('<div class="sec"><div><h3>Select a truck</h3><p>Choose the truck to dispatch</p></div></div>', unsafe_allow_html=True)
        selected = st.selectbox("Truck", list(by_id), label_visibility="collapsed")
        run = st.button("Generate recommendation", type="primary", width="stretch")

    with col_info:
        t = by_id[selected]
        st.markdown(
            ui.compact(
                f"""
                <div class="srow"><div><div class="l">Truck {ui.esc(t['truck_id'])}</div>
                <div class="s">Assigned shovel: {ui.esc(t['assigned_shovel'])} · speed {float(t['speed']):.0f} km/h · capacity {int(t['capacity'])} t</div></div>
                {ui.badge(t['status'])}</div>
                <div class="srow"><div class="s">Fuel</div><b>{float(t['fuel']):.1f}%</b></div>
                <div class="srow"><div class="s">Position</div>
                <b>({float(t['location_x']):.0f}, {float(t['location_y']):.0f})</b></div>
                """
            ),
            unsafe_allow_html=True,
        )

if run:
    ranked = engine.rank_shovels(selected)

    if not ranked:
        st.warning("No loading points are available right now.")
    else:
        best = ranked[0]
        slowest = ranked[-1]
        saving = slowest["cycle_min"] - best["cycle_min"]

        st.markdown(
            ui.compact(
                f"""
                <div class="hero">
                  <div>
                    <div class="eyebrow">Recommended loading point</div>
                    <div class="hv">{ui.esc(best['shovel'])}</div>
                    <div class="hs">For truck {ui.esc(selected)} · estimated cycle {best['cycle_min']:.0f} min
                    · up to {saving:.0f} min faster than {ui.esc(slowest['shovel'])}</div>
                  </div>
                  {ui.badge('Fastest cycle', ui.COLORS['ok'])}
                </div>
                """
            ),
            unsafe_allow_html=True,
        )

        ui.kpi_row([
            {"label": "Est. cycle time", "value": f"{best['cycle_min']:.0f} min", "sub": "Full round trip", "icon": "⏱️", "tone": "accent"},
            {"label": "Wait for loader", "value": f"{best['wait_min']:.0f} min", "sub": f"{best['queue']} committed ahead (incl. en route)", "icon": "⏳", "tone": "danger" if best["wait_min"] > 30 else "ok"},
            {"label": "Loading", "value": f"{best['load_min']:.0f} min", "sub": f"At {best['loading_rate']:.0f} t/h", "icon": "⚙️", "tone": "info"},
            {"label": "Travel to shovel", "value": f"{best['travel_min']:.0f} min", "sub": f"{best['distance']:.1f} grid units", "icon": "🛣️", "tone": "info"},
        ])

        ui.section("Cycle-time breakdown", "Where the time goes for each loading point, fastest first")
        with st.container(border=True):
            table = pd.DataFrame(ranked)[[
                "shovel", "cycle_min", "travel_min", "wait_min", "load_min", "haul_min", "dump_min", "queue",
            ]]
            st.dataframe(
                table,
                width="stretch",
                hide_index=True,
                column_config={
                    "shovel": st.column_config.TextColumn("Loading point"),
                    "cycle_min": st.column_config.NumberColumn("Cycle (min)", format="%.1f"),
                    "travel_min": st.column_config.NumberColumn("Travel", format="%.1f min"),
                    "wait_min": st.column_config.NumberColumn("Queue wait", format="%.1f min"),
                    "load_min": st.column_config.NumberColumn("Loading", format="%.1f min"),
                    "haul_min": st.column_config.NumberColumn("Haul + return", format="%.1f min"),
                    "dump_min": st.column_config.NumberColumn("Tipping", format="%.1f min"),
                    "queue": st.column_config.NumberColumn("Trucks committed ahead", format="%d", help="Assigned to this loading point and not yet loaded, including trucks still driving in"),
                },
            )
        ui.section("How this is estimated", "")
        st.caption(
            "Travel and haul use the truck's current speed and the mine grid scale in config.py. "
            "Queue wait is trucks ahead × this truck's loading time. Loading time is truck capacity ÷ "
            "the shovel's loading rate (t/h). Tipping time is a fixed allowance."
        )

assistant.render_chat("Dispatch Recommendations", focus={"selected_truck": selected})
