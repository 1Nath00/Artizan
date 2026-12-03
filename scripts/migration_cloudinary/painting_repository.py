from dataclasses import dataclass

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.categorias.models import Categoria
from app.pinturas.models import Pintura

from .dataset_scanner import (
    CategoryDefinition,
    PaintingMetadata,
    normalize_display_name,
    normalize_label,
)


REQUIRED_CATEGORY_COLUMNS = {"id", "nombre", "slug"}
REQUIRED_PAINTING_COLUMNS = {
    "id",
    "autor",
    "nombre",
    "año",
    "categoria_id",
    "url_imagen",
    "filename_original",
}


class CategoryNotFoundError(LookupError):
    pass


class PaintingConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class CategoryMatch:
    definition: CategoryDefinition
    id: int


def validate_schema(session: Session) -> None:
    inspector = inspect(session.connection())
    tables = set(inspector.get_table_names())
    if not {"categorias", "pinturas"}.issubset(tables):
        raise RuntimeError("PostgreSQL no contiene las tablas categorias y pinturas.")

    category_columns = {
        column["name"] for column in inspector.get_columns("categorias")
    }
    painting_columns = {
        column["name"] for column in inspector.get_columns("pinturas")
    }
    missing_categories = REQUIRED_CATEGORY_COLUMNS - category_columns
    missing_paintings = REQUIRED_PAINTING_COLUMNS - painting_columns
    if missing_categories or missing_paintings:
        raise RuntimeError(
            "El esquema no coincide con los modelos: "
            f"categorias={sorted(missing_categories)}, "
            f"pinturas={sorted(missing_paintings)}."
        )


def load_categories(
    session: Session, definitions: list[CategoryDefinition]
) -> dict[str, CategoryMatch]:
    rows = session.exec(select(Categoria)).all()
    by_label: dict[str, list[Categoria]] = {}
    for row in rows:
        for label in (row.nombre, row.slug):
            by_label.setdefault(normalize_label(label), []).append(row)

    matches: dict[str, CategoryMatch] = {}
    for definition in definitions:
        candidates = {
            row.id
            for alias in definition.aliases
            for row in by_label.get(normalize_label(alias), [])
            if row.id is not None
        }
        if not candidates:
            continue
        if len(candidates) != 1:
            raise CategoryNotFoundError(
                f"La categoría '{definition.canonical_name}' es ambigua en PostgreSQL."
            )
        matches[definition.slug] = CategoryMatch(
            definition=definition, id=next(iter(candidates))
        )
    return matches


def find_painting(session: Session, filename: str) -> Pintura | None:
    return session.exec(
        select(Pintura).where(Pintura.filename_original == filename)
    ).one_or_none()


def normalize_existing_paintings(
    session: Session,
    *,
    dry_run: bool = False,
    category_id: int | None = None,
) -> int:
    query = select(Pintura)
    if category_id is not None:
        query = query.where(Pintura.categoria_id == category_id)

    changed = 0
    for painting in session.exec(query).all():
        autor = normalize_display_name(painting.autor)
        nombre = normalize_display_name(painting.nombre)
        if (painting.autor, painting.nombre) == (autor, nombre):
            continue
        changed += 1
        if dry_run:
            continue
        painting.autor = autor
        painting.nombre = nombre
        session.add(painting)

    if not dry_run and changed:
        try:
            session.commit()
        except Exception:
            session.rollback()
            raise
    return changed


def insert_painting(
    session: Session,
    *,
    metadata: PaintingMetadata,
    category_id: int,
    filename: str,
    secure_url: str,
    check_existing: bool = True,
) -> Pintura:
    existing = find_painting(session, filename) if check_existing else None
    if existing is not None:
        raise PaintingConflictError(
            f"Ya existe una pintura con filename_original='{filename}'."
        )

    painting = Pintura(
        autor=metadata.autor,
        nombre=metadata.nombre,
        año=metadata.año,
        categoria_id=category_id,
        url_imagen=secure_url,
        filename_original=filename,
    )
    session.add(painting)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise PaintingConflictError(
            f"Conflicto al insertar filename_original='{filename}'."
        ) from exc
    except Exception:
        session.rollback()
        raise
    session.refresh(painting)
    return painting
