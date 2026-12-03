"""Migrate the Artizan dataset to cloud image storage and PostgreSQL safely."""

import argparse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlmodel import Session, create_engine, select

from app.pinturas.models import Pintura
from app.config import (
    CLOUDINARY_API_KEY,
    CLOUDINARY_API_SECRET,
    CLOUDINARY_CLOUD_NAME,
    DATABASE_URL,
)
from scripts.migration_cloudinary.cloud_storage import (
    CloudImageUploader,
    CloudUploadResult,
    StorageAuthenticationError,
    StorageConflictError,
    StorageError,
    StorageLimitError,
)
from scripts.migration_cloudinary.cloudinary_storage import (
    configure_cloudinary,
    upload_image,
)
from scripts.migration_cloudinary.dataset_scanner import (
    CATEGORIES,
    CategoryDefinition,
    PaintingMetadata,
    parse_filename,
    resolve_category,
    scan_dataset,
)
from scripts.migration_cloudinary.migration_report import (
    MigrationReport,
    MigrationSummary,
)
from scripts.migration_cloudinary.painting_repository import (
    PaintingConflictError,
    insert_painting,
    load_categories,
    normalize_existing_paintings,
    validate_schema,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "dataset"
DEFAULT_REPORT = (
    PROJECT_ROOT
    / "scripts"
    / "migration_cloudinary"
    / "reports"
    / f"migration-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
)


@dataclass(frozen=True)
class MigrationOptions:
    dry_run: bool = False
    limit: int | None = None
    max_attempts: int = 4
    initial_delay: float = 1.0
    normalize_existing_only: bool = False
    start_after: str | None = None
    filenames: frozenset[str] = frozenset()


def _base_record(
    image_path: Path,
    category: CategoryDefinition,
    category_id: int | None,
    metadata: PaintingMetadata | None = None,
    *,
    public_id: str = "",
    secure_url: str = "",
) -> dict[str, object]:
    return {
        "category": category.canonical_name,
        "filename": image_path.name,
        "author": metadata.autor if metadata else "",
        "painting_name": metadata.nombre if metadata else "",
        "year": metadata.año if metadata else None,
        "categoria_id": category_id,
        "public_id": public_id,
        "secure_url": secure_url,
        "upload_status": "not_started",
        "database_status": "not_started",
        "error": "",
    }


def migrate(
    session: Session,
    dataset_dir: Path,
    report: MigrationReport,
    *,
    options: MigrationOptions | None = None,
    category: CategoryDefinition | None = None,
    resume_from: Path | None = None,
    upload: CloudImageUploader = upload_image,
) -> MigrationSummary:
    options = options or MigrationOptions()
    if options.limit is not None and options.limit < 1:
        raise ValueError("--limit debe ser mayor que cero.")
    if options.max_attempts < 1:
        raise ValueError("--max-attempts debe ser mayor que cero.")
    if options.initial_delay < 0:
        raise ValueError("--initial-delay no puede ser negativo.")
    if options.start_after and category is None:
        raise ValueError("start_after requiere seleccionar una categoría.")
    if options.filenames and category is None:
        raise ValueError("filenames requiere seleccionar una categoría.")

    validate_schema(session)
    summary = MigrationSummary()
    category_matches = load_categories(session, list(CATEGORIES))
    selected_category_id = (
        category_matches.get(category.slug).id
        if category and category_matches.get(category.slug)
        else (0 if category else None)
    )
    normalized = normalize_existing_paintings(
        session,
        dry_run=options.dry_run,
        category_id=selected_category_id,
    )
    if options.dry_run:
        summary.total_planned += normalized
    else:
        summary.total_normalized = normalized
    if options.normalize_existing_only:
        return summary

    images = scan_dataset(dataset_dir, category=category)
    if options.filenames:
        images = [image for image in images if image.path.name in options.filenames]
    if options.start_after is not None:
        images = [
            image
            for image in images
            if image.path.name.casefold() > options.start_after.casefold()
        ]
    if options.limit is not None:
        images = images[: options.limit]

    latest = MigrationReport.load_latest(resume_from) if resume_from else {}
    summary.total_found = len(images)
    stop_reason: str | None = None
    existing_by_filename = {
        painting.filename_original: painting
        for painting in session.exec(select(Pintura)).all()
    }

    for image in images:
        category_match = category_matches.get(image.category.slug)
        category_id = category_match.id if category_match else None
        try:
            metadata = parse_filename(image.path.name)
        except ValueError as exc:
            summary.total_invalid += 1
            summary.total_errors += 1
            record = _base_record(
                image.path, image.category, category_id
            )
            record.update(
                upload_status="skipped",
                database_status="not_attempted",
                error=str(exc),
            )
            report.write(record)
            continue

        summary.total_valid += 1
        record = _base_record(
            image.path, image.category, category_id, metadata
        )
        resume_key = (image.category.canonical_name, image.path.name)
        previous = latest.get(resume_key)
        existing = existing_by_filename.get(image.path.name)
        if existing is not None:
            summary.total_skipped += 1
            if previous and previous.get("database_status") == "inserted":
                record.update(
                    upload_status="skipped_resumed",
                    database_status="inserted",
                    secure_url=existing.url_imagen,
                    error="Registro completado en una ejecución anterior.",
                )
            else:
                summary.total_conflicts += 1
                record.update(
                    upload_status="not_attempted",
                    database_status="conflict",
                    secure_url=existing.url_imagen,
                    error=(
                        "Ya existe filename_original; el registro existente no fue "
                        "modificado."
                    ),
                )
            report.write(record)
            continue

        if previous and previous.get("database_status") == "inserted":
            if previous.get("secure_url"):
                uploaded = CloudUploadResult(
                    public_id=str(previous.get("public_id") or image.path.stem),
                    secure_url=str(previous["secure_url"]),
                )
                record["upload_status"] = "reused"
            else:
                summary.total_errors += 1
                record.update(
                    upload_status="failed",
                    database_status="failed",
                    error=(
                        "El manifiesto anterior indica inserción, pero no contiene "
                        "una secure_url recuperable."
                    ),
                )
                report.write(record)
                continue
        else:
            uploaded = None

        if category_id is None:
            summary.total_errors += 1
            summary.total_skipped += 1
            record.update(
                upload_status="not_attempted",
                database_status="not_attempted",
                error=(
                    f"No existe la categoría '{image.category.canonical_name}' "
                    "en PostgreSQL."
                ),
            )
            report.write(record)
            continue

        if (
            previous
            and previous.get("upload_status") in {"uploaded", "reused"}
            and previous.get("database_status") in {"failed", "not_attempted"}
            and previous.get("secure_url")
        ):
            uploaded = CloudUploadResult(
                public_id=str(previous.get("public_id") or image.path.stem),
                secure_url=str(previous["secure_url"]),
            )
            record["upload_status"] = "reused"
        elif options.dry_run:
            summary.total_planned += 1
            record.update(
                upload_status="planned",
                database_status="planned",
                public_id=image.path.stem,
            )
            report.write(record)
            continue

        if stop_reason is not None:
            summary.total_skipped += 1
            summary.total_errors += 1
            record.update(
                upload_status="not_attempted",
                database_status="not_attempted",
                error=stop_reason,
            )
            report.write(record)
            continue

        if uploaded is None:
            try:
                uploaded = upload(
                    image.path,
                    image.category.canonical_name,
                    max_attempts=options.max_attempts,
                    initial_delay=options.initial_delay,
                )
                summary.total_uploaded += 1
                record["upload_status"] = "uploaded"
            except StorageConflictError as exc:
                summary.total_conflicts += 1
                summary.total_skipped += 1
                record.update(
                    upload_status="conflict",
                    database_status="not_attempted",
                    error=str(exc),
                )
                report.write(record)
                continue
            except (StorageLimitError, StorageAuthenticationError) as exc:
                summary.total_errors += 1
                summary.total_skipped += 1
                stop_reason = f"Migración detenida de forma controlada: {exc}"
                record.update(
                    upload_status="failed",
                    database_status="not_attempted",
                    error=stop_reason,
                )
                report.write(record)
                continue
            except StorageError as exc:
                summary.total_errors += 1
                record.update(
                    upload_status="failed",
                    database_status="not_attempted",
                    error=str(exc),
                )
                report.write(record)
                continue

        record["public_id"] = uploaded.public_id
        record["secure_url"] = uploaded.secure_url
        try:
            painting = insert_painting(
                session,
                metadata=metadata,
                category_id=category_id,
                filename=image.path.name,
                secure_url=uploaded.secure_url,
                check_existing=False,
            )
            summary.total_inserted += 1
            existing_by_filename[image.path.name] = painting
            record["database_status"] = "inserted"
            record["painting_id"] = painting.id
        except PaintingConflictError as exc:
            session.rollback()
            summary.total_conflicts += 1
            summary.total_skipped += 1
            record.update(database_status="conflict", error=str(exc))
        except Exception as exc:
            session.rollback()
            summary.total_errors += 1
            record.update(
                database_status="failed",
                error=f"{exc.__class__.__name__}: {exc}",
            )
        report.write(record)

    return summary


def _latest_report(directory: Path) -> Path:
    candidates = sorted(
        directory.glob("*.jsonl"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(
            f"No se encontró un reporte JSONL para reanudar en {directory}."
        )
    return candidates[0]


def _validate_database_url(database_url: str) -> None:
    if not database_url.lower().startswith(("postgresql:", "postgres:")):
        raise RuntimeError(
            "La migración requiere una DATABASE_URL de PostgreSQL; "
            "no se permiten bases SQLite alternativas."
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--normalize-existing-only",
        action="store_true",
        help="Corregir autor y nombre existentes sin importar ni subir imágenes.",
    )
    parser.add_argument("--category", help="Categoría a migrar.")
    parser.add_argument("--limit", type=int, help="Número máximo de imágenes.")
    parser.add_argument(
        "--resume",
        nargs="?",
        const="auto",
        help="Reanudar desde el JSONL indicado; sin valor usa --report.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help="Archivo JSONL del reporte.",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--start-after",
        help="Reanudar después del nombre de archivo indicado (requiere --category).",
    )
    parser.add_argument(
        "--filename",
        action="append",
        default=[],
        help="Procesar únicamente este archivo; se puede repetir y requiere --category.",
    )
    parser.add_argument("--max-attempts", type=int, default=4)
    parser.add_argument("--initial-delay", type=float, default=1.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        _validate_database_url(DATABASE_URL)
        category = resolve_category(args.category) if args.category else None
        if args.resume:
            if args.resume == "auto":
                resume_from = (
                    args.report
                    if args.report.exists()
                    else _latest_report(args.report.parent)
                )
                args.report = resume_from
            else:
                resume_from = Path(args.resume)
        else:
            resume_from = None

        if not args.dry_run and not args.normalize_existing_only:
            configure_cloudinary(
                CLOUDINARY_CLOUD_NAME,
                CLOUDINARY_API_KEY,
                CLOUDINARY_API_SECRET,
            )

        report = MigrationReport(args.report, append=resume_from is not None)
        engine = create_engine(DATABASE_URL)
        try:
            with Session(engine) as session:
                summary = migrate(
                    session,
                    args.dataset,
                    report,
                    options=MigrationOptions(
                        dry_run=args.dry_run,
                        limit=args.limit,
                        max_attempts=args.max_attempts,
                        initial_delay=args.initial_delay,
                        normalize_existing_only=args.normalize_existing_only,
                        start_after=args.start_after,
                        filenames=frozenset(args.filename),
                    ),
                    category=category,
                    resume_from=resume_from,
                )
        finally:
            engine.dispose()

        report.write_summary(summary)
        print(summary.text())
        print(f"\nReporte: {report.path}")
        return 1 if summary.total_errors else 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
