"""Bounded, static analysis: uploaded code is never executed or imported."""
import ast
import io
import stat
import zipfile
import zlib
from pathlib import PurePosixPath

MAX_FILES = 100
MAX_UNPACKED = 20 * 1024 * 1024


def check(name, passed, message):
    return {"name": name, "passed": passed, "message": message}


def syntax(name, content):
    try:
        # ast.parse(bytes) understands Python encoding declarations.
        tree = ast.parse(content, filename=name)
        # Parsing alone accepts `return`/`break` outside a function/loop.
        # Compilation checks these contexts but never executes the code.
        compile(tree, name, "exec")
        return check("Синтаксис", True, f"{name}: ошибок не обнаружено")
    except (SyntaxError, ValueError, UnicodeError, RecursionError) as error:
        line = getattr(error, "lineno", None)
        return check("Синтаксис", False, f"{name}, строка {line or '?'}: {error}")


def analyze(filename: str, content: bytes) -> dict:
    checks = [check("Размер", bool(content), "Файл непустой" if content else "Файл пуст")]
    if content:
        suffix = PurePosixPath(filename).suffix.lower()
        if suffix == ".py":
            checks.append(check("Исходный код", bool(content.strip()), "Проверка наличия кода"))
            checks.append(syntax(filename, content))
        elif suffix == ".zip":
            checks.extend(analyze_zip(content))
        else:
            checks.append(check("Формат", False, "Поддерживаются только .py и .zip"))
    return {"success": all(item["passed"] for item in checks), "checks": checks}


def analyze_zip(content):
    results = []
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_FILES:
                return [check("Архив", False, "В архиве больше 100 записей")]
            if sum(item.file_size for item in entries) > MAX_UNPACKED:
                return [check("Архив", False, "Распакованный объём превышает 20 МиБ")]
            sources = []
            total = 0
            names = set()
            for item in entries:
                name = item.filename.replace("\\", "/")
                path = PurePosixPath(name)
                if (path.is_absolute() or ".." in path.parts or ":" in name
                        or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1
                        or name in names):
                    return [check("Архив", False, "Недопустимый путь, ссылка, дубликат или шифрование")]
                names.add(name)
                if item.is_dir():
                    continue
                # Read every entry to validate CRC; never extract to disk.
                with archive.open(item) as source:
                    data = source.read(MAX_UNPACKED - total + 1)
                total += len(data)
                if total > MAX_UNPACKED:
                    return [check("Архив", False, "Превышен лимит чтения 20 МиБ")]
                if path.suffix.lower() == ".py":
                    sources.append((name, data))
            results.append(check("Python-файлы", bool(sources), f"Найдено: {len(sources)}"))
            if sources:
                results.append(check("Исходный код", any(data.strip() for _, data in sources),
                                     "Хотя бы один исходник должен быть непустым"))
                results.extend(syntax(name, data) for name, data in sources)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, ValueError, zlib.error):
        return [check("Архив", False, "Повреждённый или неподдерживаемый ZIP-архив")]
    return results
