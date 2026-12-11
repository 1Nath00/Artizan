"""Contrato común para subir imágenes a almacenamiento en la nube."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class StorageError(RuntimeError):
    """El proveedor no pudo guardar la imagen."""


class StorageConflictError(StorageError):
    """La clave solicitada ya existe."""


class StorageLimitError(StorageError):
    """El proveedor rechazó la petición por alcanzar un límite."""


class StorageAuthenticationError(StorageError):
    """El proveedor rechazó las credenciales configuradas."""


@dataclass(frozen=True)
class CloudUploadResult:
    public_id: str
    secure_url: str


class CloudImageUploader(Protocol):
    def __call__(
        self,
        path: Path,
        category_folder: str,
        *,
        max_attempts: int = 4,
        initial_delay: float = 1.0,
    ) -> CloudUploadResult:
        ...
