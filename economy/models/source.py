"""Чтение исходника и вариантов без импорта или исполнения Python."""

import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

MAX_SOURCE = 2 * 1024 * 1024
MAX_CONFIG = 256 * 1024
MAX_VARIANTS = 32


@dataclass(frozen=True)
class Model:
    path: Path
    entry: str
    code: bytes
    variants: dict[str, dict]
    inputs: tuple[Path, ...]

    @property
    def title(self):
        file = PurePosixPath(self.entry)
        name = file.stem
        if name == "economy":
            name = file.parent.name or (
                self.path.parent.name if self.path.suffix.lower() == ".py" else self.path.stem
            )
        names = {
            "grain_port": "Зерновой порт",
            "relic_market": "Лавка реликвий",
            "courier": "Доставка",
        }
        return names.get(name, name.replace("_", " "))


def read_limited(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Размер файла превышает {limit // 1024} КБ.")
    return data


def add_variant(variants, name, stream):
    if len(variants) >= MAX_VARIANTS:
        raise ValueError(f"Можно открыть до {MAX_VARIANTS} вариантов одной модели.")
    if name in variants:
        raise ValueError(f"Имя варианта «{name}» повторяется.")
    try:
        params = json.loads(read_limited(stream, MAX_CONFIG).decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Не удалось прочитать параметры {name}.json. {exc}") from exc
    if not isinstance(params, dict):
        raise ValueError(f"В {name}.json ожидается объект с параметрами модели.")
    variants[name] = params


def read_archive(path, variants):
    # Работаем с содержимым архива в памяти. Имена файлов не используются как пути на диске.
    with ZipFile(path) as archive:
        files = [i for i in archive.infolist() if not i.is_dir()]
        entries = [i for i in files if PurePosixPath(i.filename).name == "economy.py"]
        if len(entries) != 1:
            raise ValueError("В ZIP должен быть один файл economy.py. Можно открыть сам .py.")
        entry = entries[0]
        with archive.open(entry) as stream:
            code = read_limited(stream, MAX_SOURCE)
        folder = PurePosixPath(entry.filename).parent / "model"
        for info in sorted(files, key=lambda i: i.filename):
            name = PurePosixPath(info.filename)
            if name.parent == folder and name.suffix.lower() == ".json":
                with archive.open(info) as stream:
                    add_variant(variants, name.stem, stream)
        return entry.filename, code


def load_model(path: Path) -> Model:
    path = path.resolve()
    variants = {}
    inputs = [path]
    if path.suffix.lower() == ".zip":
        try:
            entry, code = read_archive(path, variants)
        except (BadZipFile, RuntimeError, ZlibError, EOFError) as exc:
            raise ValueError("Не удалось открыть ZIP. Проверьте архив и наличие пароля.") from exc
    elif path.suffix.lower() == ".py":
        entry = path.name
        with path.open("rb") as stream:
            code = read_limited(stream, MAX_SOURCE)
        files = sorted((path.parent / "model").glob("*.json"))
        if not files and path.with_suffix(".json").is_file():
            files = [path.with_suffix(".json")]
        for file in files:
            with file.open("rb") as stream:
                add_variant(variants, file.stem, stream)
            inputs.append(file.resolve())
    else:
        raise ValueError("Выберите файл Python (.py) или архив с economy.py (.zip).")
    if not code.strip():
        raise ValueError("Файл модели пуст.")
    if PurePosixPath(entry).name == "run.py" and (path.parent / "economy.py").is_file():
        raise ValueError(
            "Выберите economy.py из этой же папки. run.py запускает модель из консоли."
        )
    return Model(path, entry, code, variants, tuple(inputs))
