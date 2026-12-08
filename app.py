"""Entry point: global configuration, shell and navigation.

Run with:  streamlit run app.py
"""

from pathlib import Path

import streamlit as st

from modules import nav

BASE_DIR = Path(__file__).resolve().parent

st.set_page_config(
    page_title="Mine Dispatch AI",
    page_icon=":material/local_shipping:",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.logo(str(BASE_DIR / "assets" / "logo.svg"), size="large")

pg = st.navigation(nav.sections(), position="sidebar")

nav.sidebar_footer()

pg.run()
