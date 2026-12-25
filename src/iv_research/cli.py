"""Командный интерфейс генерации тестовых данных и аудита котировок."""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from .audit import audit_file
from .data import make_synthetic

logger = logging.getLogger(__name__)


def _read_config(path: Path) -> tuple[Path, Path, bool, Path | None]:
    with path.open("rb") as stream:
        settings = tomllib.load(stream).get("audit")
    if not isinstance(settings, dict):
        raise TypeError("В конфиге требуется секция [audit].")
    paths = []
    for key in ("input", "output"):
        value = settings.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Параметр audit.{key} должен содержать путь.")
        paths.append((path.parent / value).resolve())
    synthetic = settings.get("synthetic")
    if not isinstance(synthetic, bool):
        raise TypeError("Для audit.synthetic укажите true или false.")
    prices = settings.get("underlying")
    if prices is not None and (not isinstance(prices, str) or not prices.strip()):
        raise ValueError("Для audit.underlying укажите путь к ценам базового актива.")
    return paths[0], paths[1], synthetic, (path.parent / prices).resolve() if prices else None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="iv-research")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("make-synthetic", help="Создать тестовые котировки")
    generate.add_argument("--output", type=Path, required=True)
    audit = commands.add_parser("audit-data", help="Проверить котировки из конфигурации")
    audit.add_argument("--config", type=Path, default=Path("configs/data_audit.toml"))
    spread = commands.add_parser("study-spread", help="Сравнить фильтры относительного спреда")
    spread.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command == "make-synthetic":
            make_synthetic(args.output)
            logger.info("Синтетические котировки: %s", args.output)
        else:
            path, output, synthetic, underlying = _read_config(args.config)
            if args.command == "study-spread":
                from .spread import study

                study(path, underlying, output, synthetic)
            else:
                audit_file(path, output, synthetic=synthetic, underlying=underlying)
            logger.info("Результаты: %s", output)
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
