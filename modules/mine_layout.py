"""Fixed mine geometry: haul-road network, loading points, dump points and fuel station.

Coordinates are mine-grid units (0 to 100). Shovel node IDs match the shovel IDs in the
database, and the shovel positions must match the shovel rows.
"""

# Every point a truck can route through. Named points are shovels, dumps and the fuel
# station; J1 to J3 are road junctions.
ROAD_NODES = {
    "C": (10, 10),     # crusher (dump)
    "D2": (90, 50),    # dump 2 / stockpile
    "F": (90, 10),     # fuel station
    "S01": (70, 30),   # loading point
    "S02": (80, 60),   # loading point
    "S03": (55, 75),   # loading point
    "J1": (50, 20),
    "J2": (60, 45),
    "J3": (35, 60),
}

# Haul roads (undirected). Trucks follow the shortest path along these.
ROAD_EDGES = [
    ("C", "J1"), ("J1", "F"), ("J1", "J2"), ("F", "S01"), ("S01", "D2"),
    ("S01", "J2"), ("D2", "S02"), ("S02", "J2"), ("J2", "S03"), ("J2", "J3"), ("J3", "C"),
]

DUMP_NODES = ["C", "D2"]
FUEL_NODE = "F"
SHOVEL_NODES = ["S01", "S02", "S03"]

MINE_LAYOUT = {
    "nodes": ROAD_NODES,
    "edges": ROAD_EDGES,
    "dumps": DUMP_NODES,
    "fuel_node": FUEL_NODE,
    "shovels": [
        {"id": n, "x": ROAD_NODES[n][0], "y": ROAD_NODES[n][1]} for n in SHOVEL_NODES
    ],
    "crusher": {"x": ROAD_NODES["C"][0], "y": ROAD_NODES["C"][1]},
    "dump_2": {"x": ROAD_NODES["D2"][0], "y": ROAD_NODES["D2"][1]},
    "fuel_station": {"x": ROAD_NODES["F"][0], "y": ROAD_NODES["F"][1]},
}
