import hashlib
import json
from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq

from iv_research.audit import audit_file


def test_reports_count_rows_reasons_and_coverage(tmp_path):
    base = {
        "date": date(2024, 1, 2),
        "expiration": date(2024, 2, 2),
        "contract_id": "A",
        "symbol": "SPY",
        "strike": 450.0,
        "type": "call",
        "bid": 1.0,
        "ask": 1.1,
        "implied_volatility": 0.2,
    }
    rows = [
        base,
        dict(base, bid=2.0, implied_volatility=0.0),
        dict(base, date=date(2024, 1, 3)),
        dict(base, date=None),
    ]
    path = tmp_path / "input.parquet"
    table = pa.Table.from_pylist(rows).replace_schema_metadata({b"synthetic": b"true"})
    pq.write_table(table, path)
    output = tmp_path / "reports"
    report = audit_file(path, output, synthetic=False)
    assert report == json.loads((output / "audit.json").read_text(encoding="utf-8"))
    assert report["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert report["synthetic"] is True
    assert (report["total_rows"], report["valid_rows"], report["invalid_rows"]) == (4, 2, 2)
    assert report["reason_counts"] == {
        "crossed_quote": 1,
        "duplicate_date_contract_id": 1,
        "invalid_implied_volatility": 1,
        "missing_date": 1,
    }
    assert report["daily_counts"]["2024-01-02"] == {"total": 2, "valid": 1}
    assert report["dates"] == {"count": 2, "first": "2024-01-02", "last": "2024-01-03"}
    assert report["missing_optional_fields"]["underlying_price"] == 4
    markdown = (output / "audit.md").read_text(encoding="utf-8")
    assert "synthetic" in markdown and "crossed_quote" in markdown


def test_empty_file(tmp_path):
    schema = pa.schema([
        ("date", pa.date32()), ("expiration", pa.date32()), ("contract_id", pa.string()),
        ("symbol", pa.string()), ("type", pa.string()), ("strike", pa.float64()),
        ("bid", pa.float64()), ("ask", pa.float64()), ("implied_volatility", pa.float64()),
    ])
    path = tmp_path / "empty.parquet"
    pq.write_table(schema.empty_table(), path)
    report = audit_file(path, tmp_path / "reports", synthetic=True)
    assert report["total_rows"] == report["invalid_rows"] == report["valid_rows"] == 0
    assert report["dates"] == {"count": 0, "first": None, "last": None}
    assert report["synthetic"] is True
