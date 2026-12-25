"""Интерактивные графики опционных котировок."""

from pathlib import Path

import plotly.graph_objects as go


def plot_smile(points: list[tuple[float, float, float]], title: str, output: Path) -> None:
    """Записать автономный HTML для одного срока. IV и спред заданы в долях."""
    figure = go.Figure(
        go.Scatter(
            x=[moneyness for moneyness, _, _ in points],
            y=[iv for _, iv, _ in points],
            mode="markers",
            marker={
                "size": 8,
                "color": [spread for _, _, spread in points],
                "colorscale": "Viridis",
                "showscale": True,
                "colorbar": {"title": "Отн. спред", "tickformat": ".0%"},
            },
            hovertemplate=(
                "Относительный страйк: %{x:.3f}<br>"
                "IV: %{y:.2%}<br>Относительный спред: %{marker.color:.2%}<extra></extra>"
            ),
        )
    )
    figure.update_layout(
        title=title,
        xaxis_title="Отношение страйка к цене базового актива (K/S)",
        yaxis={"title": "Подразумеваемая волатильность (IV)", "tickformat": ".1%"},
        template="plotly_white",
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.write_html(output, include_plotlyjs=True, full_html=True, config={"displaylogo": False})
