"""Потоковый адаптер дневных котировок опционов в формате Parquet."""

import datetime as dt
import math
from collections.abc import Iterator
from dataclasses import dataclass, fields
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


@dataclass(frozen=True)
class OptionQuote:
    """Даты торгов и экспирации — календарные даты источника.

    Цены и страйк — USD за акцию; IV — годовая волатильность в долях
    единицы; объём и открытый интерес — количество контрактов.
    """

    date: dt.date | None = None
    contract_id: str | None = None
    symbol: str | None = None
    expiration: dt.date | None = None
    strike: float | None = None
    type: str | None = None
    bid: float | None = None
    ask: float | None = None
    implied_volatility: float | None = None
    underlying_price: float | None = None
    volume: int | None = None
    open_interest: int | None = None


_REQUIRED = {
    "date", "contract_id", "symbol", "expiration", "strike", "type",
    "bid", "ask", "implied_volatility",
}


def _date(value: object) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    return None


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value))
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _count(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    number = _number(value)
    return int(number) if number is not None and number.is_integer() else None


def _read_closes(path: Path) -> dict[tuple[str, dt.date], float | None]:
    closes = {}
    with pq.ParquetFile(path) as source:
        columns = ["symbol", "date", "close"]
        missing = sorted(set(columns) - set(source.schema_arrow.names))
        if missing:
            raise ValueError(f"Missing underlying Parquet columns: {', '.join(missing)}")
        for batch in source.iter_batches(columns=columns):
            for row in batch.to_pylist():
                symbol = _text(row["symbol"])
                date = _date(row["date"])
                if symbol is None or date is None:
                    raise ValueError("Invalid underlying symbol or date")
                key = (symbol, date)
                if key in closes:
                    raise ValueError(f"Duplicate underlying key: {symbol}, {date}")
                closes[key] = _number(row["close"])
    return closes


def read_quotes(path: Path, *, underlying: Path | None = None) -> Iterator[OptionQuote]:
    """Прочитать файл частями, сохраняя порядок, дубликаты и дефекты строк."""
    closes = _read_closes(underlying) if underlying is not None else None
    with pq.ParquetFile(path) as source:
        names = set(source.schema_arrow.names)
        missing = sorted(_REQUIRED - names)
        if missing:
            raise ValueError(f"Missing required Parquet columns: {', '.join(missing)}")
        columns = [field.name for field in fields(OptionQuote) if field.name in names]
        for batch in source.iter_batches(batch_size=8192, columns=columns):
            for row in batch.to_pylist():
                option_type = _text(row["type"])
                if option_type:
                    option_type = option_type.lower()
                    option_type = {"c": "call", "p": "put"}.get(option_type, option_type)
                date = _date(row["date"])
                symbol = _text(row["symbol"])
                if closes is None:
                    price = _number(row.get("underlying_price"))
                else:
                    price = closes.get((symbol, date)) if symbol and date else None
                yield OptionQuote(
                    date=date,
                    contract_id=_text(row["contract_id"]),
                    symbol=symbol,
                    expiration=_date(row["expiration"]),
                    strike=_number(row["strike"]),
                    type=option_type,
                    bid=_number(row["bid"]),
                    ask=_number(row["ask"]),
                    implied_volatility=_number(row["implied_volatility"]),
                    underlying_price=price,
                    volume=_count(row.get("volume")),
                    open_interest=_count(row.get("open_interest")),
                )


def make_synthetic(path: Path) -> None:
    """Записать воспроизводимый тестовый пример, включая три дефекта."""
    rows = []
    expiration = dt.date(2024, 2, 16)
    for day_index in range(3):
        date = dt.date(2024, 1, 2) + dt.timedelta(days=day_index)
        for strike in (95.0, 100.0, 105.0):
            for option_type in ("call", "put"):
                rows.append({
                    "date": date,
                    "contract_id": f"SYN-{expiration}-{strike:g}-{option_type}",
                    "symbol": "SPY",
                    "expiration": expiration,
                    "strike": strike,
                    "type": option_type,
                    "bid": 5.0,
                    "ask": 5.25,
                    "implied_volatility": 0.20 + day_index * 0.01,
                    "underlying_price": 100.0 + day_index,
                    "volume": 10,
                    "open_interest": 80,
                })
    rows[0]["ask"] = 4.75
    rows[1]["implied_volatility"] = None
    rows.append(rows[-1].copy())
    table = pa.Table.from_pylist(rows).replace_schema_metadata({b"synthetic": b"true"})
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
