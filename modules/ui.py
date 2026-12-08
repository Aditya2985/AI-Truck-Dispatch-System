"""Design-system helpers for Mine Dispatch AI.

Styling lives in assets/styles.css. This module holds the Python side:
tokens mirrored for charts, and reusable HTML components.
"""

import html
from datetime import datetime, timedelta
from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from modules import insights

BASE_DIR = Path(__file__).resolve().parent.parent
CSS_PATH = BASE_DIR / "assets" / "styles.css"

# Mirrors the CSS custom properties in assets/styles.css (used by charts).
COLORS = {
    "bg": "#E5E8E2",        # sheet
    "surface": "#F6F7F3",   # paper
    "surface2": "#ECEEE8",
    "rule": "#C7CCC3",
    "ink": "#1B2022",
    "coal": "#1E2326",
    "text1": "#1B2022",
    "text2": "#444D50",
    "text3": "#5F686A",
    "hivis": "#F2C200",     # actions and selection only
    "brand": "#D9730D",     # loading / attention in charts
    "info": "#2B6CB0",
    "ok": "#2F855A",
    "danger": "#C53030",
    "idle": "#6B7280",
    "purple": "#7B5EA7",
    "queue": "#A16207",
}

TONES = {
    "accent": COLORS["brand"],
    "ok": COLORS["ok"],
    "info": COLORS["info"],
    "danger": COLORS["danger"],
    "muted": COLORS["text3"],
}

STATUS_COLORS = {
    "idle": COLORS["idle"],
    "travelling": COLORS["info"],
    "queued": COLORS["queue"],
    "loading": COLORS["brand"],
    "dumping": COLORS["ok"],
    "refuelling": COLORS["purple"],
    "breakdown": COLORS["danger"],
    "available": COLORS["ok"],
    "unavailable": COLORS["danger"],
}

CHART_CONFIG = {"displayModeBar": False, "responsive": True}


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------
def esc(value):
    return html.escape(str(value))


def compact(markup):
    """Flatten HTML so Markdown never mistakes indented lines for code blocks."""
    return "".join(line.strip() for line in markup.strip().splitlines())


def status_color(status):
    return STATUS_COLORS.get(str(status).strip().lower(), COLORS["text3"])


def badge(text, color=None):
    color = color or status_color(text)
    return compact(
        f'<span class="badge" style="color:{color};border-color:{color}55;background:{color}1A">'
        f"{esc(text)}</span>"
    )


def delta(value, direction="flat"):
    arrow = {"up": "▲", "down": "▼"}.get(direction, "●")
    return f'<span class="delta {direction}">{arrow} {esc(value)}</span>'


# ---------------------------------------------------------------------------
# Page scaffolding
# ---------------------------------------------------------------------------
def inject():
    """Load the stylesheet and set the base theme. Call once per page run."""
    css = CSS_PATH.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def header(title, subtitle, icon="", crumbs=None, live=False):
    """icon is accepted for backwards compatibility and no longer drawn."""
    crumb_html = ""
    if crumbs:
        crumb_html = f'<div class="crumbs">{esc(crumbs)}</div>'
    pill = '<span class="live"><span class="dot"></span>Live</span>' if live else ""
    st.markdown(
        compact(
            f"""
            <div class="app-header">
              <div>
                {crumb_html}
                <h1>{esc(title)}</h1>
                <p>{esc(subtitle)}</p>
              </div>
              <div class="header-meta">{pill}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def section(title, caption=""):
    cap = f"<p>{esc(caption)}</p>" if caption else ""
    st.markdown(
        compact(f'<div class="sec"><div><h3>{esc(title)}</h3>{cap}</div></div>'),
        unsafe_allow_html=True,
    )


def kpi_row(items):
    """items: dicts with label, value, sub, tone, optional delta=(text, direction).

    An icon key is accepted but not drawn; the tone colours the small swatch by the label."""
    cards = []
    for item in items:
        tone = TONES.get(item.get("tone", "accent"), COLORS["brand"])
        delta_html = ""
        if item.get("delta"):
            text, direction = item["delta"]
            delta_html = delta(text, direction)
        cards.append(
            f'<div class="kpi" style="--tone:{tone}">'
            f'<div class="k-top"><span class="k-swatch"></span>'
            f'<span class="k-label">{esc(item["label"])}</span></div>'
            f'<div class="k-value">{esc(item["value"])}</div>'
            f'<div class="k-sub">{delta_html}<span>{esc(item.get("sub", ""))}</span></div>'
            "</div>"
        )
    st.markdown(f'<div class="kpi-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def empty_state(icon, title, text):
    """icon is accepted for backwards compatibility and no longer drawn."""
    st.markdown(
        compact(
            f"""
            <div class="empty">
              <h3>{esc(title)}</h3>
              <p>{esc(text)}</p>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Domain components
# ---------------------------------------------------------------------------
def shovel_card(lp):
    """Loading-point card. lp comes from insights.loading_points (one row)."""
    busy = str(lp.get("status_now")) == "Busy"
    waiting = int(lp.get("waiting") or 0)
    committed = int(lp.get("committed") or 0)
    rate = float(lp.get("loading_rate") or 0)
    serving = lp.get("serving") or "None"
    fill = min(waiting / 10 * 100, 100)
    if waiting <= 2:
        tone = COLORS["ok"]
    elif waiting <= 5:
        tone = COLORS["brand"]
    else:
        tone = COLORS["danger"]
    state_badge = badge("Busy", COLORS["brand"]) if busy else badge("Free", COLORS["ok"])
    return compact(
        f"""
        <div class="shovel">
          <div class="shovel-head">
            <span class="shovel-id">{esc(lp.get("shovel_id", ""))}</span>
            {state_badge}
          </div>
          <div class="kv"><span>Being loaded</span><b>{esc(serving)}</b></div>
          <div class="kv"><span>Waiting in queue</span><b>{waiting} truck(s)</b></div>
          <div class="bar" title="Queue, 10 trucks full scale"><span style="width:{fill:.0f}%;background:{tone}"></span></div>
          <div class="kv"><span>Committed (incl. en route)</span><b>{committed} truck(s)</b></div>
          <div class="kv"><span>Loading rate</span><b>{rate:.0f} t/h</b></div>
        </div>
        """
    )


def module_card(icon, name, desc):
    return compact(
        f'<div class="idx-row"><div class="n">{esc(name)}</div><div class="d">{esc(desc)}</div></div>'
    )


def status_legend():
    chips = []
    for label in ["Travelling", "Queued", "Loading", "Dumping", "Refuelling", "Breakdown"]:
        chips.append(
            f'<span class="chip"><span class="sw" style="background:{status_color(label)}"></span>'
            f"{label}</span>"
        )
    chips.append(f'<span class="chip"><span class="sw di" style="background:{COLORS["hivis"]};outline:1px solid {COLORS["ink"]}"></span>Loading point</span>')
    chips.append(f'<span class="chip"><span class="sw sq" style="background:{COLORS["coal"]}"></span>Crusher or dump</span>')
    chips.append(f'<span class="chip"><span class="sw tri"></span>Fuel station</span>')
    st.markdown(f'<div class="legend-wrap">{"".join(chips)}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def style_fig(fig, height=320, title=None):
    layout = dict(
        template="plotly_white",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Barlow, Roboto, system-ui, sans-serif", color=COLORS["text2"], size=13),
        margin=dict(l=8, r=12, t=40 if title else 14, b=8),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=COLORS["text2"])),
        hoverlabel=dict(bgcolor=COLORS["surface"], bordercolor=COLORS["ink"], font=dict(color=COLORS["ink"])),
        transition=dict(duration=350, easing="cubic-in-out"),
    )
    if title:
        layout["title"] = dict(text=title, x=0, font=dict(size=16, color=COLORS["ink"]))
    fig.update_layout(**layout)
    grid = "rgba(27,32,34,0.09)"
    axis = "rgba(27,32,34,0.35)"
    fig.update_xaxes(gridcolor=grid, zerolinecolor=axis, linecolor=axis, automargin=True)
    fig.update_yaxes(gridcolor=grid, zerolinecolor=axis, linecolor=axis, automargin=True)
    return fig


def donut(df, names, values, color_map, height=280):
    fig = px.pie(df, names=names, values=values, hole=0.66, color=names, color_discrete_map=color_map)
    fig.update_traces(
        textinfo="percent",
        textfont=dict(size=13, color="#FFFFFF"),
        marker=dict(line=dict(color=COLORS["surface"], width=2)),
        hovertemplate="%{label}: %{value}<extra></extra>",
    )
    return style_fig(fig, height=height)


def hbar(df, y, x, color_map_col=None, color_map=None, height=280, title=None):
    """Horizontal bar with optional per-category colours."""
    kwargs = {}
    if color_map_col:
        kwargs = dict(color=color_map_col, color_discrete_map=color_map)
    fig = px.bar(df, x=x, y=y, orientation="h", **kwargs)
    fig.update_traces(marker_line_width=0, hovertemplate="%{y}: %{x:.1f}<extra></extra>")
    if not color_map_col:
        fig.update_traces(marker_color=COLORS["info"])
    fig.update_yaxes(title=None)
    fig.update_xaxes(title=None)
    return style_fig(fig, height=height, title=title)


def live_stamp():
    """Small 'Updated HH:MM:SS' label. Call inside a live fragment so it ticks with the data."""
    st.markdown(
        f'<div class="stamp" style="text-align:right;margin:-4px 0 8px">'
        f'Updated {datetime.now().strftime("%H:%M:%S")}</div>',
        unsafe_allow_html=True,
    )


UNIT_OPTIONS = ["minutes", "hours", "days"]
OFFSET_KEY = "utc_offset"
DEFAULT_OFFSET = 5.5  # India (IST). Editable in the time filter.


def _offset():
    try:
        return float(st.session_state.get(OFFSET_KEY, DEFAULT_OFFSET))
    except (TypeError, ValueError):
        return DEFAULT_OFFSET


def _resolve_window():
    """Build the Window the user has chosen. Returns (window, error_message_or_None)."""
    offset = _offset()
    choice = st.session_state.get("time_window", insights.DEFAULT_WINDOW)

    if choice == insights.CUSTOM_LABEL:
        mode = st.session_state.get("custom_mode", "Last N")
        if mode == "Last N":
            amount = int(st.session_state.get("custom_amount", 45))
            unit = st.session_state.get("custom_unit", "minutes")
            return insights.last_n_window(amount, unit, offset), None

        parts = [st.session_state.get(k) for k in
                 ("custom_start_date", "custom_start_time", "custom_end_date", "custom_end_time")]
        if any(p is None for p in parts):
            return insights.preset_window(insights.DEFAULT_WINDOW, offset), "Pick a start and an end date and time."
        start_local = datetime.combine(parts[0], parts[1])
        end_local = datetime.combine(parts[2], parts[3])
        start_utc = start_local - timedelta(hours=offset)
        end_utc = end_local - timedelta(hours=offset)
        try:
            return insights.range_window(start_utc, end_utc, offset), None
        except ValueError as exc:
            return (insights.preset_window(insights.DEFAULT_WINDOW, offset),
                    f"{exc} Showing {insights.DEFAULT_WINDOW} instead.")

    if choice not in insights.WINDOWS:
        choice = insights.DEFAULT_WINDOW
    return insights.preset_window(choice, offset), None


def current_window():
    """The window the user has selected, for pages and the assistant that don't render the filter."""
    return _resolve_window()[0]


def _custom_inputs():
    anchor = insights.anchor_time() or datetime.now()
    local_anchor = anchor + timedelta(hours=_offset())
    # Defaults are set once per session so live refreshes don't reset what the user typed.
    st.session_state.setdefault("custom_default_start", local_anchor - timedelta(hours=6))
    st.session_state.setdefault("custom_default_end", local_anchor)
    default_start = st.session_state["custom_default_start"]
    default_end = st.session_state["custom_default_end"]

    first, last = insights.data_span()
    with st.container(border=True):
        st.radio(
            "How to set the range",
            ["Last N", "Between dates"],
            horizontal=True,
            key="custom_mode",
            help="'Last N' counts back from the latest data point. 'Between dates' uses the exact times you enter.",
        )
        if st.session_state.get("custom_mode", "Last N") == "Last N":
            a, b = st.columns(2, vertical_alignment="bottom")
            a.number_input("Amount", min_value=1, max_value=3650, value=45, step=1, key="custom_amount")
            b.selectbox("Unit", UNIT_OPTIONS, key="custom_unit")
        else:
            a, b = st.columns(2)
            with a:
                st.markdown("**From**")
                st.date_input("Date", value=default_start.date(), key="custom_start_date")
                st.time_input("Time", value=default_start.time(), key="custom_start_time", step=60)
            with b:
                st.markdown("**To**")
                st.date_input("Date ", value=default_end.date(), key="custom_end_date")
                st.time_input("Time ", value=default_end.time(), key="custom_end_time", step=60)
            if first and last:
                st.caption(
                    f"Recorded data: {(first + timedelta(hours=_offset())):%d %b %Y %H:%M} → "
                    f"{(last + timedelta(hours=_offset())):%d %b %Y %H:%M} (your time). "
                    "Ranges outside this have no telemetry."
                )


def time_filter():
    """Shared time-window selector: presets, or a custom range of any length, in the user's time zone.

    Map, trends and trucks all read the same session values, so a choice on one page
    applies everywhere. Returns the chosen insights.Window."""
    options = insights.WINDOW_LABELS + [insights.CUSTOM_LABEL]
    current = st.session_state.get("time_window", insights.DEFAULT_WINDOW)
    index = options.index(current) if current in options else options.index(insights.DEFAULT_WINDOW)

    c1, c2, c3 = st.columns([1, 1, 2], vertical_alignment="bottom")
    with c1:
        st.selectbox(
            "Time window",
            options,
            index=index,
            key="time_window",
            help="Trails, fuel trends and route metrics cover this period.",
        )
    with c2:
        st.number_input(
            "Your UTC offset (hours)",
            min_value=-12.0, max_value=14.0, value=DEFAULT_OFFSET, step=0.5,
            key=OFFSET_KEY,
            help="Times are shown and entered in this time zone. India is +5.5. The database stores UTC.",
        )

    if st.session_state.get("time_window") == insights.CUSTOM_LABEL:
        _custom_inputs()

    win, error = _resolve_window()
    with c3:
        st.caption(
            f"Showing {win.local_start:%d %b %H:%M} → {win.local_end:%d %b %H:%M} "
            f"(UTC{win.offset_hours:+g}) · {win.label} · ~{win.bucket} buckets"
        )
    if error:
        st.warning(error)
    return win
