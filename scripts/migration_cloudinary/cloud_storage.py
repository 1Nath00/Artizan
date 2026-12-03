"""Provider-neutral contract for uploading images to cloud object storage."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class StorageError(RuntimeError):
    """The provider could not persist the image."""


class StorageConflictError(StorageError):
    """The requested object key already exists."""


class StorageLimitError(StorageError):
    """The provider rejected the request because a quota or limit was reached."""


class StorageAuthenticationError(StorageError):
    """The provider rejected or could not use the configured credentials."""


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
