"""Couleurs communes aux figures Plotly et à la carte d’EnergyMap."""

INK = "#172d40"
MUTED = "#506674"
GRID = "#dae4e9"
BLUE = "#1857a0"
RED = "#b2382e"
FONT = "IBM Plex Sans, sans-serif"

# La première nuance reste distincte du blanc réservé aux données absentes.
POWER_SCALE = ["#dcebf7", "#b0d1ee", "#74a9dc", "#4082c5", BLUE, "#10396d"]
BALANCE_SCALE = [RED, "#d46e63", "#edb5ad", "#e4e9ed", "#b0d1ee", "#548eca", BLUE]
DEFICIT_SCALE = ["#fae3de", "#eda99f", "#d46e63", RED, "#82241e"]
COVERAGE_SCALE = [RED, "#f1c5bd", "#c5e0f6", "#548eca", BLUE]

FIGURE_STYLE = dict(
    separators=", ",
    font=dict(family=FONT, size=12, color=MUTED),
    hoverlabel=dict(bgcolor="white", font=dict(family=FONT, size=13, color=INK)),
    paper_bgcolor="white",
    plot_bgcolor="white",
)
