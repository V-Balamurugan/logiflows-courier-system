"""Pluggable file & document storage service (Local filesystem adapter + future cloud stub)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
import re
import secrets
from typing import Optional

from fastapi import HTTPException, status

from app.core.config import settings

_SAFE_SEGMENT_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _sanitize_key(relative_key: str) -> str:
    raw = (relative_key or "").replace("\\", "/").strip().lstrip("/")
    if not raw or ".." in raw.split("/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage object key.",
        )
    parts = [
        _SAFE_SEGMENT_RE.sub("_", seg).strip("._") or f"obj_{secrets.token_hex(4)}"
        for seg in raw.split("/")
        if seg and seg != "."
    ]
    if not parts:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty storage object key.")
    return "/".join(parts)


@dataclass
class StoredObjectResult:
    provider: str
    object_key: str
    local_path: Optional[str]
    url: str
    size_bytes: int
    content_type: str


class BaseStorageAdapter(ABC):
    provider_name: str

    @abstractmethod
    def save_bytes(
        self,
        relative_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObjectResult:
        ...

    @abstractmethod
    def read_bytes(self, relative_key: str) -> bytes:
        ...

    @abstractmethod
    def exists(self, relative_key: str) -> bool:
        ...

    @abstractmethod
    def delete(self, relative_key: str) -> bool:
        ...


class LocalStorageAdapter(BaseStorageAdapter):
    """Stores POD media, invoices, and exports safely inside LOCAL_STORAGE_DIR."""

    provider_name = "local"

    def __init__(self, base_dir: Optional[str] = None) -> None:
        raw_dir = base_dir or getattr(settings, "LOCAL_STORAGE_DIR", "./local_storage")
        self.base_dir = Path(raw_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, relative_key: str) -> tuple[str, Path]:
        safe_key = _sanitize_key(relative_key)
        target = (self.base_dir / safe_key).resolve()
        try:
            target.relative_to(self.base_dir)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Storage path traversal rejected.",
            ) from exc
        return safe_key, target

    def save_bytes(
        self,
        relative_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObjectResult:
        safe_key, target = self._resolve_safe_path(relative_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return StoredObjectResult(
            provider=self.provider_name,
            object_key=safe_key,
            local_path=str(target),
            url=f"/local-storage/{safe_key}",
            size_bytes=len(data),
            content_type=content_type,
        )

    def read_bytes(self, relative_key: str) -> bytes:
        _, target = self._resolve_safe_path(relative_key)
        if not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored object not found.")
        return target.read_bytes()

    def exists(self, relative_key: str) -> bool:
        _, target = self._resolve_safe_path(relative_key)
        return target.is_file()

    def delete(self, relative_key: str) -> bool:
        _, target = self._resolve_safe_path(relative_key)
        if target.is_file():
            target.unlink()
            return True
        return False


class CloudStorageNotConfiguredAdapter(BaseStorageAdapter):
    """Placeholder adapter when a cloud storage provider is selected without credentials."""

    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name

    def _fail(self) -> None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Storage provider '{self.provider_name}' requires cloud credentials and is disabled in local-first mode. "
                "Set STORAGE_PROVIDER=local for local filesystem storage."
            ),
        )

    def save_bytes(
        self,
        relative_key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> StoredObjectResult:
        self._fail()

    def read_bytes(self, relative_key: str) -> bytes:
        self._fail()

    def exists(self, relative_key: str) -> bool:
        self._fail()

    def delete(self, relative_key: str) -> bool:
        self._fail()


def get_storage_adapter() -> BaseStorageAdapter:
    provider = (getattr(settings, "STORAGE_PROVIDER", "local") or "local").strip().lower()
    if provider in {"local", "filesystem", ""}:
        return LocalStorageAdapter()
    return CloudStorageNotConfiguredAdapter(provider_name=provider)
