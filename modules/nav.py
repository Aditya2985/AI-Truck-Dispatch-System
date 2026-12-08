"""Page registry for st.navigation. Paths are relative to the entry file (app.py)."""

import streamlit as st

from database.db import db
from modules import ui

HOME = st.Page("pages/Home.py", title="Command Center", icon=":material/space_dashboard:", default=True)
DASHBOARD = st.Page("pages/Dashboard.py", title="Fleet Dashboard", icon=":material/monitoring:")
MAP = st.Page("pages/Mine_Map.py", title="Live Mine Map", icon=":material/map:")
TRUCKS = st.Page("pages/Trucks.py", title="Trucks", icon=":material/local_shipping:")
SHOVELS = st.Page("pages/Shovels.py", title="Shovels", icon=":material/construction:")
DISPATCH = st.Page("pages/Recommendations.py", title="Dispatch Recommendations", icon=":material/alt_route:")
ANALYTICS = st.Page("pages/Analytics.py", title="Analytics", icon=":material/query_stats:")
ASSISTANT = st.Page("pages/AI_Assistant.py", title="AI Assistant", icon=":material/forum:")


def sections():
    return {
        "Overview": [HOME],
        "Operations": [DASHBOARD, MAP, TRUCKS, SHOVELS],
        "Intelligence": [DISPATCH, ANALYTICS],
        "Assistant": [ASSISTANT],
    }


def sidebar_footer():
    """Compact system summary shown under the navigation."""
    try:
        db.fetchone("SELECT 1")
        db_text, pip = "Database connected", "pip"
    except Exception:
        db_text, pip = "Database unavailable", "pip off"

    st.sidebar.markdown(
        ui.compact(
            f"""
            <div class="side-status">
              <div class="t">System status</div>
              <div class="v"><span class="{pip}"></span>{ui.esc(db_text)}</div>
              <div class="s">Simulation engine ready</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
