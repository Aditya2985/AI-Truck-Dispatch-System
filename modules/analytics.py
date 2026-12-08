import pandas as pd
import config
from database.db import db
from modules import insights


class AnalyticsEngine:

    # -----------------------------
    # CURRENT TRUCK DATA
    # -----------------------------
    def get_trucks(self):

        rows = db.fetchall(
            "SELECT * FROM trucks"
        )

        if not rows:
            return pd.DataFrame()

        return pd.DataFrame(
            [dict(row) for row in rows]
        )

    # -----------------------------
    # SHOVEL DATA
    # -----------------------------
    def get_shovels(self):

        rows = db.fetchall(
            "SELECT * FROM shovels"
        )

        if not rows:
            return pd.DataFrame()

        return pd.DataFrame(
            [dict(row) for row in rows]
        )

    # -----------------------------
    # HISTORY DATA
    # -----------------------------
    def get_history(self):

        rows = db.fetchall(
            """
            SELECT *
            FROM truck_history
            ORDER BY timestamp
            """
        )

        if not rows:
            return pd.DataFrame()

        return pd.DataFrame(
            [dict(row) for row in rows]
        )

    # -----------------------------
    # FLEET KPIs
    # -----------------------------
    def fleet_kpis(self):

        trucks = self.get_trucks()
        shovels = self.get_shovels()

        if trucks.empty:
            return {
                "total_trucks": 0,
                "active_trucks": 0,
                "avg_fuel": 0,
                "avg_speed": 0,
                "available_shovels": 0
            }

        return {
            "total_trucks": len(trucks),

            "active_trucks": len(
                trucks[
                    trucks["status"].astype(str).str.lower()
                    .isin(config.OPERATING_STATUSES)
                ]
            ),

            "avg_fuel": round(
                trucks["fuel"].mean(), 2
            ),

            "avg_speed": round(
                trucks["speed"].mean(), 2
            ),

            "available_shovels": insights.free_loading_points(trucks, shovels)
        }

    # -----------------------------
    # STATUS DISTRIBUTION
    # -----------------------------
    def status_distribution(self):

        df = self.get_history()

        if df.empty:
            return pd.DataFrame()

        return (
            df["status"]
            .value_counts()
            .reset_index()
            .rename(
                columns={
                    "status": "Status",
                    "count": "Records"
                }
            )
        )

    # -----------------------------
    # TRUCK UTILIZATION
    # -----------------------------
    def truck_utilization(self):

        df = self.get_history()

        if df.empty:
            return pd.DataFrame()

        result = (
            df.groupby(
                ["truck_id", "status"]
            )
            .size()
            .unstack(fill_value=0)
        )

        total = result.sum(axis=1)

        for column in result.columns:

            result[column] = (
                result[column] / total * 100
            ).round(2)

        return result

    # -----------------------------
    # FUEL TREND
    # -----------------------------
    def fuel_trend(self):

        df = self.get_history()

        if df.empty:
            return pd.DataFrame()

        df["timestamp"] = pd.to_datetime(
            df["timestamp"]
        )

        return (
            df.groupby("timestamp")["fuel"]
            .mean()
            .reset_index()
        )

    # -----------------------------
    # TRUCK MOVEMENT
    # -----------------------------
    def truck_movement(self):

        df = self.get_history()

        if df.empty:
            return pd.DataFrame()

        df["timestamp"] = pd.to_datetime(
            df["timestamp"]
        )

        return df[
            [
                "timestamp",
                "truck_id",
                "location_x",
                "location_y"
            ]
        ]

    # -----------------------------
    # SHOVEL PERFORMANCE
    # -----------------------------
    def shovel_performance(self):

        df = self.get_shovels()

        if df.empty:
            return pd.DataFrame()

        columns = [
            "shovel_id",
            "loading_rate",
            "queue",
            "status"
        ]

        available_columns = [
            column
            for column in columns
            if column in df.columns
        ]

        return df[available_columns]


analytics = AnalyticsEngine()