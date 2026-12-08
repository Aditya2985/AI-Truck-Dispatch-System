"""Context-aware assistant: answers questions using the live data on the current page.

- With MISTRAL_API_KEY set, questions go to Mistral with a snapshot of the live data.
- Without a key, the same questions are answered from the data directly, so the panel
  still works offline.
"""

import json
import urllib.error
import urllib.request

import streamlit as st

import config
from modules import insights, ui

API_URL = "https://api.mistral.ai/v1/chat/completions"
MAX_CONTEXT_CHARS = 14000
HISTORY_TURNS = 8

SYSTEM_PROMPT = """You are the in-app assistant for Mine Dispatch AI, a dashboard for an open-pit mine fleet.
Answer ONLY from the LIVE DATA JSON provided in this message. If the answer is not in the data, say so
plainly and point the user to the page that would show it.
Rules:
- Quote numbers exactly as they appear in the data. Never invent trucks, shovels, values or times.
- Fuel levels are percentages of the tank; fuel used is in litres, for a tank of the size given in fleet_now.fuel_tank_litres. Positions are mine grid coordinates from 0 to 100.
- Distance is in mine grid units. Efficiency is fuel % used per 100 distance units; higher means more fuel per distance.
- The time window ends at the latest recorded data point and covers the period the user selected.
- Distance and fuel are counted only over continuous telemetry. tracked_hours and coverage_pct show how much of the window had data; say so when coverage is low, because totals are then lower than the real figures.
- Be concise. Use a short list only when comparing several trucks or shovels.
- Answer questions about this mine: its trucks, loading points, production, cycle times, fuel, routes,
  breakdowns, and what the dashboard and Analytics pages show. Use per_truck_performance to compare trucks;
  name the measure you used when ranking.
- For greetings or "how is the mine", reply briefly and give a one-line status from the data.
- Decline only unrelated requests (jokes, general knowledge, personal advice), in one short sentence,
  and offer what you can answer from the data."""

GREETING = (
    "Hi, I'm your mine assistant. I can explain what's on this page, "
    "compare trucks and shovels, and flag fuel anomalies. Ask me anything about the live data."
)

QUICK_PROMPTS = [
    ("Fuel status", "fuel status"),
    ("Anomalies", "anomalies"),
    ("Vehicle status", "vehicle status"),
    ("Route summary", "route summary"),
]


# ---------------------------------------------------------------------------
# Local, data-only answers (used offline and for quick prompts)
# ---------------------------------------------------------------------------
def _fmt_window(ctx):
    w = ctx["time_window"]
    return f"{w['label']} ({w['from']} → {w['to']})"


def _fuel_text(ctx):
    trucks = sorted(ctx["trucks_now"], key=lambda t: t["fuel_pct"])
    if not trucks:
        return "No trucks are registered."
    lines = [f"Fuel right now, lowest first (average {ctx['fleet_now']['average_fuel_pct']}%):"]
    for t in trucks:
        flag = " ⚠️ low" if t["fuel_pct"] < insights.LOW_FUEL_PCT else ""
        lines.append(f"- **{t['truck_id']}**: {t['fuel_pct']}%{flag}")
    used = ctx["window_summary"]["fleet_fuel_used_litres"]
    lines.append(f"\nFuel used across the fleet in the {_fmt_window(ctx)}: {used} L (tracked time only).")
    return "\n".join(lines)


def _anomaly_text(ctx):
    items = ctx["anomalies"]
    if not items:
        return f"No fuel anomalies in the {_fmt_window(ctx)}. All trucks are within normal range."
    lines = [f"Found {len(items)} anomaly(ies) in the {_fmt_window(ctx)}:"]
    for a in items:
        lines.append(f"- **{a['truck_id']}** — {a['type']}: {a['detail']}")
    return "\n".join(lines)


def _status_text(ctx):
    lines = [f"Vehicle status now ({ctx['fleet_now']['operating_trucks']} of {ctx['fleet_now']['total_trucks']} operating):"]
    for t in ctx["trucks_now"]:
        lines.append(
            f"- **{t['truck_id']}**: {t['status']}, fuel {t['fuel_pct']}%, "
            f"shovel {t['assigned_shovel']}, at ({t['position'][0]}, {t['position'][1]})"
        )
    return "\n".join(lines)


def _route_text(ctx):
    rows = ctx["per_truck_in_window"]
    if not rows:
        return f"No route data in the {_fmt_window(ctx)}. Start the Live Mine Map to record movement."
    lines = [f"Route activity in the {_fmt_window(ctx)} (fleet distance {ctx['window_summary']['fleet_distance_units']} units):"]
    for r in sorted(rows, key=lambda r: r["distance"], reverse=True):
        cov = f", telemetry coverage {r['coverage_pct']}%" if r.get("coverage_pct") is not None else ""
        litres = round(config.fuel_litres(r["fuel_used"]), 1)
        lines.append(f"- **{r['truck_id']}**: {r['distance']} units, {litres} L fuel used{cov}")
    return "\n".join(lines)


def _shovel_text(ctx):
    f = ctx["fleet_now"]
    lines = [f"Loading points now: {f['loading_points_busy']} busy, {f['loading_points_free']} free, "
             f"{f['trucks_waiting_in_queue']} truck(s) waiting in queue:"]
    for s in ctx["loading_points_now"]:
        being = f"loading {s['truck_being_loaded']}" if s["truck_being_loaded"] else "free"
        lines.append(f"- **{s['shovel_id']}**: {being}, {s['trucks_waiting']} waiting, "
                     f"{s['trucks_committed']} committed, rate {s['loading_rate_t_per_h']:.0f} t/h")
    return "\n".join(lines)


def _summary_text(ctx):
    f = ctx["fleet_now"]
    return (
        f"You're on **{ctx['page']}**. {f['operating_trucks']} of {f['total_trucks']} trucks are operating, "
        f"average fuel {f['average_fuel_pct']}%, {f['loading_points_free']} loading points free, "
        f"{len(ctx['anomalies'])} anomaly(ies) in the {_fmt_window(ctx)}."
    )


def local_answer(question, ctx):
    q = question.lower()
    if any(k in q for k in ["anomal", "efficien", "waste", "high fuel"]):
        return _anomaly_text(ctx)
    if any(k in q for k in ["route", "distance", "travel", "path", "covered"]):
        return _route_text(ctx)
    if any(k in q for k in ["shovel", "queue", "loading"]):
        return _shovel_text(ctx)
    if any(k in q for k in ["fuel", "low"]):
        return _fuel_text(ctx)
    if any(k in q for k in ["status", "where", "idle", "truck", "vehicle"]):
        return _status_text(ctx)
    return _summary_text(ctx)


# ---------------------------------------------------------------------------
# Mistral
# ---------------------------------------------------------------------------
class AssistantError(RuntimeError):
    pass


def _call_mistral(messages):
    body = json.dumps({
        "model": config.MISTRAL_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 600,
    }).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {config.MISTRAL_API_KEY}",
            "User-Agent": "MineDispatchAI/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as exc:
        raise AssistantError(
            f"Mistral returned HTTP {exc.code}. Check MISTRAL_API_KEY and MISTRAL_MODEL in .env."
        )
    except OSError:  # URLError and socket timeouts are both OSError
        raise AssistantError("Could not reach the Mistral API. Check your internet connection.")


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _provider():
    """Which language model to use, or None for offline answers."""
    choice = (config.LLM_PROVIDER or "auto").lower()
    if choice == "gemini" and config.GEMINI_API_KEY:
        return "gemini"
    if choice == "mistral" and config.MISTRAL_API_KEY:
        return "mistral"
    if choice == "auto":
        if config.GEMINI_API_KEY:
            return "gemini"
        if config.MISTRAL_API_KEY:
            return "mistral"
    return None


def _gemini_error(code):
    """A short, accurate message for a Gemini HTTP error."""
    if code in (429, 503):
        return (f"Gemini is busy or over its free quota right now (HTTP {code}). "
                "Wait a few minutes and try again.")
    if code == 404:
        return f"Gemini model '{config.GEMINI_MODEL}' was not found. Set GEMINI_MODEL in .env to a model your key can use."
    if code in (401, 403):
        return f"Gemini rejected the key (HTTP {code}). Check GEMINI_API_KEY in .env, or create a new key."
    return f"Gemini returned HTTP {code}. Try again."


def _call_gemini(system, turns):
    """turns: list of {role, content}. Gemini calls the assistant role 'model'."""
    contents = [
        {"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]}
        for t in turns
    ]
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 600},
    }).encode("utf-8")
    req = urllib.request.Request(
        GEMINI_URL.format(model=config.GEMINI_MODEL),
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": config.GEMINI_API_KEY,
            "User-Agent": "MineDispatchAI/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except urllib.error.HTTPError as exc:
        raise AssistantError(
            f"Gemini returned HTTP {exc.code}. Check GEMINI_API_KEY and GEMINI_MODEL in .env."
        )
    except OSError:  # URLError and socket timeouts are both OSError
        raise AssistantError("Could not reach the Gemini API. Check your internet connection.")
    except (KeyError, IndexError, ValueError):
        raise AssistantError("Gemini returned an unexpected response. Try again.")


def ask(question, history, ctx):
    """history: prior chat messages (dicts with role/content), ending with the new question."""
    provider = _provider()
    if provider is None:
        return (
            "_No language model key is set. Add GEMINI_API_KEY or MISTRAL_API_KEY to `.env` for full answers. "
            "Here is the answer from the live data:_\n\n" + local_answer(question, ctx)
        )

    context_text = json.dumps(ctx, default=str)[:MAX_CONTEXT_CHARS]
    system = f"{SYSTEM_PROMPT}\n\nLIVE DATA:\n{context_text}"
    turns = [{"role": m["role"], "content": m["content"]} for m in history[-HISTORY_TURNS:]]
    # Gemini requires the conversation to start with a user message; drop the greeting.
    while turns and turns[0]["role"] != "user":
        turns.pop(0)

    try:
        if provider == "gemini":
            return _call_gemini(system, turns)
        messages = [{"role": "system", "content": system}] + turns
        return _call_mistral(messages)
    except AssistantError as exc:
        return f"⚠️ {exc}\n\nFrom the live data instead:\n\n{local_answer(question, ctx)}"


def _sse_lines(resp):
    """Yield the payload of each 'data:' line from a server-sent-events response."""
    for raw in resp:
        line = raw.decode("utf-8", errors="replace").strip()
        if line.startswith("data:"):
            yield line[5:].strip()


def _stream_gemini(system, turns):
    contents = [
        {"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]}
        for t in turns
    ]
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 800},
    }).encode("utf-8")
    url = GEMINI_URL.format(model=config.GEMINI_MODEL) + "?alt=sse"
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "x-goog-api-key": config.GEMINI_API_KEY,
        "User-Agent": "MineDispatchAI/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            for payload in _sse_lines(resp):
                try:
                    event = json.loads(payload)
                except ValueError:
                    continue
                parts = (event.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts)
                if text:
                    yield text
    except urllib.error.HTTPError as exc:
        raise AssistantError(_gemini_error(exc.code))
    except OSError:  # URLError and socket timeouts are both OSError
        raise AssistantError("Could not reach the Gemini API. Check your internet connection.")


def _stream_mistral(messages):
    body = json.dumps({
        "model": config.MISTRAL_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 800,
        "stream": True,
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "Authorization": f"Bearer {config.MISTRAL_API_KEY}",
        "User-Agent": "MineDispatchAI/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            for payload in _sse_lines(resp):
                if payload == "[DONE]":
                    break
                try:
                    event = json.loads(payload)
                except ValueError:
                    continue
                text = (event.get("choices") or [{}])[0].get("delta", {}).get("content")
                if text:
                    yield text
    except urllib.error.HTTPError as exc:
        raise AssistantError(f"Mistral returned HTTP {exc.code}. Check MISTRAL_API_KEY and MISTRAL_MODEL in .env.")
    except OSError:  # URLError and socket timeouts are both OSError
        raise AssistantError("Could not reach the Mistral API. Check your internet connection.")


def stream_answer(question, history, ctx):
    """Generator of answer text, for st.write_stream. history ends with the new question."""
    provider = _provider()
    if provider is None:
        yield ("_No language model key is set, so this answer comes from the live data. "
               "Add GEMINI_API_KEY or MISTRAL_API_KEY to `.env` for full answers._\n\n")
        yield local_answer(question, ctx)
        return

    context_text = json.dumps(ctx, default=str)[:MAX_CONTEXT_CHARS]
    system = f"{SYSTEM_PROMPT}\n\nLIVE DATA:\n{context_text}"
    turns = [{"role": m["role"], "content": m["content"]} for m in history[-HISTORY_TURNS:]]
    while turns and turns[0]["role"] != "user":
        turns.pop(0)

    try:
        if provider == "gemini":
            yield from _stream_gemini(system, turns)
        else:
            yield from _stream_mistral([{"role": "system", "content": system}] + turns)
    except AssistantError as exc:
        yield f"\n\n⚠️ {exc}\n\nFrom the live data instead:\n\n{local_answer(question, ctx)}"


def provider_label():
    p = _provider()
    if p is None:
        return "Offline: no key found. Add GEMINI_API_KEY to the .env file in the project folder"
    return {"gemini": f"Gemini · {config.GEMINI_MODEL}", "mistral": f"Mistral · {config.MISTRAL_MODEL}"}[p]


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------
def _state():
    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = [{"role": "assistant", "content": GREETING}]
    return st.session_state["chat_messages"]


@st.fragment
def chat_panel(page, focus=None):
    """Chat body. Lives in a fragment so sending a message does not reload the page."""
    messages = _state()
    win = ui.current_window()
    ctx = insights.build_context(win, page, focus)

    w = ctx["time_window"]
    st.caption(f"Using live data: {page} · {w['label']} · {w['from']} → {w['to']}")

    history_box = st.container(height=340, border=False)

    cols = st.columns(len(QUICK_PROMPTS))
    for col, (label_text, prompt) in zip(cols, QUICK_PROMPTS):
        with col:
            if st.button(label_text, key=f"quick_{prompt}", width="stretch"):
                messages.append({"role": "user", "content": label_text})
                messages.append({"role": "assistant", "content": local_answer(prompt, ctx)})

    with st.form("chat_form", clear_on_submit=True, border=False):
        question = st.text_input(
            "Ask about the live data",
            placeholder="e.g. Which truck is using the most fuel?",
            label_visibility="collapsed",
        )
        send = st.form_submit_button("Send", type="primary", width="stretch")

    if send and question.strip():
        messages.append({"role": "user", "content": question.strip()})
        with st.spinner("Checking the live data…"):
            answer = ask(question.strip(), messages, ctx)
        messages.append({"role": "assistant", "content": answer})

    with history_box:
        for m in messages:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])


def render_chat(page, focus=None):
    """Floating 'Ask AI' button and panel, fixed to the bottom-right of every page."""
    with st.container(key="chat_fab"):
        with st.popover("Ask AI", icon=":material/forum:", help="Ask questions about the live data on this page"):
            chat_panel(page, focus)


def render_page(page):
    """Full-page assistant (used by the AI Assistant screen)."""
    chat_panel(page)


SUGGESTIONS = [
    "Which trucks are waiting in the queue, and at which loading points?",
    "Are there any fuel anomalies in this window?",
    "What is the status of each truck right now?",
    "How many tonnes were delivered, and what was the average cycle time?",
]
PAGE_KEY = "page_chat"


def render_full_chat(page="AI Assistant"):
    """Full-page chat: streams answers, grounded in the live data at the time of each question."""
    if PAGE_KEY not in st.session_state:
        st.session_state[PAGE_KEY] = []
    msgs = st.session_state[PAGE_KEY]

    top = st.columns([3, 1], vertical_alignment="center")
    with top[0]:
        st.caption(f"Model: {provider_label()}. Answers use the live data for the selected time window.")
    with top[1]:
        if st.button("Clear chat", width="stretch", disabled=not msgs):
            st.session_state[PAGE_KEY] = []
            st.rerun()

    if not msgs:
        st.markdown("**Try asking:**")
        cols = st.columns(2)
        for i, text in enumerate(SUGGESTIONS):
            with cols[i % 2]:
                if st.button(text, key=f"suggest_{i}", width="stretch"):
                    st.session_state["pending_question"] = text

    for m in msgs:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

    question = st.chat_input("Ask about the live mine data…")
    question = question or st.session_state.pop("pending_question", None)

    if question:
        msgs.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        win = ui_window()
        ctx = insights.build_context(win, page, None)
        with st.chat_message("assistant"):
            answer = st.write_stream(stream_answer(question, msgs, ctx))
        msgs.append({"role": "assistant", "content": answer})


def ui_window():
    from modules import ui
    return ui.current_window()
