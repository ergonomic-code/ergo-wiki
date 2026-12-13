import argparse
import sys
from pathlib import Path

from .diagnostics import ParseError
from .formatter import format_document
from .parser import parse_document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка и форматирование документов ErgoApi.")
    parser.add_argument("command", choices=("check", "format"))
    parser.add_argument("file", nargs="?", default="-", help="UTF-8-файл; - или без аргумента — стандартный ввод")
    arguments = parser.parse_args(argv)
    try:
        data = sys.stdin.buffer.read() if arguments.file == "-" else Path(arguments.file).read_bytes()
        text = data.decode("utf-8")
        document = parse_document(text)
    except (OSError, UnicodeError) as error:
        source = "стандартный ввод" if arguments.file == "-" else arguments.file
        print(f"Не удалось прочитать {source}: {error}", file=sys.stderr)
        return 1
    except ParseError as error:
        print("Валидация не пройдена.", *(f"ОШИБКА: {item}" for item in error.diagnostics), sep="\n", file=sys.stderr)
        return 1
    if arguments.command == "format":
        sys.stdout.write(format_document(document))
    else:
        print("Валидация пройдена.")
    return 0
