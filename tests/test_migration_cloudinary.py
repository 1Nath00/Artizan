import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from app.categorias.models import Categoria
from app.pinturas.models import Pintura
from scripts.migration_cloudinary import migrate_dataset
from scripts.migration_cloudinary.cloudinary_storage import (
    UploadConflictError,
    UploadResult,
)
from scripts.migration_cloudinary import cloudinary_storage
from scripts.migration_cloudinary.dataset_scanner import (
    CATEGORIES,
    category_from_folder,
    parse_filename,
)
from scripts.migration_cloudinary.migration_report import MigrationReport
from scripts.migration_cloudinary.painting_repository import load_categories


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        (
            "amedeo-modigliani_marcelle_1917.jpg",
            ("Amedeo Modigliani", "Marcelle", 1917),
        ),
        (
            "artist_title_with_words_1889.PNG",
            ("Artist", "Title With Words", 1889),
        ),
        (
            "adriaen-brouwer_a-boor-asleep.jpg",
            ("Adriaen Brouwer", "A Boor Asleep", None),
        ),
        (
            "artist_title.jpg",
            ("Artist", "Title", None),
        ),
        (
            "artist_title_year.jpg",
            ("Artist", "Title Year", None),
        ),
        (
            "adriaen-brouwer_father-s-of-unpleasant-duties-1631.jpg",
            ("Adriaen Brouwer", "Father S Of Unpleasant Duties", 1631),
        ),
        (
            "vincent-van-gogh_starry-night-1889.jpg",
            ("Vincent Van Gogh", "Starry Night", 1889),
        ),
    ],
)
def test_parser_normalizes_display_values(filename, expected):
    metadata = parse_filename(filename)
    assert (metadata.autor, metadata.nombre, metadata.año) == expected


@pytest.mark.parametrize(
    "filename",
    [
        "invalid.jpg",
        "artist__1900.jpg",
        "artist_title_0000.jpg",
        "artist_title_1900.txt",
    ],
)
def test_parser_rejects_invalid_names(filename):
    with pytest.raises(ValueError):
        parse_filename(filename)


def test_category_aliases_are_canonical_and_exclude_impressionism():
    assert category_from_folder("Baroque").slug == "barroco"
    assert category_from_folder("Ukiyo_e").slug == "ukiyo-e"
    assert category_from_folder("Pop_Art").slug == "pop-art"
    assert category_from_folder("Impressionism") is None


@pytest.fixture
def environment(tmp_path):
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    dataset = tmp_path / "dataset"
    for category in CATEGORIES:
        folder = dataset / category.canonical_name
        folder.mkdir(parents=True)
        (folder / f"artist_{category.slug}_1900.jpg").write_bytes(b"image")

    with Session(engine) as session:
        for category in CATEGORIES:
            session.add(
                Categoria(
                    nombre=category.canonical_name,
                    slug=category.slug,
                )
            )
        session.commit()
        yield session, dataset
    engine.dispose()


def test_dry_run_never_uploads_or_inserts(environment, tmp_path):
    session, dataset = environment
    upload = Mock()
    report = MigrationReport(tmp_path / "dry.jsonl")

    summary = migrate_dataset.migrate(
        session,
        dataset,
        report,
        options=migrate_dataset.MigrationOptions(dry_run=True),
        upload=upload,
    )

    assert summary.total_planned == 5
    assert summary.total_inserted == 0
    upload.assert_not_called()
    assert session.exec(select(Pintura)).all() == []


def test_start_after_resumes_by_filename_inside_one_category(environment, tmp_path):
    session, dataset = environment
    cubism = CATEGORIES[1]
    for name in ("aaa_work.jpg", "zzz_work.jpg"):
        (dataset / cubism.canonical_name / name).write_bytes(b"image")
    report = MigrationReport(tmp_path / "resume-after.jsonl")

    summary = migrate_dataset.migrate(
        session,
        dataset,
        report,
        category=cubism,
        options=migrate_dataset.MigrationOptions(
            dry_run=True,
            start_after="artist_cubismo_1900.jpg",
        ),
    )

    assert summary.total_found == 1
    assert summary.total_planned == 1
    assert json.loads(report.path.read_text(encoding="utf-8"))["filename"] == (
        "zzz_work.jpg"
    )


def test_start_after_requires_category(environment, tmp_path):
    session, dataset = environment

    with pytest.raises(ValueError, match="categoría"):
        migrate_dataset.migrate(
            session,
            dataset,
            MigrationReport(tmp_path / "resume-after.jsonl"),
            options=migrate_dataset.MigrationOptions(
                dry_run=True,
                start_after="artist_title.jpg",
            ),
        )


def test_filename_filter_processes_only_requested_files(environment, tmp_path):
    session, dataset = environment

    summary = migrate_dataset.migrate(
        session,
        dataset,
        MigrationReport(tmp_path / "selected.jsonl"),
        category=CATEGORIES[1],
        options=migrate_dataset.MigrationOptions(
            dry_run=True,
            filenames=frozenset({"artist_cubismo_1900.jpg", "missing.jpg"}),
        ),
    )

    assert summary.total_found == 1
    assert summary.total_planned == 1


def test_filename_filter_requires_category(environment, tmp_path):
    session, dataset = environment

    with pytest.raises(ValueError, match="categoría"):
        migrate_dataset.migrate(
            session,
            dataset,
            MigrationReport(tmp_path / "selected.jsonl"),
            options=migrate_dataset.MigrationOptions(
                dry_run=True,
                filenames=frozenset({"artist_title.jpg"}),
            ),
        )


def test_migration_inserts_real_category_ids_and_rejects_duplicates(
    environment, tmp_path
):
    session, dataset = environment
    upload = Mock(
        side_effect=lambda path, folder, **kwargs: UploadResult(
            path.stem,
            f"https://example.test/{folder}/{path.name}",
        )
    )
    report = MigrationReport(tmp_path / "apply.jsonl")

    summary = migrate_dataset.migrate(
        session, dataset, report, upload=upload
    )
    second = migrate_dataset.migrate(
        session, dataset, report, upload=upload
    )

    assert (summary.total_inserted, summary.total_errors) == (5, 0)
    assert (second.total_conflicts, second.total_skipped) == (5, 5)
    assert upload.call_count == 5
    category_ids = {
        item.definition.slug: item.id
        for item in load_categories(session, list(CATEGORIES)).values()
    }
    for painting in session.exec(select(Pintura)).all():
        assert painting.categoria_id == category_ids[painting.categoria.slug]
        assert painting.autor == "Artist"
        assert painting.nombre == parse_filename(painting.filename_original).nombre


def test_normalization_updates_existing_names_without_uploading(
    environment, tmp_path
):
    session, dataset = environment
    category = session.exec(
        select(Categoria).where(Categoria.slug == "barroco")
    ).one()
    filename = "artur-lima_a-dream-1900.jpg"
    (dataset / "Barroco" / filename).write_bytes(b"image")
    painting = Pintura(
        autor="artur-lima",
        nombre="a-dream",
        año=1900,
        categoria_id=category.id,
        filename_original=filename,
        url_imagen="https://example.test/a-dream.jpg",
    )
    session.add(painting)
    session.commit()
    upload = Mock()

    summary = migrate_dataset.migrate(
        session,
        dataset,
        MigrationReport(tmp_path / "normalize.jsonl"),
        category=CATEGORIES[0],
        options=migrate_dataset.MigrationOptions(normalize_existing_only=True),
        upload=upload,
    )

    session.refresh(painting)
    assert (painting.autor, painting.nombre) == ("Artur Lima", "A Dream")
    assert summary.total_normalized == 1
    upload.assert_not_called()


def test_normalization_dry_run_does_not_change_existing_names(
    environment, tmp_path
):
    session, dataset = environment
    category = session.exec(
        select(Categoria).where(Categoria.slug == "barroco")
    ).one()
    painting = Pintura(
        autor="artur-lima",
        nombre="a-dream",
        categoria_id=category.id,
        filename_original="artur-lima_a-dream.jpg",
        url_imagen="https://example.test/a-dream.jpg",
    )
    session.add(painting)
    session.commit()

    summary = migrate_dataset.migrate(
        session,
        dataset,
        MigrationReport(tmp_path / "normalize-dry.jsonl"),
        category=CATEGORIES[0],
        options=migrate_dataset.MigrationOptions(
            dry_run=True,
            normalize_existing_only=True,
        ),
    )

    session.refresh(painting)
    assert (painting.autor, painting.nombre) == ("artur-lima", "a-dream")
    assert summary.total_planned == 1
    assert summary.total_normalized == 0


def test_upload_conflict_is_not_inserted(environment, tmp_path):
    session, dataset = environment
    selected = CATEGORIES[0]
    upload = Mock(side_effect=UploadConflictError("already exists"))
    report = MigrationReport(tmp_path / "conflict.jsonl")

    summary = migrate_dataset.migrate(
        session,
        dataset,
        report,
        category=selected,
        options=migrate_dataset.MigrationOptions(limit=1),
        upload=upload,
    )

    assert (summary.total_conflicts, summary.total_inserted) == (1, 0)
    assert session.exec(select(Pintura)).all() == []


def test_resume_reuses_uploaded_url_after_database_failure(
    environment, tmp_path, monkeypatch
):
    session, dataset = environment
    selected = CATEGORIES[0]
    upload = Mock(
        side_effect=lambda path, folder, **kwargs: UploadResult(
            path.stem,
            f"https://example.test/{path.stem}.jpg",
        )
    )
    report_path = tmp_path / "resume.jsonl"
    first_report = MigrationReport(report_path)
    original_insert = migrate_dataset.insert_painting
    monkeypatch.setattr(
        migrate_dataset,
        "insert_painting",
        Mock(side_effect=RuntimeError("database unavailable")),
    )

    first = migrate_dataset.migrate(
        session,
        dataset,
        first_report,
        category=selected,
        options=migrate_dataset.MigrationOptions(limit=1),
        upload=upload,
    )
    assert first.total_errors == 1

    monkeypatch.setattr(migrate_dataset, "insert_painting", original_insert)
    resumed_report = MigrationReport(report_path, append=True)
    second = migrate_dataset.migrate(
        session,
        dataset,
        resumed_report,
        category=selected,
        options=migrate_dataset.MigrationOptions(limit=1),
        resume_from=report_path,
        upload=upload,
    )

    assert second.total_inserted == 1
    upload.assert_called_once()
    painting = session.exec(select(Pintura)).one()
    assert painting.url_imagen == "https://example.test/artist_barroco_1900.jpg"


def test_report_contains_required_fields(tmp_path):
    report = MigrationReport(tmp_path / "report.jsonl")
    record = {
        "category": "Barroco",
        "filename": "artist_work_1600.jpg",
        "author": "artist",
        "painting_name": "work",
        "year": 1600,
        "categoria_id": 7,
        "public_id": "artist_work_1600",
        "secure_url": "https://example.test/image.jpg",
        "upload_status": "uploaded",
        "database_status": "inserted",
        "error": "",
    }
    report.write(record)

    saved = json.loads(Path(report.path).read_text(encoding="utf-8"))
    assert set(record).issubset(saved)


def test_upload_uses_deterministic_id_and_folder_without_admin_api(
    tmp_path, monkeypatch
):
    path = tmp_path / "artist_work_1900.jpg"
    path.write_bytes(b"image")
    upload = Mock(
        return_value={
            "public_id": path.stem,
            "secure_url": "https://example.test/artist_work_1900.jpg",
        }
    )
    monkeypatch.setattr(cloudinary_storage.cloudinary.uploader, "upload", upload)

    result = cloudinary_storage.upload_image(path, "Barroco")

    assert result.public_id == path.stem
    options = upload.call_args.kwargs
    assert options["asset_folder"] == "Barroco"
    assert options["use_asset_folder_as_public_id_prefix"] is False
    assert options["overwrite"] is False
    assert options["unique_filename"] is False
    assert options["use_filename"] is False
    assert "folder" not in options


def test_upload_optimizes_large_images_without_changing_public_id(
    tmp_path, monkeypatch
):
    path = tmp_path / "artist_work_1900.jpg"
    path.write_bytes(b"x" * (cloudinary_storage.CLOUDINARY_MAX_IMAGE_BYTES + 1))
    optimized = tmp_path / "optimized.jpg"
    optimized.write_bytes(b"optimized")
    monkeypatch.setattr(
        cloudinary_storage,
        "_optimize_image",
        Mock(side_effect=lambda source, destination: destination.write_bytes(
            b"optimized"
        )),
    )
    upload = Mock(
        side_effect=lambda source, **options: {
            "public_id": options["public_id"],
            "secure_url": "https://example.test/optimized.jpg",
        }
    )
    monkeypatch.setattr(cloudinary_storage.cloudinary.uploader, "upload", upload)

    result = cloudinary_storage.upload_image(path, "Barroco")

    assert result.public_id == "artist_work_1900"
    assert Path(upload.call_args.args[0]) != path
    assert path.stat().st_size > cloudinary_storage.CLOUDINARY_MAX_IMAGE_BYTES


@pytest.mark.parametrize("suffix", [".txt", ".pdf"])
def test_upload_rejects_unsupported_extensions(tmp_path, suffix):
    path = tmp_path / f"artist_work{suffix}"
    path.write_bytes(b"not an image")

    with pytest.raises(cloudinary_storage.UploadError, match="Extensión"):
        cloudinary_storage.upload_image(path, "Barroco")


def test_upload_rejects_missing_file(tmp_path):
    with pytest.raises(cloudinary_storage.UploadError, match="No existe"):
        cloudinary_storage.upload_image(
            tmp_path / "missing.jpg",
            "Barroco",
        )


def test_upload_retries_transient_failures_with_backoff(tmp_path, monkeypatch):
    class TemporaryCloudinaryError(Exception):
        status_code = 503

    path = tmp_path / "artist_work_1900.jpg"
    path.write_bytes(b"image")
    upload = Mock(
        side_effect=[
            TemporaryCloudinaryError("busy"),
            {
                "public_id": path.stem,
                "secure_url": "https://example.test/image.jpg",
            },
        ]
    )
    sleep = Mock()
    monkeypatch.setattr(cloudinary_storage.cloudinary.uploader, "upload", upload)

    result = cloudinary_storage.upload_image(
        path,
        "Cubismo",
        max_attempts=2,
        initial_delay=0.25,
        sleep=sleep,
    )

    assert result.public_id == path.stem
    assert upload.call_count == 2
    sleep.assert_called_once_with(0.25)


def test_upload_treats_existing_response_as_conflict(tmp_path, monkeypatch):
    path = tmp_path / "artist_work_1900.jpg"
    path.write_bytes(b"image")
    monkeypatch.setattr(
        cloudinary_storage.cloudinary.uploader,
        "upload",
        Mock(
            return_value={
                "public_id": path.stem,
                "secure_url": "https://example.test/preexisting.jpg",
                "existing": True,
            }
        ),
    )

    with pytest.raises(UploadConflictError):
        cloudinary_storage.upload_image(path, "Barroco")
