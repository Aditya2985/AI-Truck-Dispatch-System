import streamlit as st

import config
from modules import assistant, ui

ui.inject()

ui.header(
    "AI Assistant",
    "Ask questions about the live mine data: fleet status, loading points, fuel, production and cycle times.",
    "💬",
    crumbs="Assistant",
)

# Model status: Gemini when its key is loaded, Mistral when only that key is, otherwise offline.
# The floating "Ask AI" button is not shown here, because this page is the chat.
if config.GEMINI_API_KEY and config.LLM_PROVIDER in ("auto", "gemini"):
    status = ui.badge("Gemini connected", ui.COLORS["ok"])
elif config.MISTRAL_API_KEY and config.LLM_PROVIDER in ("auto", "mistral"):
    status = ui.badge("Mistral connected", ui.COLORS["ok"])
else:
    status = ui.badge("Offline: add GEMINI_API_KEY to .env", ui.COLORS["brand"])
st.markdown(f'<div style="margin-bottom:12px">{status}</div>', unsafe_allow_html=True)

with st.container(border=True):
    assistant.render_full_chat("AI Assistant")
