# Mine Dispatch AI

AI-based truck dispatch and fleet monitoring for open-pit mining operations.

## Features

- **Command Center**: fleet summary, KPIs, module navigation and system status
- **Fleet Dashboard**: utilisation, fuel levels, shovel queues and truck table, refreshed automatically
- **Live Mine Map**: real-time truck positions across the pit, haul roads and assets
- **Dispatch Recommendations**: loading-point ranking by estimated round-trip cycle time (travel, queue, loading, haul, tipping, return)
- **Haul cycle**: each truck travels to a loading point, queues, loads, hauls to the nearest dump, tips, refuels when low, then picks the best loading point for its next cycle
- **Haul roads**: trucks follow the road network between loading points, dumps and the fuel station
- **Production and delays**: tonnes delivered, measured cycle times by loading point, and logged breakdowns with reasons
- **Trucks** and **Shovels**: searchable directories with telemetry and queue detail
- **Analytics**: status mix, fuel trend, movement and utilisation
- **Time window filter**: presets from 15 min to 30 days, or a custom range of any length (last N minutes, hours or days, or exact start and end times), shared by the map, analytics and trucks pages
- **Trajectories**: truck paths on the live map, filterable per truck and limited to the selected window
- **Fuel trends**: average fuel and fuel used, bucketed to suit the selected window
- **Fuel efficiency anomalies**: trucks using unusually much fuel per distance, and low-fuel trucks
- **AI assistant**: floating "Ask AI" panel on every page, answering from the data on screen

## Design system

The interface is styled from a single stylesheet, `assets/styles.css`:

- **Tokens** (CSS custom properties): colour, type scale, radii, elevation and motion
- **Shell**: grouped sidebar navigation (`modules/nav.py`), page header with breadcrumbs and live indicator
- **Components**: KPI cards with trend deltas, status badges, shovel cards, panels, empty states
- **Motion**: hover lift on cards, animated progress bars, live pulse; respects `prefers-reduced-motion`
- **Responsive**: breakpoints at 1280, 1024, 768 and 480 px. Columns wrap to two per row on tablets and stack on phones; KPI grids reflow to two columns

Python helpers in `modules/ui.py` render the components and style Plotly charts to match the theme.

## Setup

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Optional: add a Mistral key to a `.env` file in the project root:

```
MISTRAL_API_KEY=your_key_here
MISTRAL_MODEL=mistral-small-latest   # optional
```

**Card definitions.** Each card on the dashboard and loading-point pages means one thing:
- *Travelling*: trucks on haul roads, split into loaded (to a dump) and empty (to a loader or the fuel station).
- *Loading*: trucks being filled at a loading point right now.
- *Dumping*: trucks tipping at a dump point.
- *Waiting in queue*: trucks at a loading point that haven't started loading yet.
- *Committed*: trucks assigned to a loading point, including ones still driving in.
- *Busy / Free loading point*: Busy when a truck is being loaded there.
- *Operating*: travelling, loading or dumping. Queued and broken-down trucks are not operating.

Simulated time runs 10 times faster than the clock while pages are open (`SIM_SPEEDUP` in `config.py`). The simulation pauses when no page is open. Tune the cycle model in `config.py` (speed scale, fuel use, breakdowns, dump queue penalty).

Without a key the assistant still answers from the live data (fuel, anomalies, status, routes, shovels). It just doesn't use the language model.

## Troubleshooting the AI assistant

1. Run `python check_setup.py` from the project folder. It shows which `.env` file is read, whether the key is loaded, and whether the provider accepts it.
2. The `.env` file must be in the project folder (the one containing `app.py`), with no quotes or spaces around the key.
3. After editing `.env`, stop the app (Ctrl+C) and start it again. Settings are read only at startup.
4. If the assistant says "Gemini returned HTTP 401" or "403", the key is wrong or not enabled for the Gemini API. Create a new key and try again.
5. The page caption shows which model is in use. "Offline" means no key was loaded.

## Run

Run from the project root, because the database path is relative:

```bash
streamlit run app.py
```

## Future work

The simulation and dispatch estimates use simplified models. These notes list what a real deployment would change. None of them are implemented yet.

- **Loaded and empty speed.** Truck speed is one fixed value and ignores whether the truck is loaded or empty (`_units_per_second` in `modules/simulation.py`). Real trucks are slower when loaded, so this needs payload sensors (a pressure sensor or payload scale) or CAN bus data (speed).
- **Payload-based fuel use.** Fuel burn is a fixed `FUEL_PER_UNIT` per grid unit, whatever the payload. Real consumption depends on load, grade and speed, so this needs payload sensors or CAN bus data (fuel level).
- **Measured fuel tank level.** Fuel is simulated as a percentage of an assumed tank (`FUEL_TANK_LITRES`). A real system would read the actual tank level from the truck, for example from CAN bus data.
- **Real haul distance.** Dispatch estimates use straight-line (Euclidean) distance (`distance()` in `modules/recommendation.py`). Real haul roads are not straight. A real deployment needs exact GPS coordinates of the loaders, dumps and fuel station, and a surveyed mine map to measure distance along the haul roads.

## Project structure

```
app.py                 Entry point: page config, logo, navigation shell
assets/
  styles.css           Design system (tokens, components, responsive rules)
  logo.svg             Sidebar logo
pages/                 One file per screen (Home, Dashboard, Mine_Map, ...)
modules/
  ui.py                Components and chart styling helpers
  nav.py               Page registry and sidebar grouping
  analytics.py         Fleet KPIs and history queries
  insights.py          Time windows, fuel and route metrics, anomaly checks, assistant context
  assistant.py         Floating AI panel, Mistral client and offline answers
  simulation.py        Truck movement simulation
  recommendation.py    Shovel scoring engine
  mine_renderer.py     Plotly mine map
  mine_layout.py       Fixed asset positions
database/              SQLite access and schema initialisation
.streamlit/config.toml Theme base colours
```

## Visual design

The interface uses a "survey sheet" look: a stone-grey page inside a coal-black sidebar, with hi-vis yellow reserved for actions and selection. Status colours follow mining convention (blue travelling, ochre queued, orange loading, green dumping, purple refuelling, red breakdown). Titles and figures use Barlow Condensed; body text uses Barlow. Fonts load from Google Fonts, so the first load needs internet access; without it the browser falls back to Roboto.

- Styles: `assets/styles.css` (tokens at the top). Theme: `.streamlit/config.toml`.
- Chart colours mirror the CSS in `modules/ui.py` (`COLORS`) and `modules/mine_renderer.py`.
- The `icon` arguments on `ui.header`, `ui.kpi_row` and `ui.empty_state` are still accepted but no longer drawn, so existing pages keep working.
