from pathlib import Path
from dotenv import load_dotenv
import os

# Base project directory
BASE_DIR = Path(__file__).resolve().parent

# Load .env from the project folder, whatever folder the app is started from.
load_dotenv(BASE_DIR / ".env", override=True)


def _key(name):
    """Read an API key from the environment, ignoring surrounding spaces and quotes."""
    value = (os.getenv(name) or "").strip().strip('"').strip("'")
    return value or None

# Database path
DATABASE_PATH = BASE_DIR / "database" / "mine.db"

# Mistral API Key
MISTRAL_API_KEY = _key("MISTRAL_API_KEY")

# Mistral model used by the assistant (override in .env if needed)
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-small-latest")

# Application settings
APP_NAME = "AI Truck Dispatch Recommendation System"
PAGE_TITLE = APP_NAME
PAGE_ICON = "🚚"
# Cycle-time model assumptions (edit to match your mine)
# Mine grid coordinates run 0-100. This sets how many metres one grid unit represents.
METERS_PER_UNIT = 50
# Time to tip a load at the crusher, in minutes.
DUMP_MINUTES = 4
# Used when a truck reports zero speed (e.g. idle), in km/h.
DEFAULT_TRUCK_SPEED_KMH = 20

# ---------------------------------------------------------------------------
# Haul-cycle simulation
# ---------------------------------------------------------------------------
# Simulated time runs this many times faster than the clock, while pages are open.
SIM_SPEEDUP = 10
# Longest real-time gap one update can advance (stops huge jumps after a long pause).
SIM_MAX_STEP_SECONDS = 30

# Fuel burnt per mine-grid unit travelled, in % of tank.
FUEL_PER_UNIT = 0.08
# Trucks go to refuel below this level.
FUEL_REFILL_AT = 25
# Time spent refuelling, in minutes of simulated time.
FUEL_MINUTES = 5

# Random breakdowns: average hours between breakdowns per truck, and their length.
BREAKDOWN_MEAN_HOURS = 8
BREAKDOWN_MIN_MINUTES = 10
BREAKDOWN_MAX_MINUTES = 30
BREAKDOWN_REASONS = [
    "Mechanical fault",
    "Tyre inspection",
    "Waiting for grader",
    "Shift change",
    "Operator break",
]

# Extra cost, in grid units, of sending a truck to a dump that already has trucks queued.
DUMP_QUEUE_PENALTY = 15

# Statuses that count as "operating" (moving or working) for utilisation and active-truck counts.
OPERATING_STATUSES = ("travelling", "loading", "dumping")

# Telemetry continuity: two records further apart than this (seconds of real time)
# are treated as a gap, e.g. the app was closed. Distance and fuel are not counted across gaps.
TRACKING_GAP_SECONDS = 60

# Fuel tank capacity used to show fuel in litres. The data stores fuel as a percentage of the
# tank, so this must match your trucks. 1,000 L is an assumption (large haul trucks vary).
FUEL_TANK_LITRES = 1000


def fuel_litres(percent_of_tank):
    """Convert a fuel amount given as a percentage of one tank into litres."""
    return percent_of_tank / 100 * FUEL_TANK_LITRES

# Language model for the assistant. Set GEMINI_API_KEY (Google Gemini) and/or MISTRAL_API_KEY.
# LLM_PROVIDER: "auto" (Gemini if its key is set, otherwise Mistral), "gemini" or "mistral".
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto")
GEMINI_API_KEY = _key("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
