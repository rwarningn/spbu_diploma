import datetime as dt
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from iv_research.data import make_synthetic, read_quotes


def test_synthetic_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "sample.parquet"
    make_synthetic(path)
    assert pq.read_schema(path).metadata[b"synthetic"] == b"true"
    quotes = list(read_quotes(path))
    assert len(quotes) == 19
    assert len({q.date for q in quotes}) == 3
    assert quotes[0].ask < quotes[0].bid
    assert quotes[1].implied_volatility is None
    assert quotes[-1] == quotes[-2]
    assert quotes[0].volume == 10
    assert quotes[0].date == dt.date(2024, 1, 2)


def test_reader_keeps_bad_values_and_handles_optional_columns(tmp_path: Path) -> None:
    path = tmp_path / "strings.parquet"
    row = {
        "date": "invalid",
        "expiration": "2024-02-16",
        "symbol": "SPY",
        "contract_id": "id",
        "strike": "-10",
        "type": " P ",
        "bid": "not a number",
        "ask": "3.5",
        "implied_volatility": float("inf"),
        "volume": 5.5,
    }
    pq.write_table(pa.Table.from_pylist([row]), path)
    quote, = read_quotes(path)
    assert quote.date is None
    assert quote.expiration == dt.date(2024, 2, 16)
    assert quote.type == "put"
    assert quote.strike == -10.0
    assert quote.ask == 3.5
    assert quote.bid is None
    assert quote.implied_volatility is None
    assert quote.volume is None
    assert quote.underlying_price is None
    assert quote.open_interest is None


def test_reader_reports_missing_required_columns(tmp_path: Path) -> None:
    path = tmp_path / "wrong.parquet"
    pq.write_table(pa.table({"symbol": ["SPY"]}), path)
    with pytest.raises(ValueError, match="Missing required Parquet columns: .*strike"):
        list(read_quotes(path))


def test_underlying_join_uses_raw_close_and_rejects_duplicates(tmp_path: Path) -> None:
    quotes = tmp_path / "quotes.parquet"
    underlying = tmp_path / "prices.parquet"
    make_synthetic(quotes)
    rows = [
        {"symbol": "SPY", "date": "2024-01-02", "close": 420.0, "adjusted_close": 400.0},
        {"symbol": "QQQ", "date": "2024-01-03", "close": 300.0, "adjusted_close": 290.0},
    ]
    pq.write_table(pa.Table.from_pylist(rows), underlying)
    results = list(read_quotes(quotes, underlying=underlying))
    assert len(results) == 19
    assert [q.underlying_price for q in results] == [420.0] * 6 + [None] * 13
    pq.write_table(pa.Table.from_pylist([*rows, rows[0]]), underlying)
    with pytest.raises(ValueError, match="Duplicate underlying key"):
        list(read_quotes(quotes, underlying=underlying))
