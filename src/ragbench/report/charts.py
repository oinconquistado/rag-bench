"""Chart geometry for inline SVG: numbers in, coordinates out. Templates draw them."""

from collections.abc import Sequence
from dataclasses import dataclass

WIDTH = 720
LABEL = 170  # left margin for config ids
ROW = 30
PAD = 24
RIGHT = 56  # room for the value label past the plot


@dataclass(frozen=True)
class Bar:
    label: str
    y: float
    x0: float
    width: float
    low_x: float | None
    high_x: float | None
    value: str
    highlight: bool


@dataclass(frozen=True)
class BarChart:
    width: int
    height: int
    plot_left: int
    plot_width: int
    ticks: list[tuple[float, str]]
    bars: list[Bar]


def bar_chart(
    rows: Sequence[tuple[str, float | None, float | None, float | None]],
    highlight: Sequence[str] = (),
) -> BarChart:
    """Horizontal bars on a 0..1 scale with 95% error bars: (label, mean, low, high)."""
    plot = WIDTH - LABEL - RIGHT

    def x(v: float) -> float:
        return LABEL + max(0.0, min(1.0, v)) * plot

    bars = [
        Bar(
            label=label,
            y=PAD + i * ROW,
            x0=LABEL,
            width=(x(mean) - LABEL) if mean is not None else 0.0,
            low_x=x(low) if low is not None else None,
            high_x=x(high) if high is not None else None,
            value=fmt(mean),
            highlight=label in highlight,
        )
        for i, (label, mean, low, high) in enumerate(rows)
    ]
    ticks = [(x(t / 4), fmt(t / 4)) for t in range(5)]
    return BarChart(WIDTH, PAD * 2 + ROW * len(rows), LABEL, plot, ticks, bars)


@dataclass(frozen=True)
class Point:
    label: str
    x: float
    y: float
    front: bool


@dataclass(frozen=True)
class Scatter:
    width: int
    height: int
    points: list[Point]
    x_label: str
    x_ticks: list[tuple[float, str]]
    y_ticks: list[tuple[float, str]]


def pareto(points: Sequence[tuple[str, float, float]], x_label: str) -> Scatter:
    """Quality (y, 0..1) against cost (x); `front` marks configs no other beats on both."""
    height, left, plot_w, plot_h = 360, 60, WIDTH - 60 - 140, 360 - 2 * PAD
    top_cost = max((c for _, c, _ in points), default=0.0) or 1.0
    front = {
        label
        for label, cost, quality in points
        if not any(
            (c2 <= cost and q2 >= quality) and (c2 < cost or q2 > quality) for _, c2, q2 in points
        )
    }
    return Scatter(
        WIDTH,
        height,
        [
            Point(
                label, left + cost / top_cost * plot_w, PAD + (1 - quality) * plot_h, label in front
            )
            for label, cost, quality in points
        ],
        x_label,
        [(left + t / 4 * plot_w, fmt_number(top_cost * t / 4)) for t in range(5)],
        [(PAD + (1 - t / 4) * plot_h, fmt(t / 4)) for t in range(5)],
    )


def fmt(value: float | None, digits: int = 2) -> str:
    """PT-BR decimal comma; an em dash for no value."""
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def fmt_number(value: float) -> str:
    """Axis ticks: whole numbers with a thousands dot; small costs with four decimals."""
    if value == 0 or value >= 100:
        return f"{value:,.0f}".replace(",", ".")
    return fmt(value, 4 if value < 1 else 2)
