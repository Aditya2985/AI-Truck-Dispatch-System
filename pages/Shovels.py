import pandas as pd
import plotly.express as px
import streamlit as st

from modules import assistant, insights, ui

ui.inject()

from modules.simulation import simulation

ui.header(
    "Loading Points",
    "Which shovel is loading a truck, how many trucks are queued, and how many are still on the way.",
    "⛏️",
    crumbs="Operations / Loading points",
    live=True,
)


@st.fragment(run_every=5)
def live_shovels():
    simulation.update_trucks()
    trucks = insights.get_trucks()
    shovels = insights.get_shovels()

    if shovels.empty:
        ui.empty_state("⛏️", "No loading points registered", "Loading points you add will be listed here.")
        return

    ui.live_stamp()
    lp = insights.loading_points(trucks, shovels)
    busy = int((lp["status_now"] == "Busy").sum())

    ui.kpi_row([
        {"label": "Loading points", "value": len(lp), "sub": "Total on site", "icon": "⛏️", "tone": "info"},
        {"label": "Busy", "value": busy, "sub": "A truck is being loaded", "icon": "🟠", "tone": "accent"},
        {"label": "Free", "value": len(lp) - busy, "sub": "No truck being loaded", "icon": "🟢", "tone": "ok"},
        {"label": "Waiting in queue", "value": int(lp["waiting"].sum()), "sub": "Trucks at a point, not yet loading", "icon": "⏳", "tone": "accent"},
        {"label": "Average loading rate", "value": f"{lp['loading_rate'].mean():.0f} t/h", "sub": "Across all loading points", "icon": "⚙️", "tone": "info"},
    ])

    ui.section("Loading points", "Live status of each loading point")
    cards = lp.to_dict("records")
    for start in range(0, len(cards), 3):
        cols = st.columns(3, gap="medium")
        for col, card in zip(cols, cards[start:start + 3]):
            with col:
                st.markdown(ui.shovel_card(card), unsafe_allow_html=True)

    left, right = st.columns(2, gap="medium")
    with left:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Waiting in queue</h3><p>Trucks at each loading point, not yet loading</p></div></div>', unsafe_allow_html=True)
            fig = px.bar(lp, x="shovel_id", y="waiting", text="waiting")
            fig.update_traces(marker_color=ui.COLORS["brand"], marker_line_width=0, textposition="outside", cliponaxis=False)
            fig.update_xaxes(title=None)
            fig.update_yaxes(title="Trucks", dtick=1, rangemode="tozero")
            ui.style_fig(fig, height=280)
            st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)
    with right:
        with st.container(border=True):
            st.markdown('<div class="sec"><div><h3>Loading rate</h3><p>Throughput capacity of each loading point</p></div></div>', unsafe_allow_html=True)
            fig = px.bar(lp, x="shovel_id", y="loading_rate", text="loading_rate")
            fig.update_traces(marker_color=ui.COLORS["info"], marker_line_width=0, texttemplate="%{text:.0f} t/h", textposition="outside", cliponaxis=False)
            fig.update_xaxes(title=None)
            fig.update_yaxes(title="Tonnes per hour")
            ui.style_fig(fig, height=280)
            st.plotly_chart(fig, width="stretch", config=ui.CHART_CONFIG)

    ui.section("Loading point register", "Full detail, with clear column names")
    with st.container(border=True):
        st.dataframe(
            lp[["shovel_id", "status_now", "serving", "waiting", "committed", "loading_rate"]],
            width="stretch",
            hide_index=True,
            column_config={
                "shovel_id": st.column_config.TextColumn("Loading point"),
                "status_now": st.column_config.TextColumn("Now"),
                "serving": st.column_config.TextColumn("Truck being loaded"),
                "waiting": st.column_config.NumberColumn("Waiting in queue", format="%d"),
                "committed": st.column_config.NumberColumn("Committed (incl. en route)", format="%d",
                                                           help="Trucks assigned here that are still driving in, queued or loading"),
                "loading_rate": st.column_config.NumberColumn("Loading rate (t/h)", format="%.0f"),
            },
        )


with st.container(key="live_shovels"):
    live_shovels()

assistant.render_chat("Loading Points")
