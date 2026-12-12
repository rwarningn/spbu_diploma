import json
from pathlib import Path

import pytest

from iv_research.cli import main


def test_synthetic_audit_from_another_directory(tmp_path: Path, monkeypatch) -> None:
    config_dir = tmp_path / "configs"
    config_dir.mkdir()
    quotes = tmp_path / "data" / "quotes.parquet"
    config = config_dir / "audit.toml"
    config.write_text(
        '[audit]\ninput = "../data/quotes.parquet"\noutput = "../report"\nsynthetic = true\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    assert main(["make-synthetic", "--output", str(quotes)]) == 0
    assert quotes.is_file()
    assert main(["audit-data", "--config", str(config)]) == 0
    report = tmp_path / "report"
    result = json.loads((report / "audit.json").read_text(encoding="utf-8"))
    assert result["synthetic"] is True
    assert result["total_rows"] == 19
    assert result["valid_rows"] == 16
    assert result["reason_counts"] == {
        "crossed_quote": 1,
        "duplicate_date_contract_id": 1,
        "invalid_implied_volatility": 1,
    }
    assert (report / "audit.md").is_file()


def test_synthetic_flag_requires_boolean(tmp_path: Path, capsys) -> None:
    config = tmp_path / "audit.toml"
    config.write_text(
        '[audit]\ninput = "data.parquet"\noutput = "reports"\nsynthetic = "false"\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit) as exc:
        main(["audit-data", "--config", str(config)])
    assert exc.value.code == 1
    assert "audit.synthetic" in capsys.readouterr().err
