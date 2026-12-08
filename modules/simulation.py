"""Haul-cycle simulation for Mine Dispatch AI.

Each truck runs a real cycle: travel to its loading point, queue, load, haul to a dump,
tip, refuel when low, then choose the best loading point for the next cycle. Trucks move
along the haul-road network. Status comes from the cycle state, not from random draws.

Simulated time runs config.SIM_SPEEDUP times faster than the clock while pages are open.
Production, cycle times and breakdowns are recorded in the database.
"""

import heapq
import math
import random
import time

import config
from database.db import db
from modules.mine_layout import DUMP_NODES, FUEL_NODE, ROAD_EDGES, ROAD_NODES

MOVING_STATES = ("to_loader", "to_dump", "to_fuel")
COMMITTED_STATES = ("to_loader", "queued", "loading")
BREAKDOWN_ELIGIBLE = ("to_loader", "queued", "to_dump", "to_fuel")

STATE_STATUS = {
    "to_loader": "Travelling",
    "queued": "Queued",
    "loading": "Loading",
    "to_dump": "Travelling",
    "dumping": "Dumping",
    "to_fuel": "Travelling",
    "fueling": "Refuelling",
    "breakdown": "Breakdown",
}

STATE_TARGET = {
    "to_loader": "TO_SHOVEL",
    "queued": "QUEUED",
    "loading": "LOADING",
    "to_dump": "TO_DUMP",
    "dumping": "DUMPING",
    "to_fuel": "TO_FUEL",
    "fueling": "FUELING",
    "breakdown": "BREAKDOWN",
}

TRUCK_COLUMNS = {
    "state": "TEXT DEFAULT 'to_loader'",
    "route": "TEXT DEFAULT ''",
    "payload": "REAL DEFAULT 0",
    "state_left": "REAL DEFAULT 0",
    "resume_state": "TEXT DEFAULT ''",
    "queued_at": "REAL DEFAULT 0",
    "cycle_start": "REAL DEFAULT 0",
    "dump_id": "TEXT DEFAULT ''",
}
SHOVEL_COLUMNS = {
    "serving_truck": "TEXT DEFAULT ''",
}

_schema_ready = False


# ---------------------------------------------------------------------------
# Schema and small helpers
# ---------------------------------------------------------------------------
def ensure_schema():
    """Add the columns and tables the cycle model needs. Safe to run on an existing database."""
    global _schema_ready
    if _schema_ready:
        return

    truck_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(trucks)")}
    for name, decl in TRUCK_COLUMNS.items():
        if name not in truck_cols:
            db.execute(f"ALTER TABLE trucks ADD COLUMN {name} {decl}")

    shovel_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(shovels)")}
    for name, decl in SHOVEL_COLUMNS.items():
        if name not in shovel_cols:
            db.execute(f"ALTER TABLE shovels ADD COLUMN {name} {decl}")

    db.execute("CREATE TABLE IF NOT EXISTS sim_state (key TEXT PRIMARY KEY, value REAL)")
    db.execute(
        """CREATE TABLE IF NOT EXISTS production (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            truck_id TEXT, shovel_id TEXT, dump_id TEXT, tonnes REAL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            truck_id TEXT, shovel_id TEXT, dump_id TEXT, load_tonnes REAL, cycle_min REAL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    db.execute(
        """CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            truck_id TEXT, kind TEXT, reason TEXT, minutes REAL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    _schema_ready = True


def _meta_get(key, default=None):
    row = db.fetchone("SELECT value FROM sim_state WHERE key = ?", (key,))
    return default if row is None else row["value"]


def _meta_set(key, value):
    db.execute(
        "INSERT INTO sim_state (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def _dist(x1, y1, x2, y2):
    return math.hypot(x2 - x1, y2 - y1)


def _units_per_second(speed_kmh):
    # Simplified model: a truck's speed is one fixed value from the database and does not
    # depend on whether it is loaded or empty (real loaded trucks are slower, especially uphill).
    # Real accuracy needs payload sensors (pressure sensor or payload scale) or CAN bus data
    # (speed, fuel level) from the truck.
    kmh = float(speed_kmh or 0) or config.DEFAULT_TRUCK_SPEED_KMH
    return kmh * 1000 / 3600 / config.METERS_PER_UNIT


def _encode(points):
    return ";".join(f"{x:.2f},{y:.2f}" for x, y in points)


def _decode(text):
    if not text:
        return []
    return [tuple(float(v) for v in p.split(",")) for p in text.split(";") if p]


def _shortest_path(start, goal):
    """Dijkstra over the haul-road network. Returns a list of node IDs, or None."""
    if start == goal:
        return [start]
    adjacency = {}
    for a, b in ROAD_EDGES:
        w = _dist(*ROAD_NODES[a], *ROAD_NODES[b])
        adjacency.setdefault(a, []).append((b, w))
        adjacency.setdefault(b, []).append((a, w))

    best = {start: 0.0}
    prev = {}
    heap = [(0.0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if node == goal:
            break
        if d > best.get(node, float("inf")):
            continue
        for nxt, w in adjacency.get(node, []):
            nd = d + w
            if nd < best.get(nxt, float("inf")):
                best[nxt] = nd
                prev[nxt] = node
                heapq.heappush(heap, (nd, nxt))

    if goal not in prev:
        return None
    path = [goal]
    while path[-1] != start:
        path.append(prev[path[-1]])
    return list(reversed(path))


def plan_route(x, y, goal):
    """Waypoints from a position to a goal node. The truck joins the road at the nearest junction."""
    start = min(ROAD_NODES, key=lambda n: _dist(x, y, *ROAD_NODES[n]))
    path = _shortest_path(start, goal) or [goal]
    return [ROAD_NODES[n] for n in path]


def _advance(x, y, route, budget):
    """Move along the route by up to `budget` grid units. Returns (x, y, remaining_route, distance)."""
    route = list(route)
    travelled = 0.0
    while route and budget > 1e-9:
        tx, ty = route[0]
        d = _dist(x, y, tx, ty)
        if d <= budget:
            x, y = tx, ty
            budget -= d
            travelled += d
            route.pop(0)
        else:
            f = budget / d
            x += (tx - x) * f
            y += (ty - y) * f
            travelled += budget
            budget = 0.0
    return x, y, route, travelled


def _committed_count(trucks, shovel_id, exclude=None):
    return sum(
        1 for t in trucks
        if t is not exclude and t["assigned_shovel"] == shovel_id and t["state"] in COMMITTED_STATES
    )


def _best_shovel(truck, trucks, shovels):
    """Loading point with the shortest estimated cycle for this truck right now."""
    from modules.recommendation import engine  # local import: recommendation imports this module

    best = None
    for s in shovels.values():
        if s["status"] != "Available":
            continue
        ahead = _committed_count(trucks, s["shovel_id"], exclude=truck)
        cycle = engine.estimate_cycle(truck, dict(s, queue=ahead), ahead)["cycle_min"]
        if best is None or cycle < best[0]:
            best = (cycle, s["shovel_id"])
    return best[1] if best else truck["assigned_shovel"]


def _best_dump(x, y, truck, trucks):
    """Dump point with the shortest haul, adjusted for trucks already heading there."""
    best = None
    for node in DUMP_NODES:
        nx, ny = ROAD_NODES[node]
        queued = sum(
            1 for t in trucks
            if t is not truck and t["dump_id"] == node and t["state"] in ("to_dump", "dumping")
        )
        score = _dist(x, y, nx, ny) + config.DUMP_QUEUE_PENALTY * queued
        if best is None or score < best[0]:
            best = (score, node)
    return best[1]


def _goal_for(truck, state):
    if state == "to_loader":
        return truck["assigned_shovel"]
    if state == "to_dump":
        return truck["dump_id"]
    return FUEL_NODE


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
class MineSimulation:

    def sync_queues(self):
        """Set each shovel's queue to the trucks committed to it. Each truck counts once, so
        the total can never exceed the fleet size."""
        ensure_schema()
        db.execute(
            """
            UPDATE shovels SET queue = (
                SELECT COUNT(*) FROM trucks
                WHERE trucks.assigned_shovel = shovels.shovel_id
                  AND trucks.state IN ('to_loader', 'queued', 'loading')
            )
            """
        )

    def update_trucks(self, now=None):
        """Advance every truck by the real time since the last update, scaled by SIM_SPEEDUP."""
        ensure_schema()
        now = time.time() if now is None else now
        last = _meta_get("last_real")
        _meta_set("last_real", now)
        real_dt = 0.0 if last is None else min(max(now - last, 0.0), config.SIM_MAX_STEP_SECONDS)
        dt = real_dt * config.SIM_SPEEDUP
        clock = _meta_get("sim_clock", 0.0) + dt
        _meta_set("sim_clock", clock)

        trucks = [dict(r) for r in db.fetchall("SELECT * FROM trucks ORDER BY truck_id")]
        shovels = {r["shovel_id"]: dict(r) for r in db.fetchall("SELECT * FROM shovels")}

        for truck in trucks:
            self._step(truck, dt, clock, trucks, shovels)
        self._assign_loaders(trucks, shovels, clock)
        self._save(trucks, shovels)
        self.sync_queues()

    # -- one truck ------------------------------------------------------------
    def _step(self, t, dt, clock, trucks, shovels):
        state = t["state"] or "to_loader"

        if state == "breakdown":
            t["state_left"] = (t["state_left"] or 0) - dt
            if t["state_left"] <= 0:
                state = t["resume_state"] or "to_loader"
                t["resume_state"] = ""
            t["state"] = state
            t["status"] = STATE_STATUS[state]
            return

        if dt > 0 and state in BREAKDOWN_ELIGIBLE:
            if random.random() < dt / (config.BREAKDOWN_MEAN_HOURS * 3600):
                reason = random.choice(config.BREAKDOWN_REASONS)
                minutes = random.uniform(config.BREAKDOWN_MIN_MINUTES, config.BREAKDOWN_MAX_MINUTES)
                db.execute(
                    "INSERT INTO events (truck_id, kind, reason, minutes) VALUES (?, 'breakdown', ?, ?)",
                    (t["truck_id"], reason, minutes),
                )
                t["resume_state"] = state
                t["state_left"] = minutes * 60
                t["state"] = "breakdown"
                t["status"] = STATE_STATUS["breakdown"]
                return

        if state in MOVING_STATES:
            if state == "to_loader" and not t["assigned_shovel"]:
                t["assigned_shovel"] = _best_shovel(t, trucks, shovels)
                t["route"] = ""
            if state == "to_loader" and not t["cycle_start"]:
                t["cycle_start"] = clock
            goal = _goal_for(t, state)
            route = _decode(t["route"]) or plan_route(t["location_x"], t["location_y"], goal)
            x, y, route, travelled = _advance(
                t["location_x"], t["location_y"], route, _units_per_second(t["speed"]) * dt
            )
            # Simplified model: fuel burn is a fixed config.FUEL_PER_UNIT per grid unit travelled,
            # whatever the payload (real loaded trucks burn more fuel than empty ones).
            # Real accuracy needs payload sensors (pressure sensor or payload scale) or CAN bus
            # data (speed, fuel level) from the truck.
            t["fuel"] = max(0.0, (t["fuel"] or 0) - travelled * config.FUEL_PER_UNIT)
            t["location_x"], t["location_y"] = x, y
            t["route"] = _encode(route)

            if route:
                t["state"] = state
            else:
                # Arrived: snap to the goal and start the next activity.
                t["location_x"], t["location_y"] = ROAD_NODES[goal]
                t["route"] = ""
                if state == "to_loader":
                    t["state"], t["queued_at"] = "queued", clock
                elif state == "to_dump":
                    t["state"], t["state_left"] = "dumping", config.DUMP_MINUTES * 60
                else:
                    t["state"], t["state_left"] = "fueling", config.FUEL_MINUTES * 60
            t["status"] = STATE_STATUS[t["state"]]
            return

        if state == "loading":
            t["state_left"] = (t["state_left"] or 0) - dt
            if t["state_left"] <= 0:
                shovels[t["assigned_shovel"]]["serving_truck"] = ""
                t["payload"] = float(t["capacity"])
                t["dump_id"] = _best_dump(t["location_x"], t["location_y"], t, trucks)
                t["route"] = _encode(plan_route(t["location_x"], t["location_y"], t["dump_id"]))
                t["state"] = "to_dump"
            t["status"] = STATE_STATUS[t["state"]]
            return

        if state == "dumping":
            t["state_left"] = (t["state_left"] or 0) - dt
            if t["state_left"] <= 0:
                db.execute(
                    "INSERT INTO production (truck_id, shovel_id, dump_id, tonnes) VALUES (?, ?, ?, ?)",
                    (t["truck_id"], t["assigned_shovel"], t["dump_id"], t["payload"]),
                )
                db.execute(
                    "INSERT INTO cycles (truck_id, shovel_id, dump_id, load_tonnes, cycle_min) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (t["truck_id"], t["assigned_shovel"], t["dump_id"], t["payload"],
                     (clock - t["cycle_start"]) / 60),
                )
                t["payload"] = 0.0
                t["dump_id"] = ""
                if (t["fuel"] or 0) < config.FUEL_REFILL_AT:
                    t["state"] = "to_fuel"
                    t["route"] = _encode(plan_route(t["location_x"], t["location_y"], FUEL_NODE))
                else:
                    self._start_next_cycle(t, clock, trucks, shovels)
            t["status"] = STATE_STATUS[t["state"]]
            return

        if state == "fueling":
            t["state_left"] = (t["state_left"] or 0) - dt
            if t["state_left"] <= 0:
                t["fuel"] = 100.0
                self._start_next_cycle(t, clock, trucks, shovels)
            t["status"] = STATE_STATUS[t["state"]]
            return

        # 'queued' waits for a free shovel (see _assign_loaders).
        t["status"] = STATE_STATUS.get(state, "Queued")

    def _start_next_cycle(self, t, clock, trucks, shovels):
        t["assigned_shovel"] = _best_shovel(t, trucks, shovels)
        t["state"] = "to_loader"
        t["cycle_start"] = clock
        t["route"] = _encode(plan_route(t["location_x"], t["location_y"], t["assigned_shovel"]))

    # -- shovels ----------------------------------------------------------------
    def _assign_loaders(self, trucks, shovels, clock):
        """A free shovel takes the first truck in its queue."""
        for s in shovels.values():
            if s["serving_truck"]:
                continue
            queued = sorted(
                (t for t in trucks if t["state"] == "queued" and t["assigned_shovel"] == s["shovel_id"]),
                key=lambda t: t["queued_at"] or 0,
            )
            if not queued:
                continue
            truck = queued[0]
            truck["state"] = "loading"
            truck["state_left"] = float(truck["capacity"]) / max(float(s["loading_rate"]), 1.0) * 3600
            truck["status"] = STATE_STATUS["loading"]
            s["serving_truck"] = truck["truck_id"]

    # -- persistence ------------------------------------------------------------
    def _save(self, trucks, shovels):
        for t in trucks:
            t["target"] = STATE_TARGET.get(t["state"], "TO_SHOVEL")
            db.execute(
                """
                UPDATE trucks SET
                    location_x=?, location_y=?, fuel=?, status=?, target=?, assigned_shovel=?,
                    state=?, route=?, payload=?, state_left=?, resume_state=?,
                    queued_at=?, cycle_start=?, dump_id=?
                WHERE truck_id=?
                """,
                (
                    t["location_x"], t["location_y"], t["fuel"], t["status"], t["target"],
                    t["assigned_shovel"], t["state"], t["route"], t["payload"], t["state_left"],
                    t["resume_state"], t["queued_at"], t["cycle_start"], t["dump_id"],
                    t["truck_id"],
                ),
            )
            db.execute(
                "INSERT INTO truck_history (truck_id, location_x, location_y, fuel, status) "
                "VALUES (?, ?, ?, ?, ?)",
                (t["truck_id"], t["location_x"], t["location_y"], t["fuel"], t["status"]),
            )
        for s in shovels.values():
            db.execute(
                "UPDATE shovels SET serving_truck=? WHERE shovel_id=?",
                (s["serving_truck"], s["shovel_id"]),
            )


simulation = MineSimulation()
