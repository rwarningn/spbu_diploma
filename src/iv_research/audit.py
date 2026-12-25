"""Audit one end-of-day Parquet file in its original row order."""

import hashlib
import json
import math
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq

from .data import OptionQuote, read_quotes


def _reasons(quote: OptionQuote) -> list[str]:
    problems = []
    for field in ("symbol", "contract_id", "date", "expiration"):
        if not getattr(quote, field):
            problems.append(f"missing_{field}")
    if quote.type not in ("call", "put"):
        problems.append("invalid_type")
    if quote.date and quote.expiration and quote.expiration <= quote.date:
        problems.append("expired_or_expires_today")
    for field in ("strike", "implied_volatility"):
        value = getattr(quote, field)
        if value is None or not math.isfinite(value) or value <= 0:
            problems.append(f"invalid_{field}")
    for field in ("bid", "ask"):
        value = getattr(quote, field)
        if value is None or not math.isfinite(value) or value < 0:
            problems.append(f"invalid_{field}")
    if quote.bid is not None and quote.ask is not None and quote.bid > quote.ask:
        problems.append("crossed_quote")
    for field in ("volume", "open_interest"):
        value = getattr(quote, field)
        if value is not None and value < 0:
            problems.append(f"negative_{field}")
    if quote.underlying_price is not None and (
        not math.isfinite(quote.underlying_price) or quote.underlying_price <= 0
    ):
        problems.append("invalid_underlying_price")
    return problems


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def iter_checked(
    path: Path, underlying: Path | None = None,
) -> Iterator[tuple[OptionQuote, list[str]]]:
    """Yield every source row with its validation failures, tracking repeated keys."""
    seen: set[tuple[date, str]] = set()
    for quote in read_quotes(path, underlying=underlying):
        problems = _reasons(quote)
        if quote.date and quote.contract_id:
            key = (quote.date, quote.contract_id)
            if key in seen:
                problems.append("duplicate_date_contract_id")
            seen.add(key)
        yield quote, problems


def candidate_flags(quote: OptionQuote) -> list[str]:
    """Apply the closing-price diagnostics to a row that passed basic validation."""
    spot = quote.underlying_price
    if not spot:
        return ["missing_close"]
    assert quote.strike is not None and quote.ask is not None and quote.bid is not None
    diff = spot - quote.strike
    intrinsic = max(0, diff if quote.type == "call" else -diff)
    flags = []
    if quote.ask + 0.01 < intrinsic:
        flags.append("ask_below_intrinsic")
    if quote.bid == 0:
        flags.append("zero_bid")
    return flags


def audit_file(path: Path, output: Path, *, synthetic: bool, underlying: Path | None = None) -> dict:
    """Write JSON and Markdown summaries; synthetic metadata overrides a false flag."""
    metadata = pq.read_schema(path).metadata or {}
    synthetic = synthetic or metadata.get(b"synthetic", b"").lower() == b"true"
    daily: dict[str, dict[str, int]] = {}
    reasons: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    total = valid = 0
    coverage: dict[tuple[int, int], set[date]] = {}
    flags: Counter[str] = Counter()
    for quote, problems in iter_checked(path, underlying):
        total += 1
        for field in ("underlying_price", "volume", "open_interest"):
            if getattr(quote, field) is None:
                missing[field] += 1
        valid += int(not problems)
        reasons.update(problems)
        if not problems and underlying is not None:
            diagnostics = candidate_flags(quote)
            if quote.underlying_price:
                # The report includes both zero counts when a close is available.
                flags.setdefault("ask_below_intrinsic", 0)
                flags.setdefault("zero_bid", 0)
            flags.update(diagnostics)
            if not diagnostics:
                assert quote.strike and quote.date and quote.expiration
                assert quote.underlying_price
                flags["candidates"] += 1
                days = (quote.expiration - quote.date).days
                m = math.floor(20 * quote.strike / quote.underlying_price + 1e-10)
                if 16 <= m < 24 and days <= 180:
                    coverage.setdefault(((days - 1) // 30, m), set()).add(quote.date)
        if quote.date:
            day = daily.setdefault(quote.date.isoformat(), {"total": 0, "valid": 0})
            day["total"] += 1
            day["valid"] += int(not problems)

    dates = sorted(daily)
    report = {
        "source": str(path),
        "synthetic": synthetic,
        "sha256": _checksum(path),
        "total_rows": total,
        "valid_rows": valid,
        "invalid_rows": total - valid,
        "reason_counts": dict(sorted(reasons.items())),
        "missing_optional_fields": dict(sorted(missing.items())),
        "dates": {"count": len(dates), "first": min(dates, default=None),
                  "last": max(dates, default=None)},
        "daily_counts": {day: daily[day] for day in dates},
    }
    lines = [
        "# Аудит котировок",
        "",
        f"Файл: `{path.name}`",
        f"Тип данных: {'synthetic' if synthetic else 'внешний файл'}",
        f"SHA-256: `{report['sha256']}`",
        "",
        f"Всего строк: {total}. Прошли базовые проверки: {valid}.",
        f"Строк с нарушениями: {total - valid}. Дат наблюдения: {len(dates)}.",
        "",
        "## Причины исключения",
        "",
        ("Одна строка может нарушать несколько правил. "
         "Повтор ключа date + contract_id считается начиная со второй строки."),
        "",
    ]
    lines.extend(f"- `{key}`: {count}" for key, count in sorted(reasons.items()))
    if not reasons:
        lines.append("Нарушений по проверенным правилам не обнаружено.")
    if underlying is not None:
        cells = [[len(coverage.get((i, j), set())) for j in range(16, 24)] for i in range(6)]
        report["underlying"] = {"file": underlying.name, "sha256": _checksum(underlying)}
        report["diagnostics_on_valid"] = dict(flags)
        report["coverage"] = {
            "days": cells, "dte_upper_inclusive": list(range(30, 181, 30)),
            "moneyness_edges_percent": list(range(80, 121, 5)),
        }
        lines += [
            "", "## Проверка по цене закрытия среди прошедших строк", "",
            f"- Без цены закрытия — {flags['missing_close']}.",
            f"- Нулевой bid — {flags['zero_bid']}.",
            f"- Ask ниже внутренней стоимости более чем на цент — {flags['ask_below_intrinsic']}.",
            f"- Кандидаты после исключения этих случаев — {flags['candidates']}.",
            "", "## Покрытие кандидатами", "",
            (f"Число дат с хотя бы одной котировкой из {len(dates)} дат файла. "
             "Столбцы — K/S в процентах, правая граница исключена."), "",
            "| Дни до истечения | 80–85 | 85–90 | 90–95 | 95–100 | 100–105 | 105–110 | 110–115 | 115–120 |",
            "|---|" + "---:|" * 8,
        ]
        for i, counts in enumerate(cells):
            lines.append(f"| {30*i+1}–{30*i+30} | " + " | ".join(map(str, counts)) + " |")
    lines += ["", "## Охват по датам", "", "| Дата | Всего | Прошли проверки |",
              "|---|---:|---:|"]
    lines.extend(f"| {day} | {daily[day]['total']} | {daily[day]['valid']} |" for day in dates)
    output.mkdir(parents=True, exist_ok=True)
    (output / "audit.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output / "audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report
