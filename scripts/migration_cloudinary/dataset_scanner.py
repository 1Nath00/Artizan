from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable, Iterator
import unicodedata


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_YEAR_PATTERN = re.compile(r"\d{4}")
_TRAILING_YEAR_PATTERN = re.compile(r"^(?P<name>.+)-(?P<year>\d{4})$")


@dataclass(frozen=True)
class CategoryDefinition:
    canonical_name: str
    slug: str
    aliases: frozenset[str]


@dataclass(frozen=True)
class PaintingMetadata:
    autor: str
    nombre: str
    año: int | None


@dataclass(frozen=True)
class DatasetImage:
    path: Path
    category: CategoryDefinition


CATEGORIES = (
    CategoryDefinition(
        "Barroco", "barroco", frozenset({"barroco", "baroque"})
    ),
    CategoryDefinition(
        "Cubismo", "cubismo", frozenset({"cubismo", "cubism"})
    ),
    CategoryDefinition(
        "Expresionismo",
        "expresionismo",
        frozenset({"expresionismo", "expressionism"}),
    ),
    CategoryDefinition(
        "Pop-art", "pop-art", frozenset({"pop-art", "pop-art"})
    ),
    CategoryDefinition(
        "Ukiyo-e", "ukiyo-e", frozenset({"ukiyo-e", "ukiyo-e"})
    ),
)


def normalize_label(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[\s_-]+", "-", normalized.strip().casefold())


def normalize_display_name(value: str) -> str:
    words = re.sub(r"[-_]+", " ", value)
    return " ".join(words.split()).title()


def category_from_folder(folder_name: str) -> CategoryDefinition | None:
    normalized = normalize_label(folder_name)
    return next(
        (category for category in CATEGORIES if normalized in category.aliases),
        None,
    )


def resolve_category(value: str) -> CategoryDefinition:
    category = category_from_folder(value)
    if category is None:
        choices = ", ".join(item.canonical_name for item in CATEGORIES)
        raise ValueError(f"Categoría desconocida '{value}'. Opciones: {choices}.")
    return category


def parse_filename(filename: str) -> PaintingMetadata:
    """Parse autor_nombre-painting[-año] into display-ready metadata."""
    path = Path(filename)
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(f"Extensión de imagen no permitida: {filename}")

    parts = path.stem.split("_")
    if len(parts) < 2:
        raise ValueError(
            f"Formato inválido '{filename}'; se espera autor_nombre."
        )

    autor = normalize_display_name(parts[0])
    remaining = "_".join(parts[1:])
    year: int | None = None

    year_match = _TRAILING_YEAR_PATTERN.fullmatch(remaining)
    if year_match:
        year_raw = year_match.group("year")
        if year_raw == "0000":
            raise ValueError(f"Año inválido en '{filename}': '{year_raw}'.")
        year = int(year_raw)
        remaining = year_match.group("name")
    else:
        underscore_parts = remaining.split("_")
        if len(underscore_parts) > 1 and _YEAR_PATTERN.fullmatch(underscore_parts[-1]):
            year_raw = underscore_parts[-1]
            if year_raw == "0000":
                raise ValueError(f"Año inválido en '{filename}': '{year_raw}'.")
            year = int(year_raw)
            remaining = "_".join(underscore_parts[:-1])
        elif len(underscore_parts) == 1 and _YEAR_PATTERN.fullmatch(remaining):
            raise ValueError(
                f"Falta el nombre de la pintura antes del año en '{filename}'."
            )

    nombre = normalize_display_name(remaining)
    if not autor or not nombre:
        raise ValueError(f"Metadatos incompletos en '{filename}'.")
    return PaintingMetadata(autor=autor, nombre=nombre, año=year)


def scan_dataset(
    dataset_dir: Path,
    *,
    category: CategoryDefinition | None = None,
) -> list[DatasetImage]:
    if not dataset_dir.is_dir():
        raise ValueError(f"El dataset no existe: {dataset_dir}")

    selected_folders = [path for path in dataset_dir.iterdir() if path.is_dir()]
    if category is not None:
        selected_folders = [
            path
            for path in selected_folders
            if (resolved := category_from_folder(path.name)) is not None
            and resolved.slug == category.slug
        ]
        if not selected_folders:
            raise ValueError(
                f"No se encontró una carpeta para la categoría '{category.canonical_name}'."
            )

    images: list[DatasetImage] = []
    for folder in sorted(selected_folders, key=lambda path: path.name.casefold()):
        folder_category = category_from_folder(folder.name)
        if folder_category is None:
            continue
        images.extend(
            DatasetImage(path, folder_category)
            for path in sorted(folder.iterdir(), key=lambda path: path.name.casefold())
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        )
    return images


def batches(items: Iterable[DatasetImage], size: int) -> Iterator[list[DatasetImage]]:
    batch: list[DatasetImage] = []
    for item in items:
        batch.append(item)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch
