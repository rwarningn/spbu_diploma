# Исследование динамики подразумеваемой волатильности опционов на SPY

[![CI](https://github.com/rwarningn/spbu_diploma/actions/workflows/ci.yml/badge.svg)](https://github.com/rwarningn/spbu_diploma/actions/workflows/ci.yml)

При отправке изменений в main и в pull request GitHub Actions устанавливает пакет на Ubuntu с Python 3.12, запускает Ruff, mypy и pytest, затем проверяет установленную команду на синтетических данных. Отчёт доступен в сводке запуска и в архиве `synthetic-audit`.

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

## Первый аудит SPY за 2009 год

В активном окружении из корня проекта загрузите два файла (7,7 МБ). [Источник и результаты](data/README.md).

```bash
mkdir -p data/raw/spy
base=https://raw.githubusercontent.com/anahatsingh-ui/options-dataset-hist/37f6c456fe1a4775c875673fb8ef907d5cd2fd66/spy
curl -fL "$base/options_2009.parquet" -o data/raw/spy/options_2009.parquet
curl -fL "$base/underlying_prices.parquet" -o data/raw/spy/underlying_prices.parquet
iv-research audit-data --config configs/spy_2009.toml
head -35 reports/data_audit/spy_2009/audit.md
```

## Проверка реализации

```bash
pytest -q
ruff check src tests
mypy src
```

В контрольном примере 19 строк за три даты. Ожидаются 16 прошедших проверку строк и три нарушения в разных строках: перевёрнутая пара bid/ask, отсутствующая IV и повторная котировка контракта за дату. Машиночитаемые счётчики находятся в `reports/data_audit/synthetic/audit.json`.

Сведения об источнике и единицах для реального аудита фиксируются по [правилам работы с данными](data/README.md). Выбор среды и формата описан в [ADR-001](docs/decisions/001-ubuntu-parquet.md).
