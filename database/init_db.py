import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).parent / "mine.db"

conn = sqlite3.connect(DATABASE_PATH)
cursor = conn.cursor()

# ---------------------------
# Trucks
# ---------------------------
cursor.execute("""
CREATE TABLE IF NOT EXISTS trucks (
    truck_id TEXT PRIMARY KEY,
    capacity INTEGER,
    fuel REAL,
    speed REAL,
    status TEXT,
    target TEXT,
    assigned_shovel TEXT,
    location_x REAL,
    location_y REAL,
    target_x REAL,
    target_y REAL
)
""")
# ---------------------------
# Shovels
# ---------------------------
cursor.execute("""
CREATE TABLE IF NOT EXISTS shovels(
    shovel_id TEXT PRIMARY KEY,
    loading_rate REAL,
    queue INTEGER,
    status TEXT,
    location_x REAL,
    location_y REAL
)
""")

# ---------------------------
# Dispatch History
# ---------------------------
cursor.execute("""
CREATE TABLE IF NOT EXISTS dispatch_history(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truck_id TEXT,
    shovel_id TEXT,
    dispatch_time TEXT,
    distance REAL,
    score REAL
)
""")
# --------------------------------
# Dumps
# --------------------------------

cursor.execute("""
CREATE TABLE IF NOT EXISTS dumps(
    dump_id TEXT PRIMARY KEY,
    location_x REAL,
    location_y REAL
)
""")
# ---------------------------
# Clear old sample data
# ---------------------------
cursor.execute("DELETE FROM trucks")
cursor.execute("DELETE FROM shovels")
cursor.execute("DELETE FROM dumps")

# ---------------------------
# Insert Trucks
# ---------------------------
trucks = [
    ("T01",100,95,30,"Travelling","TO_SHOVEL","S01",10,15,70,30),
    ("T02",120,90,28,"Travelling","TO_SHOVEL","S01",30,40,70,30),
    ("T03",100,75,25,"Travelling","TO_SHOVEL","S03",20,35,55,75),
    ("T04",120,80,31,"Travelling","TO_SHOVEL","S02",40,20,80,60),
    ("T05",100,82,29,"Travelling","TO_SHOVEL","S03",15,50,55,75),
]

cursor.executemany("""
INSERT INTO trucks VALUES (?,?,?,?,?,?,?,?,?,?,?)
""", trucks)

# ---------------------------
# Insert Shovels
# ---------------------------
shovels = [
    ("S01",250,2,"Available",70,30),
    ("S02",300,1,"Available",80,60),
    ("S03",220,4,"Available",55,75)
]


cursor.executemany("""
INSERT INTO shovels VALUES (?,?,?,?,?,?)
""", shovels)
# --------------------------------
# Insert Dumps
# --------------------------------

dumps = [
    ("D01", 10, 90),
    ("D02", 90, 10)
]

cursor.executemany("""
INSERT INTO dumps VALUES (?,?,?)
""", dumps)
cursor.execute("""
CREATE TABLE IF NOT EXISTS truck_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truck_id TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    location_x REAL,
    location_y REAL,
    fuel REAL,
    status TEXT
)
""")
conn.commit()
conn.close()

print("✅ Database initialized successfully!")