import plotly.graph_objects as go

from modules.mine_layout import DUMP_NODES, FUEL_NODE, ROAD_EDGES, ROAD_NODES, SHOVEL_NODES

# Status colours match the stylesheet (assets/styles.css) and modules/ui.py.
STATUS_COLORS = {
    "travelling": "#2B6CB0",
    "queued": "#A16207",
    "loading": "#D9730D",
    "dumping": "#2F855A",
    "refuelling": "#7B5EA7",
    "breakdown": "#C53030",
    "idle": "#6B7280",
}
FALLBACK_COLOR = "#6B7280"
TRAIL_COLORS = [
    "#2B6CB0", "#7B5EA7", "#2F855A", "#D9730D", "#C53030",
    "#0F766E", "#A21CAF", "#1D4ED8", "#A16207", "#BE185D",
]
NODE_LABELS = {"C": "Crusher", "D2": "Dump 2", "F": "Fuel"}

INK = "#1B2022"
PAPER = "#F6F7F3"
SHEET = "#EEF0EA"
HIVIS = "#F2C200"

# Pit benches: concentric rings drawn like survey contours, centred on the haul-road hub.
PIT_CENTRE = (58, 46)
BENCH_RADII = [40, 31, 22, 13]


class MineRenderer:

    def render(self, truck_df, trails=None):
        """trails: optional dict of truck_id -> DataFrame with location_x / location_y, oldest first."""
        fig = go.Figure()

        # Survey sheet boundary and a light 20-unit grid
        fig.add_shape(
            type="rect", x0=0, y0=0, x1=100, y1=100,
            fillcolor=SHEET, line=dict(color="rgba(27,32,34,0.55)", width=1.5),
            layer="below",
        )
        for value in range(20, 100, 20):
            for x0, y0, x1, y1 in [(value, 0, value, 100), (0, value, 100, value)]:
                fig.add_shape(
                    type="line", x0=x0, y0=y0, x1=x1, y1=y1,
                    line=dict(color="rgba(27,32,34,0.07)", width=1),
                    layer="below",
                )

        # Pit benches: each ring is a step down, so deeper rings are darker.
        cx, cy = PIT_CENTRE
        for i, r in enumerate(BENCH_RADII):
            index_ring = i % 2 == 0
            fig.add_shape(
                type="circle", x0=cx - r, y0=cy - r, x1=cx + r, y1=cy + r,
                fillcolor="rgba(27,32,34,0.022)",
                line=dict(color="rgba(27,32,34,0.30)" if index_ring else "rgba(27,32,34,0.15)",
                          width=1.4 if index_ring else 1),
                layer="below",
            )

        # Haul roads: a tarmac band with a dashed centre line
        for a, b in ROAD_EDGES:
            (x0, y0), (x1, y1) = ROAD_NODES[a], ROAD_NODES[b]
            fig.add_shape(type="line", x0=x0, y0=y0, x1=x1, y1=y1,
                          line=dict(color="rgba(27,32,34,0.13)", width=12), layer="below")
            fig.add_shape(type="line", x0=x0, y0=y0, x1=x1, y1=y1,
                          line=dict(color="rgba(27,32,34,0.70)", width=1.4, dash="dash"), layer="below")

        # Trajectories
        if trails:
            for i, (truck_id, path) in enumerate(sorted(trails.items())):
                if path is None or len(path) < 2:
                    continue
                fig.add_trace(go.Scatter(
                    x=path["location_x"], y=path["location_y"], mode="lines",
                    line=dict(color=TRAIL_COLORS[i % len(TRAIL_COLORS)], width=1.8),
                    opacity=0.6, name=truck_id,
                    hovertemplate=f"{truck_id} trail<extra></extra>",
                    showlegend=False,
                ))

        # Trucks, grouped by status so each colour is one trace
        if truck_df is not None and not truck_df.empty:
            keys = truck_df["status"].astype(str).str.lower()
            for key in keys.unique():
                group = truck_df[keys == key]
                fig.add_trace(go.Scatter(
                    x=group["location_x"], y=group["location_y"],
                    mode="markers+text",
                    text=group["truck_id"],
                    textposition="top center",
                    textfont=dict(color=INK, size=12),
                    marker=dict(size=15, color=STATUS_COLORS.get(key, FALLBACK_COLOR),
                                line=dict(color=PAPER, width=2)),
                    customdata=group[["status", "fuel"]],
                    hovertemplate=("<b>%{text}</b><br>Status: %{customdata[0]}"
                                   "<br>Fuel: %{customdata[1]:.1f}%<extra></extra>"),
                    showlegend=False,
                ))

        # Loading points: hi-vis diamonds, as on site signage
        for node in SHOVEL_NODES:
            x, y = ROAD_NODES[node]
            fig.add_trace(go.Scatter(
                x=[x], y=[y], mode="markers+text", text=[node],
                textposition="bottom center", textfont=dict(color=INK, size=13),
                marker=dict(size=26, symbol="diamond", color=HIVIS, line=dict(color=INK, width=2)),
                hovertext=f"Loading point {node}", hoverinfo="text", showlegend=False,
            ))

        # Dumps and fuel station
        for node in DUMP_NODES + [FUEL_NODE]:
            x, y = ROAD_NODES[node]
            is_fuel = node == FUEL_NODE
            fig.add_trace(go.Scatter(
                x=[x], y=[y], mode="markers+text",
                text=[NODE_LABELS.get(node, node)], textposition="bottom center",
                textfont=dict(color=INK, size=12),
                marker=dict(size=22, symbol="triangle-up" if is_fuel else "square",
                            color="#7B5EA7" if is_fuel else "#1E2326",
                            line=dict(color=PAPER, width=2)),
                hoverinfo="text", hovertext=NODE_LABELS.get(node, node), showlegend=False,
            ))

        fig.update_layout(
            height=640,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor=PAPER,
            margin=dict(l=10, r=10, t=10, b=10),
            showlegend=False,
            font=dict(family="Barlow, Roboto, sans-serif", color=INK),
            hoverlabel=dict(bgcolor=PAPER, bordercolor=INK, font=dict(color=INK)),
        )
        fig.update_xaxes(range=[-4, 104], showgrid=False, zeroline=False,
                         showticklabels=False, fixedrange=True)
        fig.update_yaxes(range=[-4, 104], showgrid=False, zeroline=False,
                         showticklabels=False, fixedrange=True, scaleanchor="x", scaleratio=1)
        return fig


renderer = MineRenderer()
