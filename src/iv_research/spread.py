"""Пилотная проверка линейной интерполяции вдоль страйков."""

import json
from bisect import bisect_left
from collections import defaultdict
from datetime import date
from math import isclose
from pathlib import Path
from statistics import mean

import pyarrow.parquet as pq

from .audit import candidate_flags, iter_checked
from .plots import plot_smile

Point = tuple[float, float, float]  # K/S, IV, относительный спред
Group = tuple[str, date, date, str]
LIMITS = (None, 0.20, 0.10, 0.05)


def interpolate(points: list[Point], x: float) -> float | None:
    """Оценка между соседями. Список отсортирован, целевой страйк скрыт."""
    i = bisect_left(points, (x, 0.0, 0.0))
    if i == 0 or i == len(points):
        return None
    left, low, _ = points[i - 1]
    right, high, _ = points[i]
    return low + (high - low) * (x - left) / (right - left)


def compare(groups: dict[Group, list[Point]]) -> dict:
    kept = [0] * len(LIMITS)
    covered = [0] * len(LIMITS)
    errors: dict[date, list[list[float]]] = defaultdict(lambda: [[] for _ in LIMITS])
    references = total = common = 0
    for (_, day, _, _), points in groups.items():
        # Если в одной координате несколько серий, берём минимальный спред.
        unique: dict[float, Point] = {}
        for point in sorted(points, key=lambda p: p[2]):
            unique.setdefault(point[0], point)
        ordered = sorted(unique.values())
        total += len(ordered)
        hidden = set(range(2, len(ordered) - 1, 5))
        references += len(hidden)
        samples = []
        for i, limit in enumerate(LIMITS):
            sample = []
            for j, point in enumerate(ordered):
                if limit is None or point[2] <= limit or isclose(point[2], limit):
                    kept[i] += 1
                    if j not in hidden:
                        sample.append(point)
            samples.append(sample)
        for j in sorted(hidden):
            x, iv, _ = ordered[j]
            estimates = [interpolate(sample, x) for sample in samples]
            for i, value in enumerate(estimates):
                covered[i] += int(value is not None)
            if None in estimates:
                continue
            common += 1
            for i, value in enumerate(estimates):
                assert value is not None
                errors[day][i].append(abs(value - iv) * 100)
    results = []
    for i, limit in enumerate(LIMITS):
        mae = mean(mean(values[i]) for values in errors.values()) if errors else None
        results.append({"limit": limit, "retained": kept[i], "covered": covered[i], "mae_pp": mae})
    return {
        "points": total,
        "hidden": references,
        "common": common,
        "common_days": len(errors),
        "days": len({key[1] for key in groups}),
        "results": results,
    }


def study(path: Path, underlying: Path | None, output: Path, synthetic: bool) -> None:
    metadata = pq.read_schema(path).metadata or {}
    synthetic = synthetic or metadata.get(b"synthetic", b"").lower() == b"true"
    groups: dict[Group, list[Point]] = defaultdict(list)
    for q, problems in iter_checked(path, underlying):
        if problems or candidate_flags(q):
            continue
        assert q.date and q.expiration and q.symbol and q.type
        assert q.strike and q.underlying_price and q.implied_volatility and q.ask and q.bid
        m = q.strike / q.underlying_price
        if 0.8 <= m < 1.2 and (q.expiration - q.date).days <= 90:
            spread = 2 * (q.ask - q.bid) / (q.ask + q.bid)
            groups[q.symbol, q.date, q.expiration, q.type].append((m, q.implied_volatility, spread))
    if not groups:
        raise ValueError("Нет подходящих точек с ценой базового актива.")
    report = compare(groups)
    example = max(groups, key=lambda key: len(groups[key]))
    symbol, day, expiry, kind = example
    title = f"{symbol} · {kind} · {day} · экспирация {expiry}"
    if synthetic:
        title = "Synthetic · " + title
    report.update(synthetic=synthetic, source=path.name, example=title)
    output.mkdir(parents=True, exist_ok=True)
    plot_smile(sorted(groups[example]), title, output / "smile.html")
    (output / "spread.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
