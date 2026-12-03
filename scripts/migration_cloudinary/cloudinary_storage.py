from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

import cloudinary
import cloudinary.uploader
from PIL import Image

from scripts.migration_cloudinary.cloud_storage import (
    CloudUploadResult,
    StorageAuthenticationError,
    StorageConflictError,
    StorageError,
    StorageLimitError,
)


CLOUDINARY_MAX_IMAGE_BYTES = 10 * 1024 * 1024
UPLOAD_TARGET_BYTES = 9_500_000
SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


class UploadError(StorageError):
    pass


class UploadConflictError(UploadError, StorageConflictError):
    pass


class CloudinaryLimitError(UploadError, StorageLimitError):
    pass


class CloudinaryAuthenticationError(UploadError, StorageAuthenticationError):
    pass


UploadResult = CloudUploadResult


def configure_cloudinary(cloud_name: str, api_key: str, api_secret: str) -> None:
    if not all((cloud_name, api_key, api_secret)):
        raise CloudinaryAuthenticationError(
            "Falta configuración de Cloudinary (cloud name, API key o API secret)."
        )
    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True,
    )


def _http_status(exc: Exception) -> int | None:
    for attribute in ("http_code", "status_code", "status"):
        value = getattr(exc, attribute, None)
        if isinstance(value, int):
            return value
    return None


def _message(exc: Exception) -> str:
    return str(exc) or exc.__class__.__name__


def _is_retryable(exc: Exception) -> bool:
    status = _http_status(exc)
    return status in {408, 409, 425, 429, 500, 502, 503, 504} or status is None


def _validate_result(result: dict[str, Any], expected_public_id: str) -> UploadResult:
    returned_public_id = str(result.get("public_id") or "")
    if returned_public_id != expected_public_id:
        raise UploadError(
            f"Cloudinary devolvió public_id inesperado: '{returned_public_id}'."
        )

    if result.get("existing") in {True, 1, "1", "true"}:
        raise UploadConflictError(
            f"El public_id ya existe y no fue sobrescrito: {expected_public_id}."
        )

    secure_url = str(result.get("secure_url") or "")
    parsed = urlsplit(secure_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise UploadError("Cloudinary no devolvió una secure_url HTTPS válida.")
    return UploadResult(public_id=expected_public_id, secure_url=secure_url)


def _optimize_image(source: Path, destination: Path) -> None:
    with Image.open(source) as image:
        converted = image.convert("RGB")
        quality = 88
        scale = 1.0
        while True:
            if scale < 1.0:
                size = (
                    max(1, round(converted.width * scale)),
                    max(1, round(converted.height * scale)),
                )
                output = converted.resize(size, Image.Resampling.LANCZOS)
            else:
                output = converted
            output.save(
                destination,
                format="JPEG",
                quality=quality,
                optimize=True,
                progressive=True,
            )
            if destination.stat().st_size <= UPLOAD_TARGET_BYTES:
                return
            if quality > 65:
                quality -= 5
            elif scale > 0.5:
                scale *= 0.9
                quality = 85
            else:
                raise UploadError(
                    f"No se pudo reducir la imagen por debajo de "
                    f"{UPLOAD_TARGET_BYTES} bytes: {source.name}"
                )


@contextmanager
def _upload_source(path: Path) -> Iterator[Path]:
    if path.stat().st_size <= CLOUDINARY_MAX_IMAGE_BYTES:
        yield path
        return
    with TemporaryDirectory(prefix="artizan-upload-") as directory:
        optimized = Path(directory) / f"{path.stem}.jpg"
        _optimize_image(path, optimized)
        yield optimized


def upload_image(
    path: Path,
    category_folder: str,
    *,
    max_attempts: int = 4,
    initial_delay: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> UploadResult:
    if not path.is_file():
        raise UploadError(f"No existe el archivo de imagen: {path}")
    if path.suffix.casefold() not in SUPPORTED_IMAGE_SUFFIXES:
        raise UploadError(f"Extensión de imagen no permitida: {path.name}")
    if max_attempts < 1:
        raise ValueError("max_attempts debe ser al menos 1.")
    if initial_delay < 0:
        raise ValueError("initial_delay no puede ser negativo.")

    public_id = path.stem
    with _upload_source(path) as upload_path:
        for attempt in range(1, max_attempts + 1):
            try:
                result = cloudinary.uploader.upload(
                    str(upload_path),
                    public_id=public_id,
                    resource_type="image",
                    overwrite=False,
                    unique_filename=False,
                    use_filename=False,
                    asset_folder=category_folder,
                    use_asset_folder_as_public_id_prefix=False,
                    timeout=120,
                )
                if not isinstance(result, dict):
                    raise UploadError("La respuesta de Cloudinary no es un objeto válido.")
                return _validate_result(result, public_id)
            except (
                UploadConflictError,
                CloudinaryLimitError,
                CloudinaryAuthenticationError,
            ):
                raise
            except UploadError:
                raise
            except Exception as exc:
                status = _http_status(exc)
                conflict_message = _message(exc).casefold()
                if (
                    status == 400
                    and (
                        "already exists" in conflict_message
                        or "public id" in conflict_message
                        and "exists" in conflict_message
                    )
                ):
                    raise UploadConflictError(
                        f"El public_id ya existe y no fue sobrescrito: {public_id}"
                    ) from exc
                if status in {401, 403}:
                    raise CloudinaryAuthenticationError(
                        f"Error de autenticación de Cloudinary (HTTP {status}): {_message(exc)}"
                    ) from exc
                if status == 420:
                    raise CloudinaryLimitError(
                        f"Límite de Cloudinary alcanzado (HTTP 420): {_message(exc)}"
                    ) from exc
                if attempt < max_attempts and _is_retryable(exc):
                    sleep(initial_delay * (2 ** (attempt - 1)))
                    continue
                if status == 429:
                    raise CloudinaryLimitError(
                        f"Límite de Cloudinary alcanzado (HTTP 429): {_message(exc)}"
                    ) from exc
                raise UploadError(
                    f"Falló la subida tras {attempt} intento(s): {_message(exc)}"
                ) from exc
