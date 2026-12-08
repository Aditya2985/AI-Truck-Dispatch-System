"""Dispatch engine: ranks available loading points for a truck by estimated cycle time.

Cycle time is one full round trip: travel to the loading point, wait in the queue,
load, haul to the crusher, tip, and return to the loading point. Lower is better.
This is an estimate from current positions, speeds, queues and loading rates.
"""

import math

import config
from database.db import db
from modules.mine_layout import DUMP_NODES, ROAD_NODES
from modules.simulation import COMMITTED_STATES, simulation


class RecommendationEngine:

    @staticmethod
    def distance(x1, y1, x2, y2):
        return math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)

    @staticmethod
    def _speed_m_per_min(truck):
        kmh = float(truck["speed"] or 0)
        if kmh <= 0:
            kmh = config.DEFAULT_TRUCK_SPEED_KMH
        return kmh * 1000 / 60

    def estimate_cycle(self, truck, shovel, queue_ahead):
        """Break one truck's round trip to one shovel into minutes per stage."""
        metres = config.METERS_PER_UNIT
        speed = self._speed_m_per_min(truck)

        to_shovel_m = self.distance(
            truck["location_x"], truck["location_y"],
            shovel["location_x"], shovel["location_y"],
        ) * metres
        # Haul to the nearest dump point.
        haul_m = min(
            self.distance(shovel["location_x"], shovel["location_y"], *ROAD_NODES[d])
            for d in DUMP_NODES
        ) * metres

        load_min = float(truck["capacity"]) / max(float(shovel["loading_rate"]), 1.0) * 60
        travel_min = to_shovel_m / speed
        wait_min = queue_ahead * load_min
        haul_min = haul_m / speed
        return_min = haul_m / speed
        dump_min = config.DUMP_MINUTES

        return {
            "travel_min": travel_min,
            "wait_min": wait_min,
            "load_min": load_min,
            "haul_min": haul_min,
            "dump_min": dump_min,
            "return_min": return_min,
            "cycle_min": travel_min + wait_min + load_min + haul_min + dump_min + return_min,
            "distance_units": self.distance(
                truck["location_x"], truck["location_y"],
                shovel["location_x"], shovel["location_y"],
            ),
        }

    def rank_shovels(self, truck_id):
        """Every available loading point for a truck, fastest estimated cycle first."""
        truck = db.fetchone("SELECT * FROM trucks WHERE truck_id = ?", (truck_id,))
        if truck is None:
            return []

        simulation.sync_queues()
        shovels = db.fetchall("SELECT * FROM shovels WHERE status='Available'")
        truck_committed = truck["state"] in COMMITTED_STATES

        ranked = []
        for shovel in shovels:
            # If this truck is already counted in this loading point's queue, don't wait behind itself.
            own = 1 if truck_committed and shovel["shovel_id"] == truck["assigned_shovel"] else 0
            queue_ahead = max(int(shovel["queue"]) - own, 0)
            est = self.estimate_cycle(truck, shovel, queue_ahead)
            ranked.append({
                "truck": truck["truck_id"],
                "shovel": shovel["shovel_id"],
                "distance": round(est["distance_units"], 2),
                "queue": queue_ahead,
                "loading_rate": float(shovel["loading_rate"]),
                "travel_min": round(est["travel_min"], 1),
                "wait_min": round(est["wait_min"], 1),
                "load_min": round(est["load_min"], 1),
                "haul_min": round(est["haul_min"] + est["return_min"], 1),
                "dump_min": round(est["dump_min"], 1),
                "cycle_min": round(est["cycle_min"], 1),
            })

        ranked.sort(key=lambda r: r["cycle_min"])
        return ranked

    def recommend_shovel(self, truck_id):
        ranked = self.rank_shovels(truck_id)
        return ranked[0] if ranked else None


engine = RecommendationEngine()
