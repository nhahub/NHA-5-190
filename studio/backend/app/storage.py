"""Pluggable garment photo storage abstraction (local filesystem today, Azure Blob ready)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol
from uuid import uuid4

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """Raised when a photo storage operation fails."""


class PhotoStorage(Protocol):
    backend_name: str

    def generate_key(self, namespace: str, owner_id: str, extension: str = "jpg") -> str: ...

    def put_bytes(
        self, storage_key: str, data: bytes, content_type: str = "image/jpeg"
    ) -> None: ...

    def read_bytes(self, storage_key: str) -> bytes: ...

    def exists(self, storage_key: str) -> bool: ...

    def delete(self, storage_key: str) -> bool: ...


class LocalPhotoStorage:
    """Local directory photo storage with strict path-traversal prevention."""

    backend_name = "local"

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, storage_key: str) -> Path:
        clean = storage_key.replace("\\", "/").strip()
        if not clean or clean.startswith("/") or ".." in clean.split("/"):
            raise StorageError(f"Unsafe storage key rejected: {storage_key!r}")
        resolved = (self.root_dir / clean).resolve()
        try:
            resolved.relative_to(self.root_dir)
        except ValueError as exc:
            raise StorageError(f"Storage key escapes root directory: {storage_key!r}") from exc
        return resolved

    def generate_key(self, namespace: str, owner_id: str, extension: str = "jpg") -> str:
        safe_ns = "".join(ch for ch in namespace if ch.isalnum() or ch in ("_", "-")) or "users"
        safe_owner = "".join(ch for ch in owner_id if ch.isalnum() or ch in ("_", "-")) or "owner"
        safe_ext = "".join(ch for ch in extension.lower() if ch.isalnum()) or "jpg"
        return f"{safe_ns}/{safe_owner}/{uuid4().hex}.{safe_ext}"

    def put_bytes(self, storage_key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        _ = content_type
        target = self._safe_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target.with_suffix(target.suffix + ".tmp")
        try:
            temp_path.write_bytes(data)
            temp_path.replace(target)
        except OSError as exc:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise StorageError(f"Failed writing garment photo to local storage: {exc}") from exc

    def read_bytes(self, storage_key: str) -> bytes:
        target = self._safe_path(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Stored photo not found: {storage_key}")
        return target.read_bytes()

    def exists(self, storage_key: str) -> bool:
        try:
            return self._safe_path(storage_key).is_file()
        except StorageError:
            return False

    def delete(self, storage_key: str) -> bool:
        try:
            target = self._safe_path(storage_key)
        except StorageError:
            return False
        if not target.is_file():
            return False
        try:
            target.unlink()
            # Clean up empty owner folder quietly
            parent = target.parent
            if parent != self.root_dir and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
            return True
        except OSError as exc:
            logger.warning("Could not remove stored photo %s: %s", storage_key, exc)
            return False


def create_photo_storage(backend: str, root_dir: Path) -> PhotoStorage:
    """Factory designed to support Azure Blob Storage when deploying to Azure."""
    if backend == "local":
        return LocalPhotoStorage(root_dir=root_dir)
    if backend == "azure_blob":
        raise NotImplementedError(
            "Azure Blob Storage adapter is not yet wired. Implement AzureBlobPhotoStorage "
            "conforming to PhotoStorage in backend/app/storage.py using azure-storage-blob."
        )
    raise ValueError(f"Unsupported storage backend: {backend!r}")
