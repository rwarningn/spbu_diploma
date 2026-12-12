# Исследование динамики подразумеваемой волатильности опционов на SPY

Первый этап — воспроизводимая проверка качества входных котировок. Утилита генерирует небольшой синтетический Parquet, читает котировки пакетами и составляет отчёт об охвате и нарушениях. Отчёт включает SHA-256 исходного файла.

## Запуск в Ubuntu под WSL 2

Откройте Ubuntu командой `wsl -d Ubuntu` из PowerShell. Выполните в Ubuntu:

```bash
cd /mnt/c/Users/fgcgv/Desktop/spbu_diploma
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://pypi.org/simple -e '.[dev]'
iv-research make-synthetic --output data/synthetic/quotes.parquet
iv-research audit-data --config configs/data_audit.toml
cat reports/data_audit/synthetic/audit.md
```

Повторный сеанс требует только перехода в каталог проекта и активации окружения. В конфигурации пути отсчитываются от каталога TOML-файла.

## Проверка реализации

```bash
pytest -q
ruff check src tests
mypy src
```

В контрольном примере 19 строк за три даты. Ожидаются 16 прошедших проверку строк и три нарушения в разных строках: перевёрнутая пара bid/ask, отсутствующая IV и повторная котировка контракта за дату. Машиночитаемые счётчики находятся в `reports/data_audit/synthetic/audit.json`.

Сведения об источнике и единицах для реального аудита фиксируются по [правилам работы с данными](data/README.md). Выбор среды и формата описан в [ADR-001](docs/decisions/001-ubuntu-parquet.md).
